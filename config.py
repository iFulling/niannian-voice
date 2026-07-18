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

    # 只打印不出声（端到端测试/调试用）。True = 走完全流程但不合成/播放。
    "dryRun": False,

    # —— 「叮」提示音（念之前先响一下，仪式感来源）——
    "beep": True,
    # 提示音类型：
    #   "voice" = 让当前音色亲口念「叮」，拼在正文最前，一个嗓子到底（推荐）
    #   "sound" = Windows 系统信息提示音（柔和的铃声，非人声；winsound.MessageBeep）
    #   "tone"  = 纯方波蜂鸣（电子「嘀」声，winsound.Beep，用 beepFreq/beepMs 调）
    "beepType": "voice",
    "beepWord": "叮",   # 仅 voice 生效：念出来的提示词，想换成「系统」「叮咚」都行
    "beepFreq": 660,    # Hz（仅 tone 生效；660 比 1000 柔一点）
    "beepMs": 150,      # 时长（仅 tone 生效）

    # 固定台词前缀。想要「系统 → 宿主」味儿就填 "宿主，"，不想要就设 ""。
    "prefix": "宿主，",

    # —— TTS ——
    # 引擎："local" = 本地 sherpa-onnx 神经音色（离线、音质好，模型常驻内存）
    #       "sapi"  = Windows 自带离线音色（win32com 调 SAPI），local 加载失败时的兜底
    "engine": "local",

    # local 引擎：音色模型目录（含 model.onnx / tokens.txt / lexicon.txt / dict 等）。
    # 相对路径按本文件所在目录解析。
    "localVoiceDir": "voices/vits-melo-tts-zh_en",
    "localSid": 0,      # 说话人 id（多说话人模型才有意义）

    # 语速。-10 ~ 10，0 是正常；3 = 略快。
    #   local：映射成 sherpa speed 倍率 = 1 + rate*0.05（3 → 1.15）
    #   sapi ：直接用作 SAPI 的 Rate
    "rate": 3,

    # SAPI 兜底音色名（按名字子串匹配）。None = 系统默认。
    # 慧慧 = 本地常见的中文女声。
    "voice": "Microsoft Huihui Desktop",

    # 单次朗读最大字数，超了截断加「……」，防止一段超长输出念到天荒地老。
    "maxLen": 220,

    # 过滤：行内 `code` 怎么处理。"strip" 去反引号留文字 / "drop" 整段删 / "say" 念成「代码」
    "inlineCode": "strip",
}
