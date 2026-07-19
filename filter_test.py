# 系统之声 —— 过滤逻辑回归测试
# 运行：python filter_test.py
# 由 filter.test.js 移植，验收 filter.py 的正则与 JS 版等价。

from filter import filter_text, is_noise_line

_pass = 0
_fail = 0


def eq(name, actual, expected):
    global _pass, _fail
    if actual == expected:
        _pass += 1
    else:
        _fail += 1
        print(f"✗ {name}")
        print(f"    期望: {expected!r}")
        print(f"    实际: {actual!r}")


# —— 代码块 ——
eq("代码块整段去掉", filter_text("```js\nconst x = 1;\n```\n这段不该念。"), "这段不该念。")
eq("未闭合围栏后文本一并丢弃", filter_text("```\nnode --check foo.js\n后文本"), "")

# —— 行内代码三种模式 ——
# 注：* 作为 markdown 符号会被去掉（朗读不该念「星号」），空白最终压成单空格
eq("行内代码 strip 留文字", filter_text("方案是 tail `*.jsonl` 最稳。"), "方案是 tail .jsonl 最稳。")
eq("行内代码 drop 去掉", filter_text("方案是 tail `*.jsonl` 最稳。", {"inlineCode": "drop"}), "方案是 tail 最稳。")
eq("行内代码 say 念代码", filter_text("方案是 `x` 最稳。", {"inlineCode": "say"}), "方案是（代码）最稳。")

# —— 行内代码 smart 模式：标识符拆词念、含符号的念「代码」 ——
eq("smart 标识符拆词", filter_text("改 `extract_texts` 函数", {"inlineCode": "smart"}), "改 extract texts 函数")
eq("smart 驼峰拆词", filter_text("看 `dropStale` 配置", {"inlineCode": "smart"}), "看 drop Stale 配置")
eq("smart 含符号念代码", filter_text('绑死 `type=="x"` 判断', {"inlineCode": "smart"}), "绑死代码判断")
eq("smart 文件名念代码", filter_text("在 `a.py` 里", {"inlineCode": "smart"}), "在代码里")
eq("smart hash 念代码", filter_text("提交 `310da9b` 那批", {"inlineCode": "smart"}), "提交代码那批")
eq("smart 长数字念代码", filter_text("编号 `3260246` 很长", {"inlineCode": "smart"}), "编号代码很长")
eq("smart 短字母数字保留", filter_text("格式 `mp3` 和 `utf8` 呢", {"inlineCode": "smart"}), "格式 mp3 和 utf8 呢")

# —— markdown 结构 ——
eq("粗体", filter_text("叫**系统之声**的项目"), "叫系统之声的项目")
eq("斜体", filter_text("这是*重点*内容"), "这是重点内容")
eq("链接留文字", filter_text("详见 [README](README.md) 说明"), "详见 README 说明")
eq("图片去掉", filter_text("看图 ![alt](a.png) 结束"), "看图结束")
eq("标题/列表结构符", filter_text("# 标题\n## 二级\n- 项一\n1. 有序"), "标题，二级，项一，有序")

# —— 行间连接：多行之间按标点补逗号，让引擎能分句（引擎只按标点切、不切空格）——
eq("多行无标点补逗号", filter_text("修复完成\n改了两个文件"), "修复完成，改了两个文件")
eq("前行已有句号不重复补", filter_text("改好了。\n再试试"), "改好了。再试试")
eq("前行逗号结尾不退化为空格", filter_text("首先，\n然后呢"), "首先，然后呢")

# —— 行内空格：纯中文之间的空格抹掉，中英之间的必要空格保留 ——
eq("中文间空格压掉", filter_text("我改了 两个 文件"), "我改了两个文件")
eq("中英之间空格保留", filter_text("先跑 npm test 再说"), "先跑 npm test 再说")

# —— 表格：整段丢弃（数据念出来是噪音）——
eq("表格整段丢弃", filter_text("| 方案 | 难度 |\n|------|------|\n| tail | 低 |"), "")
eq("正文双竖线不整行丢弃", filter_text("可以用 `a || b` 判断"), "可以用 a b 判断")

# —— 符号 / 路径（真实使用暴露的噪音）——
eq("emoji 去掉", filter_text("全部完成 ✅ 收工"), "全部完成收工")
eq("右箭头转到", filter_text("本地 → 云端 都行"), "本地到云端都行")
eq("真文件路径仍剥", filter_text("看 src/app.py 文件"), "看文件")
eq("无扩展名裸目录保留", filter_text("放到 voices/vits-melo 目录"), "放到 voices/vits-melo 目录")
eq("日期不当路径剥", filter_text("会议 3/15 号"), "会议 3/15 号")
eq("分数不当路径剥", filter_text("比例 1/2 开"), "比例 1/2 开")
eq("缩写不当路径剥", filter_text("参数 N/A 哦"), "参数 N/A 哦")
eq("邮箱替换成邮箱地址", filter_text("邮箱：ifulling@163.com，用于提交"), "邮箱：邮箱地址，用于提交")
eq("裸域名念网址", filter_text("访问 github.com 看看"), "访问网址看看")
eq("URL 念网址", filter_text("打开 https://example.com/a 页面"), "打开网址页面")
eq("小数不误当域名", filter_text("版本 3.14 稳定"), "版本 3.14 稳定")

# —— 整行噪音 ——
eq("纯 URL 丢弃", filter_text("https://example.com/foo"), "")
eq("纯 Windows 路径丢弃", filter_text(r"C:\Users\iFulling\.claude\projects"), "")
eq("纯 Unix 路径丢弃", filter_text("/usr/local/bin/node"), "")
eq("纯相对路径丢弃", filter_text("./src/foo.js"), "")
eq("纯 JSON 行丢弃", filter_text('{"type":"assistant"}'), "")

# —— 组合 ——
eq(
    "混合段落",
    filter_text("首选**方案①**：读 `*.jsonl` 文件最稳，详见 [说明](README.md)。"),
    "首选方案①：读 .jsonl 文件最稳，详见说明。",
)
eq("空输入", filter_text(""), "")
eq("纯代码块 -> 空", filter_text("```\nfoo\n```"), "")

# —— is_noise_line 直测 ——
eq("is_noise_line 空行", is_noise_line("   "), True)
eq("is_noise_line 正常句", is_noise_line("这是一句话"), False)

print(f"\n通过 {_pass}，失败 {_fail}")
raise SystemExit(1 if _fail else 0)
