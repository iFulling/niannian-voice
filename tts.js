// 系统之声 —— 朗读引擎
// 两套引擎，靠 cfg.engine 切换：
//   "edge" —— 微软 edge-tts 在线合成（音质自然，需联网），生成 mp3 后同步播放
//   "sapi" —— Windows 自带离线 TTS（走 PowerShell），edge 不可用时的兜底
// 带一个串行队列：一句念完再念下一句，避免多段输出叠着喊。

const { spawn, spawnSync } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");

let queue = [];
let speaking = false;

// —— Python 解释器解析 ——
// Windows 上裸 "python" 常解析到商店占位程序（退出码 9009），所以要找一个
// 真正能 import edge_tts 的解释器。解析一次缓存；null 表示还没找到。
let cachedPython;
function resolvePython(cfg) {
  if (cachedPython !== undefined) return cachedPython;

  // 候选清单：优先用户指定，其次扫 pyenv 各版本的真实 exe（绝对路径最稳，
  // 不走 PATH/shim，避免命中商店占位程序），最后兜底 py 启动器。
  const candidates = [];
  if (cfg && cfg.pythonPath) candidates.push(cfg.pythonPath);

  const home = os.homedir();
  const verRoot = path.join(home, ".pyenv", "pyenv-win", "versions");
  try {
    for (const name of fs.readdirSync(verRoot)) {
      const exe = path.join(verRoot, name, "python.exe");
      if (fs.existsSync(exe)) candidates.push(exe);
    }
  } catch {}

  candidates.push("py");     // Windows 官方启动器（带 -3）
  candidates.push("python"); // 最后兜底（可能是商店占位程序）

  for (const cmd of candidates) {
    const args = cmd === "py" ? ["-3", "-m", "edge_tts", "--help"] : ["-m", "edge_tts", "--help"];
    try {
      const r = spawnSync(cmd, args, { windowsHide: true });
      if (r.status === 0) {
        cachedPython = { cmd, prefix: cmd === "py" ? ["-3"] : [] };
        return cachedPython;
      }
    } catch {}
  }
  cachedPython = null;
  return null;
}

// PowerShell 单引号字符串里，' 要写成 ''。这里做转义防注入。
function psQuote(s) {
  return "'" + String(s).replace(/'/g, "''") + "'";
}

// 把 spawn 包成 Promise：resolve 出退出码，启动失败也不 reject（吞掉，返回 -1）。
function run(cmd, args, tag) {
  return new Promise((resolve) => {
    const p = spawn(cmd, args, { windowsHide: true });
    let stderr = "";
    if (p.stderr) p.stderr.on("data", (d) => (stderr += d));
    p.on("error", (e) => {
      console.error(`[系统之声] ${tag} 启动失败:`, e.message);
      resolve(-1);
    });
    p.on("close", (code) => {
      if (code) console.error(`[系统之声] ${tag} 退出码 ${code}${stderr ? ": " + stderr.trim() : ""}`);
      resolve(code);
    });
  });
}

// ——— SAPI（离线兜底）———
function buildSapiScript(text, cfg) {
  const parts = [];
  if (cfg.beep) parts.push(`[console]::beep(${cfg.beepFreq | 0}, ${cfg.beepMs | 0})`);
  parts.push("Add-Type -AssemblyName System.Speech");
  parts.push("$s = New-Object System.Speech.Synthesis.SpeechSynthesizer");
  if (cfg.voice) parts.push(`try { $s.SelectVoice(${psQuote(cfg.voice)}) } catch {}`);
  parts.push(`$s.Rate = ${cfg.rate | 0}`);
  parts.push(`$s.Speak(${psQuote(text)})`);
  return parts.join("; ");
}

function speakSapi(text, cfg) {
  return run(
    "powershell.exe",
    ["-NoProfile", "-NonInteractive", "-Command", buildSapiScript(text, cfg)],
    "SAPI"
  );
}

// ——— edge-tts（在线，音质好）———
// 语速映射：cfg.rate 是 -10~10，edge 要 "+N%" / "-N%"，这里放大 10 倍当百分比。
function edgeRate(rate) {
  const pct = (rate | 0) * 10;
  return (pct >= 0 ? "+" : "") + pct + "%";
}

// 播放 mp3：MediaPlayer 打开后等到拿到时长，播放，再按时长同步等待播完才退出。
// 关键——不这么等的话进程会在声音播出前就结束，等于没声。
function buildPlayScript(file, cfg) {
  const parts = [];
  if (cfg.beep) parts.push(`[console]::beep(${cfg.beepFreq | 0}, ${cfg.beepMs | 0})`);
  parts.push("Add-Type -AssemblyName PresentationCore");
  parts.push("$p = New-Object System.Windows.Media.MediaPlayer");
  parts.push(`$p.Open([uri]${psQuote(file)})`);
  // 等元数据就绪（拿到 NaturalDuration），最多等 3 秒
  parts.push("$n = 0; while (-not $p.NaturalDuration.HasTimeSpan -and $n -lt 60) { Start-Sleep -Milliseconds 50; $n++ }");
  parts.push("$p.Play()");
  parts.push("if ($p.NaturalDuration.HasTimeSpan) { $ms = [int]$p.NaturalDuration.TimeSpan.TotalMilliseconds } else { $ms = 4000 }");
  parts.push("Start-Sleep -Milliseconds ($ms + 300)");
  parts.push("$p.Stop(); $p.Close()");
  return parts.join("; ");
}

async function speakEdge(text, cfg) {
  const py = resolvePython(cfg);
  if (!py) {
    console.error("[系统之声] 找不到可用的 Python（需 pip install edge-tts），回落到 SAPI");
    return speakSapi(text, cfg);
  }
  const mp3 = path.join(os.tmpdir(), `sysvoice-${process.pid}-${Date.now()}.mp3`);
  const voice = cfg.edgeVoice || "zh-CN-XiaoxiaoNeural";
  // 1) 合成到临时 mp3
  const code = await run(
    py.cmd,
    [...py.prefix, "-m", "edge_tts", "--voice", voice, "--rate", edgeRate(cfg.rate), "--text", text, "--write-media", mp3],
    "edge-tts 合成"
  );
  if (code !== 0 || !fs.existsSync(mp3)) {
    // 合成失败：回落到 SAPI，别让这句彻底没声
    console.error("[系统之声] edge-tts 失败，回落到 SAPI");
    return speakSapi(text, cfg);
  }
  // 2) 同步播放
  try {
    await run(
      "powershell.exe",
      ["-NoProfile", "-NonInteractive", "-Command", buildPlayScript(mp3, cfg)],
      "播放"
    );
  } finally {
    fs.unlink(mp3, () => {}); // 清理临时文件，失败无所谓
  }
}

// ——— 队列 ———
async function runOne(text, cfg) {
  if ((cfg.engine || "sapi") === "edge") return speakEdge(text, cfg);
  return speakSapi(text, cfg);
}

async function drain(cfg) {
  if (speaking) return;
  speaking = true;
  while (queue.length) {
    const text = queue.shift();
    await runOne(text, cfg);
  }
  speaking = false;
}

// 对外：把一句话推进队列并触发朗读。
function speak(text, cfg) {
  if (!text) return;
  if (cfg && cfg.dryRun) return; // 静默模式：只走流程不发声
  queue.push(text);
  drain(cfg);
}

module.exports = { speak };
