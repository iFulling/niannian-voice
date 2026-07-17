// 系统之声 —— 朗读引擎（Windows SAPI，走 PowerShell）
// 带一个串行队列：一句念完再念下一句，避免多段输出叠着喊。

const { spawn } = require("child_process");

let queue = [];
let speaking = false;

// PowerShell 单引号字符串里，' 要写成 ''。这里做转义防注入。
function psQuote(s) {
  return "'" + String(s).replace(/'/g, "''") + "'";
}

// 拼一段 PowerShell：先「叮」（可选），再用 SAPI 念文本。
function buildScript(text, cfg) {
  const parts = [];
  if (cfg.beep) {
    parts.push(`[console]::beep(${cfg.beepFreq | 0}, ${cfg.beepMs | 0})`);
  }
  parts.push("Add-Type -AssemblyName System.Speech");
  parts.push("$s = New-Object System.Speech.Synthesis.SpeechSynthesizer");
  if (cfg.voice) {
    // 选音色失败不致命，try 一下
    parts.push(`try { $s.SelectVoice(${psQuote(cfg.voice)}) } catch {}`);
  }
  parts.push(`$s.Rate = ${cfg.rate | 0}`);
  parts.push(`$s.Speak(${psQuote(text)})`);
  return parts.join("; ");
}

function runOne(text, cfg) {
  return new Promise((resolve) => {
    const ps = spawn(
      "powershell.exe",
      ["-NoProfile", "-NonInteractive", "-Command", buildScript(text, cfg)],
      { windowsHide: true }
    );
    ps.on("error", (e) => {
      console.error("[系统之声] TTS 启动失败:", e.message);
      resolve();
    });
    ps.on("close", () => resolve());
  });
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
