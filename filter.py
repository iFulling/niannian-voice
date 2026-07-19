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

# 行内文件/系统路径：只剥「真·路径」——① ./ ../ 或盘符 C:\ 开头；② 含斜杠且带文件扩展名
# （voices/test.wav、a/b/c.py）。老版把「任何含斜杠的非中文串」一律当路径剥，是为了迁就读不了
# 符号的旧 TTS；CosyVoice3 能正常读数字/符号，那种一刀切会误杀日期 3/15、分数 1/2、缩写 N/A、
# 并列 and/or。故收紧：只剥明确像路径的，宁可漏剥无扩展名的裸目录（大模型也读得出）也不误删词。
_INLINE_PATH = re.compile(
    r"(?:[A-Za-z]:[\\/]|\.\.?[\\/])[^\s，。！？；：、]*"
    r"|[^\s，。！？；：、]*[\\/][^\s，。！？；：、]*\.[A-Za-z][A-Za-z0-9]{0,5}(?![A-Za-z0-9])"
)

# 汉字 + 中日韩标点 + 全角符号：这类字符彼此之间中文不分词、本不该有空格。把 markdown
# 符号/emoji/路径剥离后，常留下「中文 空格 中文」的空隙（如 `**两个**` → 两个 两侧空格），
# 念出来是别扭的停顿。删掉「两侧都是这类字符」的空格即可抹平；而「至少一侧是拉丁字母/
# 数字」的空格（中英混排的 "npm test"、"读 .jsonl"）是必要边界，保留不动。
_CJK = r"一-鿿　-〿＀-￯"
_CJK_GAP = re.compile(rf"(?<=[{_CJK}]) +(?=[{_CJK}])")

# 邮箱地址：逐字念是「i f u at 一百六十三 dot com」的乱码（里头数字会被读成整数、.com 还会被
# 分句从点处切开），整体替换成「邮箱地址」四个字，干净明了。
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# 网址/域名：带协议的 URL（http(s)://…），或裸域名（字母数字 + 常见顶级域结尾）。逐字念是
# 「h t t p 冒号斜杠」或「x 点 com」的乱码、点还会被分句切开，整体替换成「网址」。TLD 后用
# (?![a-zA-Z]) 收尾——既兼容中文紧贴（github.com看），又避开 .commit 这类词；也不误伤 3.14
# （14 不是白名单 TLD）。放在邮箱替换之后（邮箱已先摘走）。
_URL = re.compile(
    r"https?://\S+"
    r"|[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*"
    r"\.(?:com|cn|net|org|io|gov|edu|co|me|xyz|top|vip|info|app|dev)(?![A-Za-z])(?:/\S*)?"
)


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


# 行内代码 `code` 的「智能」朗读（inlineCode="smart"）：纯标识符（字母/数字/下划线）拆成空格
# 好念（extract_texts → extract texts、dropStale → drop Stale）；含符号的（==、括号、点号、
# 路径斜杠等）念不出、统一念「代码」，避免把「type 等于等于 assistant」这种乱码读出来。
_IDENT = re.compile(r"[A-Za-z0-9_]+")


def _readable_code(m):
    c = m.group(1).strip()
    if not c:
        return ""
    if _IDENT.fullmatch(c):
        # commit hash / 长编号这种念不出的乱串（含 4 位以上连续数字、或 7 位以上字母数字
        # 混合）念出来是「三百一十 da 九 b」的天书 → 念「代码」；mp3/utf8/sha256/extract_texts
        # 这些短的、可读的照旧拆词或保留。
        if re.search(r"\d{4,}", c) or (len(c) >= 7 and re.search(r"[A-Za-z]", c) and re.search(r"\d", c)):
            return "代码"
        w = c.replace("_", " ")                            # 下划线转空格
        return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", w)   # 驼峰转空格
    return "代码"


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
    elif inline_code == 'smart':
        # 智能：标识符拆词念、含符号的念「代码」（见 _readable_code）
        s = re.sub(r'`([^`]*)`', _readable_code, s)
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

    # 邮箱地址整体替换成「邮箱地址」（逐字念全是乱码，见 _EMAIL）
    s = _EMAIL.sub('邮箱地址', s)
    # 网址/域名整体替换成「网址」（http(s):// 或裸域名，见 _URL；邮箱已先摘走）
    s = _URL.sub('网址', s)
    # 行内路径 / 含斜杠的代码味串（如 voices/vits-melo、a/b/c.py）整段剥掉
    s = _INLINE_PATH.sub('', s)

    # 右箭头 → ⇒ 转成「到」（大模型能读出语义，如「本地 → 云端」= 本地到云端），
    # 须在下面 _SYMBOLS 剥箭头之前处理。其余箭头（← ↑ ↓ 等）仍随 _SYMBOLS 剥掉。
    s = re.sub(r'\s*[→⇒]\s*', '到', s)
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

    # 3) 行间连接：引擎只按标点分句、不切空格（见 tts.py / cosyvoice_engine.py 的
    #    _CLAUSE_SPLIT）。标题、列表项、段落这些行经 clean_inline 后行尾往往不带标点，
    #    若像以前那样用空格把多行连起来，好几行会被粘成「一句」丢给 TTS，断句发懵。
    #    这里让前一行以句末标点收尾就直接接、否则补一个逗号，使每个 markdown 行成为
    #    独立的分句单元。只动行间——行内空格（中英混排的 "npm test" 等）原样保留。
    _end = "，。！？；、,.!?;：:"
    parts = []
    for i, seg in enumerate(out):
        parts.append(seg)
        if i != len(out) - 1 and seg[-1] not in _end:
            parts.append("，")
    s = "".join(parts)
    s = re.sub(r'\s{2,}', ' ', s)        # 行内多空格压成一个
    s = _CJK_GAP.sub('', s)              # 抹掉纯中文之间的空格（中英之间的必要空格保留）
    s = re.sub(r'，\s*，', '，', s)       # 连续逗号合一（补出来的 + 原有的）
    s = re.sub(r'(^|\s)，+', r'\1', s)    # 段首 / 空格后的孤立逗号删掉
    s = re.sub(r'[，、]+$', '', s)        # 段尾多余的逗号 / 顿号删掉
    return s.strip()
