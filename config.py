# 系统之声 —— 配置
# 改这里就能调行为，不用动主程序。consumers: from config import CONFIG as cfg

CONFIG = {
    # —— 数据源：Claude Code 会话日志 ——
    # 会话日志根目录：Claude Code 把每个项目的对话写在这里。
    # 默认取 ~/.claude/projects 下所有 *.jsonl 里 mtime 最新的那个，
    # 也就是「你正在聊的那个会话」。想锁定某个项目目录名就填 projectDir。
    "projectsRoot": None,   # None = 自动 = <home>/.claude/projects
    "projectDir": None,     # 例如 "C--Users-iFulling-Desktop------"，None = 不限定

    # 轮询间隔（毫秒）。本地小文件读起来很快，压到 400ms 更跟手，
    # 又不至于空转烧 CPU。嫌延迟大就再降，嫌费电就往上调。
    "pollInterval": 400,

    # 启动时是否朗读历史积压。默认否 —— 只念脚本启动之后 AI 说的新话。
    "speakBacklog": False,

    # —— 朗读节奏（语音比文字慢，AI 话多时念不过来，攒着会越拖越久）——
    # dropStale：丢弃还没念的积压，只保留最新一句。False = 有多少念多少（会持续滞后）。
    "dropStale": True,
    # interrupt：新内容一来就打断当前正在念的，立刻转到最新（最跟手）。False = 念完当前再切。
    "interrupt": True,

    # 只打印不出声（端到端测试/调试用）。True = 走完全流程但不合成/播放。
    "dryRun": False,

    # —— 「叮」提示音（念之前先响一下，仪式感来源）——
    "beep": True,
    # 提示音类型：
    #   "voice" = 让当前音色亲口念「叮」，一个嗓子到底（推荐）。CosyVoice3 下会在加载时预合成
    #             「叮」并每次即时播放，用它掩盖正文首句的合成延迟；其它引擎则把「叮」拼在正文最前
    #   "sound" = Windows 系统信息提示音（柔和的铃声，非人声；winsound.MessageBeep）
    #   "tone"  = 纯方波蜂鸣（电子「嘀」声，winsound.Beep，用 beepFreq/beepMs 调）
    "beepType": "voice",
    "beepWord": "叮",   # 仅 voice 生效：念出来的提示词，想换成「系统」「叮咚」都行
    "beepFreq": 660,    # Hz（仅 tone 生效；660 比 1000 柔一点）
    "beepMs": 150,      # 时长（仅 tone 生效）

    # 固定台词前缀。想要「系统 → 宿主」味儿就填 "宿主，"，不想要就设 ""。
    "prefix": "宿主，",

    # —— TTS ——
    # 引擎："cosyvoice" = CosyVoice3 本地神经音色（零样本音色克隆，音质最好，GPU 加速，
    #                     模型常驻内存；首次加载约 33s，之后约 10s）
    #       "local" = 本地 sherpa-onnx 神经音色（离线、音质好、加载快，模型常驻内存）
    #       "sapi"  = Windows 自带离线音色（win32com 调 SAPI），前两者加载失败时的兜底
    "engine": "cosyvoice",

    # —— CosyVoice3 引擎（engine="cosyvoice" 时生效）——
    # 模型目录（相对路径按本文件所在目录解析）。
    "cosyModelDir": "CosyVoice/pretrained_models/Fun-CosyVoice3-0.5B",
    # CosyVoice 仓库根目录（需把 third_party/Matcha-TTS 加进 sys.path）。
    "cosyRepoDir": "CosyVoice",
    # 零样本音色克隆的参考音频 + 参考文本（决定"用谁的嗓子说话"）。
    # 默认用仓库自带的女声样本；想换成自己的嗓子，把 wav 换掉、文本改成 wav 里念的内容。
    # 参考文本前缀 "You are a helpful assistant.<|endofprompt|>" 是 CosyVoice3 的固定引导，保留。
    "cosyPromptWav": "test.wav",
    "cosyPromptText": "You are a helpful assistant.<|endofprompt|>宿主你好，这是本地神经语音测试",

    # CosyVoice3 语气指令（instruct 模式）。非空 → 用 inference_instruct2 按指令控制语气/情感/
    # 语速/方言，音色仍来自 cosyPromptWav；留空 → 纯 zero-shot 克隆（音色和语气都随参考音频）。
    # 只写指令本身，前缀 "You are a helpful assistant." 和结尾 "<|endofprompt|>" 由引擎自动补。
    # 例："请用自然亲切的语气说" / "请用活泼一点的语气说" / "请用尽可能快的语速说"。
    "cosyInstruct": "请用自然亲切的语气说",

    # 用 RL 强化版 LLM（llm.rl.pt）。True = 用 RL 版（官方评测错字更少、更稳，推荐）；
    # False = 用 base 版（llm.pt）。只换 LLM 权重、flow/hift 不动，加载时多花约 1~2s。
    "cosyUseRL": True,

    # 分句后把过短的句子合并到至少这么多「字」再合成。CosyVoice 对两三个字的短句容易吞字/
    # 冒杂音/音色飘（短句是不稳定重灾区），并成有上下文的句子能明显变稳。代价是打断粒度变粗
    # （合并的几句一起念、一起被打断）。0 = 不合并；12 左右是稳定与跟手的平衡点。
    "cosyMinClause": 12,

    # local 引擎：音色模型目录（含 model.onnx / tokens.txt / lexicon.txt / dict 等）。
    # 相对路径按本文件所在目录解析。
    "localVoiceDir": "voices/vits-melo-tts-zh_en",
    "localSid": 0,      # 说话人 id（多说话人模型才有意义）

    # 逐句峰值归一化目标（仅 local 引擎）。MeloTTS 对孤字/短音节（尤其被逗号切出来
    # 单独合成的「叮」）给的音量只有正常语音的 1/3~1/4，段首根本听不到。每段合成后
    # 把偏轻的抬到这个峰值（正常语音约 0.10，正文几乎不动，只把轻的抬上来匹配）。
    # 嫌「叮」还是小就调大（如 0.18），嫌吵/底噪明显就调小；设 None/0 关闭归一化。
    "normalizePeak": 0.2,

    # 语速。-10 ~ 10，0 是正常；3 = 略快。
    #   local：映射成 sherpa speed 倍率 = 1 + rate*0.05（3 → 1.15）
    #   sapi ：直接用作 SAPI 的 Rate
    "rate": 3,

    # SAPI 兜底音色名（按名字子串匹配）。None = 系统默认。
    # 慧慧 = 本地常见的中文女声。
    "voice": "Microsoft Huihui Desktop",

    # 单次朗读最大字数，超了截断加「……」。None = 不截断，完整念。
    # 「话太多念不过来」由 interrupt+dropStale 兜（新消息一来就打断旧的），
    # 不靠截断——否则一条长回复会被砍在固定字数、后半段丢掉。
    "maxLen": None,

    # 过滤：行内 `code` 怎么念。"smart" 智能（标识符拆词念、含符号的念「代码」，推荐）/
    # "strip" 去反引号留原文 / "drop" 整段删 / "say" 一律念「代码」
    "inlineCode": "smart",
}
