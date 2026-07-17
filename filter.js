// 系统之声 —— 文本过滤
// 把 AI 的 markdown 输出洗成「人话」，剔除代码/结构/符号，只留能念的自然语言。

// 整行判定：纯 URL / 纯路径 / 纯 JSON 片段这类不适合朗读的行，整行丢掉。
function isNoiseLine(line) {
  const t = line.trim();
  if (!t) return true;
  // 纯 URL
  if (/^https?:\/\/\S+$/.test(t)) return true;
  // 纯 Windows/Unix 路径（含盘符或以 / 开头，且看起来像路径）
  if (/^([a-zA-Z]:[\\/]|\/|\.{1,2}[\\/])[^\s]*$/.test(t) && /[\\/]/.test(t)) return true;
  // 纯 JSON / 对象片段
  if (/^[{}\[\]]/.test(t) && /[{}\[\]":]/.test(t)) return true;
  // markdown 表格分隔行 |---|---|
  if (/^\|?[\s:|-]+\|[\s:|-]*$/.test(t) && t.includes("-")) return true;
  return false;
}

// 单行内联清洗：去掉 markdown 符号，展开链接，处理行内代码。
function cleanInline(line, inlineCode) {
  let s = line;

  // 图片 ![alt](url) -> 去掉
  s = s.replace(/!\[[^\]]*\]\([^)]*\)/g, "");
  // 链接 [text](url) -> 留 text
  s = s.replace(/\[([^\]]+)\]\([^)]*\)/g, "$1");

  // 行内代码 `code`
  if (inlineCode === "drop") {
    s = s.replace(/`[^`]*`/g, "");
  } else if (inlineCode === "say") {
    s = s.replace(/`[^`]*`/g, "（代码）");
  } else {
    // strip：去反引号留文字
    s = s.replace(/`([^`]*)`/g, "$1");
  }

  // 粗体/斜体星号、下划线强调
  s = s.replace(/\*\*([^*]+)\*\*/g, "$1");
  s = s.replace(/\*([^*]+)\*/g, "$1");
  s = s.replace(/__([^_]+)__/g, "$1");

  // 行首 markdown 结构符号：标题 #、引用 >、列表 - * +、有序列表 1.
  s = s.replace(/^\s*#{1,6}\s*/, "");
  s = s.replace(/^\s*>\s?/, "");
  s = s.replace(/^\s*[-*+]\s+/, "");
  s = s.replace(/^\s*\d+\.\s+/, "");

  // 表格竖线转成停顿
  s = s.replace(/\s*\|\s*/g, "，");

  // 残留的成对符号收尾
  s = s.replace(/[`*_#>]/g, "");

  return s.trim();
}

// 主过滤：输入一段 assistant 文本，输出可朗读的纯文字（可能为空）。
function filterText(raw, opts = {}) {
  const inlineCode = opts.inlineCode || "strip";

  // 1) 去掉 ```...``` 围栏代码块（含未闭合的尾块）
  let text = raw.replace(/```[\s\S]*?```/g, " ");
  text = text.replace(/```[\s\S]*$/g, " ");

  // 2) 逐行清洗
  const out = [];
  for (const line of text.split(/\r?\n/)) {
    if (isNoiseLine(line)) continue;
    const cleaned = cleanInline(line, inlineCode);
    if (cleaned) out.push(cleaned);
  }

  // 3) 合并、压空白，并清理表格竖线转义留下的孤立/首尾逗号
  return out
    .join(" ")
    .replace(/\s{2,}/g, " ")
    .replace(/，\s*，/g, "，") // 连续逗号合一
    .replace(/(^|\s)，+/g, "$1") // 行/段首逗号
    .replace(/，+(\s|$)/g, "$1") // 行/段尾逗号
    .replace(/\s{2,}/g, " ")
    .trim();
}

module.exports = { filterText, isNoiseLine, cleanInline };
