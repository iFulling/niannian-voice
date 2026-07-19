# 念念

> 「叮，宿主——」

把 AI 编程助手（Claude Code）的每句回复，实时**念**给你听。你写代码，它在耳边轻声读出 AI 说的话，像随身带了个会说话的小助理。

音色用 CosyVoice3 神经克隆——给它一段人声，它就用那个嗓子说话。

---

## 特性

- **实时朗读** —— 监听 Claude Code 会话日志，AI 一说话就念。
- **音色克隆** —— CosyVoice3 零样本克隆，一段参考音频就能换嗓子。
- **语气可调** —— 一句自然语言指令控制语气 / 情感 / 语速（instruct 模式）。
- **念得干净** —— 自动剥掉代码块 / 表格 / 路径；行内代码、邮箱、网址、commit hash 也弱化成人话，不念乱码。
- **稳** —— RL 强化版模型 + 合并短句，减少吞字 / 杂音 / 音色飘。
- **三引擎可切** —— CosyVoice3（音质最好）/ sherpa-onnx（离线快）/ Windows SAPI（兜底），失败自动降级，绝不丢话。
- **纯 Python 单进程** —— 无子进程、无临时文件，模型常驻内存。

---

## 安装

### 1. 基础依赖

```
pip install -r requirements.txt
```

### 2. CosyVoice3 引擎（默认，音质最好）

念念默认用 CosyVoice3，需要额外准备：

- 把 [CosyVoice 官方仓库](https://github.com/FunAudioLLM/CosyVoice) 克隆到项目下的 `CosyVoice/`，装它的依赖（可参考 `requirements-cosyvoice.txt`）。
- 下载模型 `Fun-CosyVoice3-0.5B` 到 `CosyVoice/pretrained_models/`。

> 不想折腾 CosyVoice3？把 `config.py` 里的 `engine` 改成 `"local"`（sherpa-onnx，需下载 MeloTTS 模型到 `voices/`）或 `"sapi"`（Windows 自带，零配置）。

### 3. 参考音频（你的嗓子）

CosyVoice3 靠一段参考音频克隆音色。**自备一段 3~10 秒、干净的单人声 wav**，放到项目根，改 `config.py`：

```python
"cosyPromptWav": "你的音频.wav",
"cosyPromptText": "You are a helpful assistant.<|endofprompt|>音频里念的那句话",
```

> 仓库不含作者本人的声音样本，请用自己的声音（或任意授权音频）。

---

## 运行

```
python system_voice.py
```

常驻监听最新的 Claude Code 会话，AI 一说话就念。首次加载模型稍慢，之后常驻内存。`Ctrl+C` 退出。

---

## 架构

一个常驻 Python 进程，全程 in-process：

```
~/.claude/projects/**/*.jsonl（挑 mtime 最新 = 你正在聊的会话）
   │ tail 新增的 assistant 文本块
   ▼
system_voice.py   抽取 → 去重
   ▼
filter.py         markdown → 可朗读的人话
   ▼
tts.py            串行队列（新内容来了打断旧的、丢弃念不完的积压）
   ▼
引擎.speak()      分句 → 合成 → 播放
```

### 朗读引擎

| 引擎 | 音质 | 联网 | 说明 |
|---|---|---|---|
| **cosyvoice**（默认） | 最好 | 否 | CosyVoice3 神经音色克隆，GPU 加速，支持语气指令 |
| **local** | 好 | 否 | sherpa-onnx MeloTTS，离线、加载快 |
| **sapi**（兜底） | 机器音 | 否 | Windows 自带音色，前两者加载失败 / 某句合成异常时自动接管 |

### 念得干净（filter.py）

把 AI 的 markdown 洗成人话：

- 剥掉围栏代码块、表格、图片、纯 URL / 路径行；
- 行内代码智能处理——标识符拆词念（`extract_texts` → 「extract texts」），含符号的念「代码」（`type=="x"` 这种不念成「等于等于」）；
- 邮箱 → 「邮箱地址」，网址 / 域名 → 「网址」，commit hash / 长编号 → 「代码」；
- 日期 `3/15`、分数 `1/2`、小数 `3.14` 照常读，不误伤。

---

## 配置

全部集中在 `config.py`，改这里就行，不用动主程序：引擎、参考音频、语气指令（`cosyInstruct`）、稳定性（`cosyUseRL` / `cosyMinClause`）、「叮」提示音、台词前缀、过滤强度、轮询间隔……

---

## 测试

```
python filter_test.py     # 过滤逻辑回归测试
```

---

## License

[MIT](LICENSE) © iFulling
