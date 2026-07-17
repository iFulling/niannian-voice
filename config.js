// 系统之声 —— 配置
// 改这里就能调行为，不用动主程序。

module.exports = {
  // 会话日志根目录：Claude Code 把每个项目的对话写在这里。
  // 默认取 ~/.claude/projects 下所有 *.jsonl 里 mtime 最新的那个，
  // 也就是「你正在聊的那个会话」。想锁定某个项目目录名就填 projectDir。
  projectsRoot: null,   // null = 自动 = <home>/.claude/projects
  projectDir: null,     // 例如 "C--Users-iFulling-Desktop------"，null = 不限定

  // 轮询间隔（毫秒）。本地小文件，2 秒足够跟手。
  pollInterval: 2000,

  // 启动时是否朗读历史积压。默认否 —— 只念脚本启动之后 AI 说的新话。
  speakBacklog: false,

  // 只打印不出声（端到端测试/调试用）。true = 走完全流程但不调 SAPI。
  dryRun: false,

  // 「叮」提示音（念之前先响一下，仪式感来源）。
  beep: true,
  beepFreq: 1000,   // Hz
  beepMs: 120,

  // 固定台词前缀。想要「系统 → 宿主」味儿就填 "宿主，"，不想要就设 ""。
  prefix: "宿主，",

  // TTS
  // 引擎："edge" = 微软 edge-tts 在线合成（音质自然，需联网、需 pip install edge-tts）
  //       "sapi" = Windows 自带离线音色（无网时的兜底）
  engine: "edge",
  // edge 引擎的音色。常用：zh-CN-XiaoxiaoNeural（晓晓·女）/ zh-CN-YunxiNeural（云希·男）
  //                     zh-CN-YunyangNeural（云扬·播音男）/ zh-CN-XiaoyiNeural（晓伊·女）
  edgeVoice: "zh-CN-XiaoxiaoNeural",
  // Python 解释器路径。null = 自动探测（pyenv/py/常见路径）。
  // Windows 上直接用 "python" 常会撞上商店占位程序，所以宁可指定绝对路径。
  pythonPath: null,
  rate: 0,          // 语速 -10 ~ 10，0 是正常
  voice: null,      // SAPI 音色名，null = 系统默认（中文系统一般是中文音色）

  // 单次朗读最大字数，超了截断加「……」，防止一段超长输出念到天荒地老。
  maxLen: 220,

  // 过滤：行内 `code` 怎么处理。"strip" 去掉反引号留文字 / "drop" 整段删 / "say" 念成「代码」
  inlineCode: "strip",
};
