# 系统之声（System Voice）

> 「叮，宿主，我会按已确认的主从结构推进……」

把 AI 编程助手（Claude Code）的输出**实时朗读**出来，模拟网文里「系统 → 宿主」的播报体验。你写代码时，AI 说的每一句话都会被念出来，像随身挂着一个系统面板。

---

## 怎么跑

```
pip install -r requirements.txt      # sherpa-onnx / sounddevice / numpy / pywin32
python system_voice.py
```

启动后常驻监听最新的 Claude Code 会话，AI 一说话就念。首次会加载本地音色模型（约 2 秒），之后模型常驻内存，每句合成很快。`Ctrl+C` 退出。

> 本地音色模型（sherpa-onnx MeloTTS）不在 pip 里，需自行下载后放到 `voices/<音色名>/`，默认 `voices/vits-melo-tts-zh_en/`（含 `model.onnx` / `tokens.txt` / `lexicon.txt` / `dict/`）。

---

## 架构

一个常驻 Python 进程，全程 in-process —— **无子进程、无 PowerShell、无临时文件**：

1. **拿文本** —— tail Claude Code 会话日志 JSONL（`~/.claude/projects/<项目>/*.jsonl`），挑 mtime 最新的那个（= 你正在聊的会话），按字节偏移读新增的 assistant 文本块。`system_voice.py`
2. **过滤** —— 剔除围栏代码块、行内 code、纯 JSON / 路径 / URL、markdown 符号，只留能念的人话。`filter.py`
3. **朗读** —— 合成 + 播放，工作线程串行队列，一句念完再念下一句。`tts.py`

### 朗读引擎

| 引擎 | 音质 | 联网 | 说明 |
|------|------|------|------|
| **local**（默认，sherpa-onnx） | 自然 | 否 | 本地 MeloTTS 神经音色，模型常驻内存，sounddevice 直接播采样 |
| **sapi**（兜底） | 机器音 | 否 | Windows 自带音色（win32com 调 SAPI），本地模型缺失 / 某句合成塌陷时自动接管 |

**可靠性处理**：本地模型对极少数字符串会「合成塌陷」——吐出近乎空的音频（尤其是带句号的单句）。两道防线：
1. 按标点**分句合成再拼接** —— 分句时句末标点被剥掉，正好绕开塌陷的触发点，治好绝大多数情况；
2. **截断检测** —— 某段时长远短于字数应有的，判为塌陷，整行回落 SAPI，绝不丢话。

---

## 配置

全部可调项集中在 `config.py`：引擎、音色目录、语速、「叮」提示音（`voice` 本人念 / `sound` 系统铃 / `tone` 蜂鸣）、台词前缀、过滤强度、朗读上限、轮询间隔……改这里就行，不用动主程序。

---

## 测试

```
python filter_test.py     # 过滤逻辑回归（正则等价性）
```

---

## 里程碑

- [x] **M1** 最小原型：tail JSONL + 过滤 + 朗读
- [x] **M2** 体验优化：「叮」提示音 + 台词前缀 + 去重 + 长度控制
- [x] **M3** 音质升级：本地 sherpa-onnx 神经音色（离线、自然），带分句 + 截断兜底
- [ ] **M4**（可选）覆盖独立桌面 App（Claude Desktop / Codex）：OCR / UI Automation

> 早期版本用 Node.js 主程序 + PowerShell/edge-tts；因两个真正的 TTS 引擎本就是 Python 库，
> 后重写为单一常驻 Python 进程（模型只加载一次，全程 in-process）。JS 版见 git 历史。

## 已知问题

- **JSONL 格式**可能随 Claude Code 版本变化，解析已做容错。
- **过滤规则**难做到完美，代码 / 人话边界偶尔模糊。
- **本地模型**对个别字符串合成不稳，已用分句 + SAPI 兜底兜住。
