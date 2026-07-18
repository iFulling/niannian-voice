# 系统之声 —— 文本过滤
# 把 AI 的 markdown 输出洗成「人话」，剔除代码/结构/符号，只留能念的自然语言。
# 由 filter.js 逐条移植（JS 正则 → Python re），行为对齐 filter_test.py。

import re

# emoji / 箭头 / 框线 / dingbats（✅❌ → ┐ 等）—— 朗读念不出，直接剥掉
_SYMBOLS = re.compile(
    "["
    "\U0001F000-\U0001FAFF"  # emoji、图形符号
    "\U00002600-\U000027BF"  # 杂项符号 + dingbats（✅❌☀ 等）
    "\U0001F1E6-\U0001F1FF"  # 区域指示符
    "\U00002190-\U000021FF"  # 箭头 → ← ↑ ↓
    "\U00002B00-\U00002BFF"  # 更多箭头/符号
    "\U00002500-\U0000257F"  # 框线 ┐ ┘ ├ ─ │
    "\U0000FE00-\U0000FE0F"  # 变体选择符
    "–—"           # – —
    "]"
)

# 行内路径 / 含斜杠的代码味串：一段「不含中文、且含 / 或 \」的连续字符
# （如 voices/vits-melo、.claude/projects、a/b/c.py）
_INLINE_PATH = re.compile(r"[^\s一-鿿]*[\\/]+[^\s一-鿿]*")


def is_noise_line(line):
    """整行判定：纯 URL / 纯路径 / 纯 JSON 片段这类不适合朗读的行，整行丢掉。"""
    t = line.strip()
    if not t:
        return True
    # 纯 URL
    if re.match(r'^https?://\S+$', t):
        return True
    # 纯 Windows/Unix 路径（含盘符或以 / 开头，且看起来像路径）
    if re.match(r'^([a-zA-Z]:[\\/]|/|\.{1,2}[\\/])\S*$', t) and re.search(r'[\\/]', t):
        return True
    # 纯 JSON / 对象片段
    if re.match(r'^[{}\[\]]', t) and re.search(r'[{}\[\]":]', t):
        return True
    # markdown 表格行（以 | 开头或结尾、且 ≥2 个 |）整行丢弃 —— 表格数据念出来是噪音；
    # 限定「开头或结尾是 |」是为了不误伤正文里偶尔的 a || b
    if t.count('|') >= 2 and (t.startswith('|') or t.endswith('|')):
        return True
    return False


def clean_inline(line, inline_code):
    """单行内联清洗：去掉 markdown 符号，展开链接，处理行内代码。"""
    s = line

    # 图片 ![alt](url) -> 去掉
    s = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', s)
    # 链接 [text](url) -> 留 text
    s = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', s)

    # 行内代码 `code`
    if inline_code == 'drop':
        s = re.sub(r'`[^`]*`', '', s)
    elif inline_code == 'say':
        s = re.sub(r'`[^`]*`', '（代码）', s)
    else:
        # strip：去反引号留文字
        s = re.sub(r'`([^`]*)`', r'\1', s)

    # 粗体/斜体星号、下划线强调
    s = re.sub(r'\*\*([^*]+)\*\*', r'\1', s)
    s = re.sub(r'\*([^*]+)\*', r'\1', s)
    s = re.sub(r'__([^_]+)__', r'\1', s)

    # 行首 markdown 结构符号：标题 #、引用 >、列表 - * +、有序列表 1.
    s = re.sub(r'^\s*#{1,6}\s*', '', s)
    s = re.sub(r'^\s*>\s?', '', s)
    s = re.sub(r'^\s*[-*+]\s+', '', s)
    s = re.sub(r'^\s*\d+\.\s+', '', s)

    # 行内路径 / 含斜杠的代码味串（如 voices/vits-melo、a/b/c.py）整段剥掉
    s = _INLINE_PATH.sub('', s)

    # emoji / 箭头 / 框线等符号剥掉（朗读念不出来）
    s = _SYMBOLS.sub('', s)

    # 残留的成对符号收尾（含竖线 —— 表格整行已在 is_noise_line 丢弃，这里清零星残留）
    s = re.sub(r'[`*_#>|]', '', s)

    return s.strip()


def filter_text(raw, opts=None):
    """主过滤：输入一段 assistant 文本，输出可朗读的纯文字（可能为空）。"""
    opts = opts or {}
    inline_code = opts.get('inlineCode') or 'strip'

    # 1) 去掉 ```...``` 围栏代码块（含未闭合的尾块）
    text = re.sub(r'```[\s\S]*?```', ' ', raw)
    text = re.sub(r'```[\s\S]*$', ' ', text)

    # 2) 逐行清洗
    out = []
    for line in re.split(r'\r?\n', text):
        if is_noise_line(line):
            continue
        cleaned = clean_inline(line, inline_code)
        if cleaned:
            out.append(cleaned)

    # 3) 合并、压空白，并清理表格竖线转义留下的孤立/首尾逗号
    s = ' '.join(out)
    s = re.sub(r'\s{2,}', ' ', s)
    s = re.sub(r'，\s*，', '，', s)      # 连续逗号合一
    s = re.sub(r'(^|\s)，+', r'\1', s)   # 行/段首逗号
    s = re.sub(r'，+(\s|$)', r'\1', s)   # 行/段尾逗号
    s = re.sub(r'\s{2,}', ' ', s)
    return s.strip()
