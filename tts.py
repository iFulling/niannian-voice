# 系统之声 —— 朗读引擎（Python 原生，全程 in-process，无子进程/无 PowerShell/无临时文件）
# 两套引擎，靠 cfg["engine"] 切换：
#   "local" —— sherpa-onnx 本地神经音色，模型常驻内存，sounddevice 直接播采样
#   "sapi"  —— Windows 自带离线 TTS（win32com 调 SAPI.SpVoice），local 不可用时兜底
# 带一个串行队列（工作线程 + Queue）：一句念完再念下一句，避免多段输出叠着喊。
#
# 重依赖（sherpa_onnx / numpy / sounddevice / win32com）一律延迟到用时再 import，
# 这样只跑过滤逻辑的场景不受影响，也让「装了哪个用哪个」的降级更自然。

import os
import sys
import glob
import re
import queue
import threading
import winsound
import contextlib

_HERE = os.path.dirname(os.path.abspath(__file__))

# 分句用的标点集合：本地模型对「整句」（尤其带句号的单句）偶尔会「合成塌陷」——
# 吐出近乎空的音频。按标点切成短句、逐句合成再拼接，能绕开绝大多数这种坑
# （分句时句末标点被剥掉，正是塌陷的触发点）。详见 LocalEngine.speak。
_CLAUSE_SPLIT = re.compile(r"[，。！？；、,.!?;\n]+")

# 中文字，用于按「应有时长」估算是否合成塌陷（符号/数字/英文模型本就不发音，不该计入）。
_CJK = re.compile(r"[一-鿿]")
# 至少含一个中文字或拉丁字母才值得送去合成；纯数字/符号碎片模型转不出 token（返回空/0 采样率）。
_VOICEABLE = re.compile(r"[一-鿿a-zA-Z]")


@contextlib.contextmanager
def _suppress_stderr():
    """临时把 fd 2 重定向到 null，压掉 sherpa C++ 底层刷屏的 "Ignore OOV" 日志。"""
    try:
        fd = sys.stderr.fileno()
    except (AttributeError, ValueError, OSError):
        yield  # 没有真实文件描述符（stderr 被重定向到非文件对象），直接放行
        return
    saved = os.dup(fd)
    devnull = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(devnull, fd)
        yield
    finally:
        os.dup2(saved, fd)
        os.close(devnull)
        os.close(saved)


# ——— 模型探测 & 加载（与 synth.py 共用）———
def find_one(d, patterns):
    """在目录 d 下按若干候选模式找第一个存在的文件，找不到返回空串。"""
    for pat in patterns:
        hits = sorted(glob.glob(os.path.join(d, pat)))
        if hits:
            return hits[0]
    return ""


def find_dir(d, names):
    for name in names:
        p = os.path.join(d, name)
        if os.path.isdir(p):
            return p
    return ""


def load_local_tts(voice_dir, num_threads=2):
    """在 voice_dir 里探测模型文件并构建 sherpa OfflineTts。缺文件/损坏则抛异常。"""
    import sherpa_onnx

    d = voice_dir
    if not os.path.isdir(d):
        raise FileNotFoundError(f"音色目录不存在: {d}")

    # 优先精确的 model.onnx；int8 量化版常是占位/损坏文件，放最后兜底
    model = find_one(d, ["model.onnx", "model.fp32.onnx", "*.onnx"])
    tokens = find_one(d, ["tokens.txt"])
    lexicon = find_one(d, ["lexicon.txt"])
    dict_dir = find_dir(d, ["dict"])
    # data_dir：某些纯 VITS（espeak-ng）模型带 espeak-ng-data
    data_dir = find_dir(d, ["espeak-ng-data"])

    if not model or not tokens:
        raise FileNotFoundError(f"模型不完整：model={model!r} tokens={tokens!r}")

    vits = sherpa_onnx.OfflineTtsVitsModelConfig(
        model=model, tokens=tokens, lexicon=lexicon, data_dir=data_dir, dict_dir=dict_dir,
    )
    model_cfg = sherpa_onnx.OfflineTtsModelConfig(vits=vits, num_threads=num_threads)
    tts_cfg = sherpa_onnx.OfflineTtsConfig(model=model_cfg)
    return sherpa_onnx.OfflineTts(tts_cfg)


def resolve_voice_dir(cfg):
    """相对路径按本文件所在目录解析，绝对路径原样返回。"""
    d = cfg.get("localVoiceDir") or "voices/vits-melo-tts-zh_en"
    if not os.path.isabs(d):
        d = os.path.join(_HERE, d)
    return d


# 语速映射：cfg.rate 是 -10~10，sherpa speed 是倍率（>1 更快），0 → 1.0。
def rate_to_speed(rate):
    return 1.0 + (rate or 0) * 0.05


# ——— 引擎 ———
class LocalEngine:
    """sherpa-onnx 本地神经音色。模型在 __init__ 加载一次并常驻。

    这个模型对极少数字符串会「合成塌陷」——吐出近乎空的音频（比如带句号的单句
    「本地音色测试成功。」只有 0.24s）。两道防线：
      1) 按标点分句、逐句合成、拼接 —— 分句剥掉句末标点，治好绝大多数塌陷；
      2) 截断检测 —— 某段时长远短于字数应有的，整行回落 fallback（SAPI），绝不丢话。
    """

    def __init__(self, cfg, fallback=None):
        import numpy as np
        import sounddevice as sd

        self._np = np
        self._sd = sd
        self.tts = load_local_tts(resolve_voice_dir(cfg))
        self.sid = int(cfg.get("localSid") or 0)
        self.speed = rate_to_speed(cfg.get("rate") or 0)
        self.fallback = fallback  # 本地某段合成塌陷时兜底的引擎（通常是 SapiEngine）
        # 正常语速下每字约 0.18s（speed=1.15 实测）；随 speed 反比缩放，供截断判定用。
        self._per_char = 0.18 * 1.15 / (self.speed or 1.0)

    def name(self):
        return "本地神经音色（sherpa-onnx）"

    def speak(self, text):
        np = self._np
        clauses = [c for c in _CLAUSE_SPLIT.split(text) if c.strip()]
        sr = 44100
        segs = []
        for c in clauses:
            # 纯数字/符号碎片（如按 . 切出来的 "2"）模型转不出 token，会返回空/0 采样率、
            # 触发除零，直接跳过。
            if not _VOICEABLE.search(c):
                continue
            with _suppress_stderr():
                audio = self.tts.generate(c, sid=self.sid, speed=self.speed)
            samples = np.asarray(audio.samples, dtype=np.float32)
            sr = audio.sample_rate or 44100
            if len(samples) == 0:  # 合成为空（全 OOV 等），跳过，别除以 0
                continue
            secs = len(samples) / sr
            # 截断检测：按「中文字数」估应有时长（符号/数字/英文模型本就不发音，不计入），
            # ≥4 个中文字却明显偏短（< 一半）判为合成塌陷，整行回落兜底（不半句本地半句 SAPI）。
            n = len(_CJK.findall(c))
            if self.fallback is not None and n >= 4 and secs < 0.5 * n * self._per_char:
                print(f"[系统之声] 本地合成异常（“{c}”偏短 {secs:.2f}s），本行改用 " + self.fallback.name())
                self.fallback.speak(text)
                return
            segs.append(samples)
            segs.append(np.zeros(int(sr * 0.15), dtype=np.float32))  # 段间停顿，模拟逗号
        if not segs:  # 整行没有可念的内容（全数字/符号），跳过
            return
        # 末尾再补 0.4s 静音：防播放流被下一句抢占 / 进程退出时切掉真正语音的尾巴。
        segs.append(np.zeros(int(sr * 0.4), dtype=np.float32))
        self._sd.play(np.concatenate(segs), sr)
        self._sd.wait()  # 同步等播完，保证队列串行


class SapiEngine:
    """Windows SAPI 兜底。win32com 进程内调用，必须在已 CoInitialize 的线程里创建/使用。"""

    def __init__(self, cfg):
        import win32com.client

        self._sp = win32com.client.Dispatch("SAPI.SpVoice")
        try:
            self._sp.Rate = int(cfg.get("rate") or 0)  # SAPI Rate 直接用 -10~10
        except Exception:
            pass
        name = cfg.get("voice")
        if name:
            try:
                for v in self._sp.GetVoices():
                    if name in v.GetDescription():
                        self._sp.Voice = v
                        break
            except Exception:
                pass

    def name(self):
        return "Windows SAPI（离线兜底）"

    def speak(self, text):
        self._sp.Speak(text)


# ——— 串行队列 ———
class Speaker:
    """把要念的句子推进队列，后台工作线程串行「合成→播放」。

    工作线程负责：CoInitialize（SAPI 走 COM 必需）→ 构建引擎（含模型加载 / 降级）→
    循环取句、加提示音、朗读。主线程只管往队列里塞文本，不阻塞。
    """

    def __init__(self, cfg):
        self._cfg = cfg
        self._q = queue.Queue()
        self._t = threading.Thread(target=self._worker, name="tts-worker", daemon=True)
        self._t.start()

    def speak(self, text):
        if not text:
            return
        if self._cfg.get("dryRun"):  # 静默模式：只走流程不发声
            return
        self._q.put(text)

    # —— 内部 ——
    def _build_engine(self):
        engine = (self._cfg.get("engine") or "local").lower()
        if engine == "local":
            print("[系统之声] 模型加载中…（首次约 2 秒）")
            try:
                fb = None
                try:
                    fb = SapiEngine(self._cfg)  # 本地某段塌陷时的兜底
                except Exception:
                    fb = None
                eng = LocalEngine(self._cfg, fallback=fb)
                print("[系统之声] 引擎就绪：" + eng.name() + ("（含 SAPI 兜底）" if fb else "（无兜底）"))
                return eng
            except Exception as e:
                print(f"[系统之声] 本地模型加载失败（{e}），回落到 SAPI", file=sys.stderr)
        eng = SapiEngine(self._cfg)
        print("[系统之声] 引擎就绪：" + eng.name())
        return eng

    def _apply_beep(self, text):
        """提示音。voice=把「叮」拼到正文最前一起念；sound/tone=用 winsound 先响一下。"""
        cfg = self._cfg
        if not cfg.get("beep"):
            return text
        bt = cfg.get("beepType") or "voice"
        if bt == "voice":
            return (cfg.get("beepWord") or "叮") + "，" + text
        if bt == "tone":
            try:
                winsound.Beep(int(cfg.get("beepFreq") or 660), int(cfg.get("beepMs") or 150))
            except Exception:
                pass
        else:  # "sound"：Windows 信息提示音（柔和的“叮”）
            try:
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
            except Exception:
                pass
        return text

    def _worker(self):
        import pythoncom

        pythoncom.CoInitialize()  # 后台线程用 COM（SAPI）必需
        try:
            engine = self._build_engine()
            while True:
                text = self._q.get()
                if text is None:
                    break
                try:
                    engine.speak(self._apply_beep(text))
                except Exception as e:
                    print(f"[系统之声] 朗读出错: {e}", file=sys.stderr)
                finally:
                    self._q.task_done()
        finally:
            pythoncom.CoUninitialize()
