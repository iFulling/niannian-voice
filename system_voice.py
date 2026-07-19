#!/usr/bin/env python
# 系统之声 —— 主程序（Python 原生单进程）
# 监控 Claude Code 最新会话日志（JSONL），出现新的 assistant 文本就过滤后朗读。
# 由 system-voice.js 移植：tail 逻辑、去重键、backlog 静默登记一一对齐。

import os
import sys
import json
import time

# 控制台可能是 GBK 代码页（Windows 中文版默认 cp936），直接 print emoji/生僻字会抛
# UnicodeEncodeError 整个进程崩掉（🔔「叮」就是触发点）。启动即把 stdout/stderr 重配成
# UTF-8 且 errors="replace"：编不出的字符降级成占位符也绝不崩。Py3.7+ 支持 reconfigure。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass  # 被重定向到非 TextIO 对象时没有 reconfigure，忽略即可

# ── OpenMP 冲突预防：必须在一切第三方 import 之前（越早越好）─────────────────
# 本机 PATH 上挂着一份 2015 年的旧 Intel libiomp5md.dll（OpenMP 运行时，位于
# C:\Program Files (x86)\Common Files\Intel\Shared Libraries\redist\intel64\compiler）。
# torch 的 c10.dll/torch_cpu.dll/shm.dll 都依赖 libiomp5md.dll，Windows 又是「同名 dll 谁先
# 进内存谁赢」。若这份旧版先被加载，torch 的 DLL 初始化例程就会失败——就是命令行里那句
# `[WinError 1114] c10.dll 初始化例程失败`（或 127 shm.dll），CosyVoice 整块静默回落 SAPI。
# 这里在任何库加载前，抢先把 torch 自带的正确版 libiomp5md.dll 载入进程，独占同名坑位。
# find_spec 只定位路径、不真正 import torch（重依赖仍延迟到 tts 里）。详见 cosyvoice_engine.py。
if sys.platform == "win32":
    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")  # 双保险：避免 OMP Error #15 硬中止
    try:
        import ctypes
        import importlib.util
        _spec = importlib.util.find_spec("torch")
        if _spec and _spec.submodule_search_locations:
            _omp = os.path.join(list(_spec.submodule_search_locations)[0], "lib", "libiomp5md.dll")
            if os.path.isfile(_omp):
                ctypes.WinDLL(_omp)  # 抢占：正确版先入进程模块表
    except Exception:
        pass  # 预加载失败不致命，后续 import torch 走正常流程

from config import CONFIG as cfg
from filter import filter_text
from tts import Speaker


# ---- 定位会话日志目录 ----
def projects_root():
    return cfg.get("projectsRoot") or os.path.join(os.path.expanduser("~"), ".claude", "projects")


# 递归找出所有 .jsonl，返回 [(file, mtime)]
def list_jsonl(root):
    out = []
    try:
        entries = list(os.scandir(root))
    except OSError:
        return out
    for d in entries:
        if d.is_dir():
            if cfg.get("projectDir") and d.name != cfg.get("projectDir"):
                continue
            try:
                subs = os.listdir(d.path)
            except OSError:
                continue
            for f in subs:
                if f.endswith(".jsonl"):
                    fp = os.path.join(d.path, f)
                    try:
                        out.append((fp, os.stat(fp).st_mtime))
                    except OSError:
                        pass
        elif d.name.endswith(".jsonl"):
            try:
                out.append((d.path, os.stat(d.path).st_mtime))
            except OSError:
                pass
    return out


# 挑 mtime 最新的会话文件（= 当前正在聊的那个）
def pick_latest():
    allf = list_jsonl(projects_root())
    if not allf:
        return None
    allf.sort(key=lambda x: x[1], reverse=True)
    return allf[0][0]


# ---- 从一行 JSONL 里抽 assistant 的 text 块 ----
# 返回 [(key, text)]；非 assistant / 无 text 返回 []
def extract_texts(line):
    try:
        ev = json.loads(line)
    except (ValueError, TypeError):
        return []  # 容错：半截行 / 损坏行直接跳过
    if not isinstance(ev, dict) or ev.get("type") != "assistant" or not ev.get("message"):
        return []
    content = ev["message"].get("content")
    if not isinstance(content, list):
        return []
    uuid = ev.get("uuid") or ""
    texts = []
    for i, b in enumerate(content):
        if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
            # 同一事件可能有多个 text 块，用 uuid#i 做唯一键
            texts.append((f"{uuid}#{i}", b["text"]))
    return texts


# 截断超长文本
def clamp(s, mx):
    if not mx or len(s) <= mx:
        return s
    return s[:mx].rstrip() + "……"


# ---- 监控器：持有 tail 状态（去重集合 / 当前文件 / 字节偏移 / 半行缓冲）----
class Monitor:
    def __init__(self, speaker):
        self.speaker = speaker
        self.spoken = set()        # 已念过的 key，去重
        self.current_file = None
        self.offset = 0            # 已读到的字节位置（tail）
        self.carry = ""            # 跨读的半截行缓冲

    def process_chunk(self, chunk, silent):
        data = self.carry + chunk
        lines = data.split("\n")
        self.carry = lines.pop()   # 最后一段可能不完整，留到下次
        for line in lines:
            line = line.rstrip("\r")   # 兼容 \r\n
            if not line.strip():
                continue
            for key, text in extract_texts(line):
                if key in self.spoken:
                    continue
                self.spoken.add(key)
                if silent:             # backlog 静默模式：登记但不念
                    continue
                clean = clamp(filter_text(text, cfg), cfg.get("maxLen"))
                if not clean:
                    continue
                line2 = (cfg.get("prefix") or "") + clean
                print("\n🔔 叮——")
                print("🔊 「" + line2 + "」")
                self.speaker.speak(line2)

    def read_new(self, file, silent):
        try:
            size = os.path.getsize(file)
        except OSError:
            return
        # 文件被截断/轮转：重置
        if size < self.offset:
            self.offset = 0
            self.carry = ""
        if size == self.offset:
            return
        try:
            with open(file, "rb") as f:
                f.seek(self.offset)
                data = f.read(size - self.offset)
        except OSError:
            return
        self.offset = size
        self.process_chunk(data.decode("utf-8", errors="replace"), silent)

    def tick(self):
        latest = pick_latest()
        if not latest:
            return
        if latest != self.current_file:
            # 切到新会话文件
            self.current_file = latest
            self.carry = ""
            self.offset = 0
            print("\n[系统之声] 已锁定最新会话：" + os.path.basename(latest))
            # speakBacklog=True 念历史积压；否则静默登记已有内容，只念之后的新话
            self.read_new(latest, silent=not cfg.get("speakBacklog"))
            return
        self.read_new(latest, silent=False)


def main():
    print("[系统之声] 正在监听 Claude Code 会话…")
    print("[系统之声] 日志目录：" + projects_root())
    speaker = Speaker(cfg)          # 启动工作线程 + 后台加载模型
    mon = Monitor(speaker)
    if not pick_latest():
        print("[系统之声] 暂未找到会话日志（*.jsonl），等待中…")
    interval = cfg.get("pollInterval", 400) / 1000.0
    try:
        while True:
            mon.tick()
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\n[系统之声] 再见。")
        sys.exit(0)


if __name__ == "__main__":
    main()
