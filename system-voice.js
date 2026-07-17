#!/usr/bin/env node
// 系统之声 —— 主程序
// 监控 Claude Code 最新会话日志（JSONL），出现新的 assistant 文本就过滤后朗读。

const fs = require("fs");
const path = require("path");
const os = require("os");

const cfg = require("./config");
const { filterText } = require("./filter");
const { speak } = require("./tts");

// ---- 定位会话日志目录 ----
function projectsRoot() {
  return cfg.projectsRoot || path.join(os.homedir(), ".claude", "projects");
}

// 递归找出所有 .jsonl，返回 [{file, mtime}]
function listJsonl(root) {
  const out = [];
  let dirs;
  try {
    dirs = fs.readdirSync(root, { withFileTypes: true });
  } catch {
    return out;
  }
  for (const d of dirs) {
    const full = path.join(root, d.name);
    if (d.isDirectory()) {
      if (cfg.projectDir && d.name !== cfg.projectDir) continue;
      for (const f of fs.readdirSync(full)) {
        if (f.endsWith(".jsonl")) {
          try {
            out.push({ file: path.join(full, f), mtime: fs.statSync(path.join(full, f)).mtimeMs });
          } catch {}
        }
      }
    } else if (d.name.endsWith(".jsonl")) {
      out.push({ file: full, mtime: d.mtime ? d.mtime : 0 });
    }
  }
  return out;
}

// 挑 mtime 最新的会话文件（= 当前正在聊的那个）
function pickLatest() {
  const all = listJsonl(projectsRoot());
  if (!all.length) return null;
  all.sort((a, b) => b.mtime - a.mtime);
  return all[0].file;
}

// ---- 从一行 JSONL 里抽 assistant 的 text 块 ----
// 返回 [{uuid, text}]，非 assistant / 无 text 返回 []
function extractTexts(line) {
  let ev;
  try {
    ev = JSON.parse(line);
  } catch {
    return []; // 容错：半截行 / 损坏行直接跳过
  }
  if (!ev || ev.type !== "assistant" || !ev.message) return [];
  const content = ev.message.content;
  if (!Array.isArray(content)) return [];
  const uuid = ev.uuid || "";
  const texts = [];
  for (let i = 0; i < content.length; i++) {
    const b = content[i];
    if (b && b.type === "text" && typeof b.text === "string") {
      // 同一事件可能有多个 text 块，用 uuid#i 做唯一键
      texts.push({ key: `${uuid}#${i}`, text: b.text });
    }
  }
  return texts;
}

// 截断超长文本
function clamp(s, max) {
  if (!max || s.length <= max) return s;
  return s.slice(0, max).trimEnd() + "……";
}

// ---- 主循环 ----
const spoken = new Set();     // 已念过的 key，去重
let currentFile = null;
let offset = 0;               // 已读到的字节位置（tail）
let carry = "";               // 跨读的半截行缓冲

function processChunk(chunk, { silent }) {
  const data = carry + chunk;
  const lines = data.split(/\r?\n/);
  carry = lines.pop();        // 最后一段可能不完整，留到下次
  for (const line of lines) {
    if (!line.trim()) continue;
    for (const { key, text } of extractTexts(line)) {
      if (spoken.has(key)) continue;
      spoken.add(key);
      if (silent) continue;   // backlog 静默模式：登记但不念
      const clean = clamp(filterText(text, cfg), cfg.maxLen);
      if (!clean) continue;
      const line2 = cfg.prefix ? cfg.prefix + clean : clean;
      console.log("\n🔔 叮——");
      console.log("🔊 「" + line2 + "」");
      speak(line2, cfg);
    }
  }
}

function readNew(file, { silent }) {
  let stat;
  try {
    stat = fs.statSync(file);
  } catch {
    return;
  }
  // 文件被截断/轮转：重置
  if (stat.size < offset) {
    offset = 0;
    carry = "";
  }
  if (stat.size === offset) return;
  const fd = fs.openSync(file, "r");
  try {
    const len = stat.size - offset;
    const buf = Buffer.alloc(len);
    fs.readSync(fd, buf, 0, len, offset);
    offset = stat.size;
    processChunk(buf.toString("utf8"), { silent });
  } finally {
    fs.closeSync(fd);
  }
}

function tick() {
  const latest = pickLatest();
  if (!latest) return;
  if (latest !== currentFile) {
    // 切到新会话文件
    currentFile = latest;
    carry = "";
    console.log("\n[系统之声] 已锁定最新会话：" + path.basename(latest));
    if (cfg.speakBacklog) {
      offset = 0;
      readNew(latest, { silent: false });
    } else {
      // 只念之后的新内容：把已有内容登记为「已念」，从末尾开始 tail
      offset = 0;
      readNew(latest, { silent: true });
    }
    return;
  }
  readNew(latest, { silent: false });
}

function main() {
  console.log("[系统之声] 正在监听 Claude Code 会话…");
  console.log("[系统之声] 日志目录：" + projectsRoot());
  const first = pickLatest();
  if (!first) {
    console.log("[系统之声] 暂未找到会话日志（*.jsonl），等待中…");
  }
  tick();
  setInterval(tick, cfg.pollInterval);
}

main();
