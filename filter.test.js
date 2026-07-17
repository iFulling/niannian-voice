// 系统之声 —— 过滤逻辑回归测试
// 运行：node filter.test.js
const assert = require("assert");
const { filterText, isNoiseLine } = require("./filter.js");

let pass = 0;
let fail = 0;

function eq(name, actual, expected) {
  try {
    assert.strictEqual(actual, expected);
    pass++;
  } catch (e) {
    fail++;
    console.error(`✗ ${name}`);
    console.error(`    期望: ${JSON.stringify(expected)}`);
    console.error(`    实际: ${JSON.stringify(actual)}`);
  }
}

// —— 代码块 ——
eq("代码块整段去掉", filterText("```js\nconst x = 1;\n```\n这段不该念。"), "这段不该念。");
eq(
  "未闭合围栏后文本一并丢弃",
  filterText("```\nnode --check foo.js\n后文本"),
  ""
);

// —— 行内代码三种模式 ——
// 注：* 作为 markdown 符号会被去掉（朗读不该念「星号」），空白最终压成单空格
eq("行内代码 strip 留文字", filterText("方案是 tail `*.jsonl` 最稳。"), "方案是 tail .jsonl 最稳。");
eq("行内代码 drop 去掉", filterText("方案是 tail `*.jsonl` 最稳。", { inlineCode: "drop" }), "方案是 tail 最稳。");
eq("行内代码 say 念代码", filterText("方案是 `x` 最稳。", { inlineCode: "say" }), "方案是 （代码） 最稳。");

// —— markdown 结构 ——
eq("粗体", filterText("叫**系统之声**的项目"), "叫系统之声的项目");
eq("斜体", filterText("这是*重点*内容"), "这是重点内容");
eq("链接留文字", filterText("详见 [README](README.md) 说明"), "详见 README 说明");
eq("图片去掉", filterText("看图 ![alt](a.png) 结束"), "看图 结束");
eq("标题/列表结构符", filterText("# 标题\n## 二级\n- 项一\n1. 有序"), "标题 二级 项一 有序");

// —— 表格 ——
eq("表格无首尾逗号", filterText("| 方案 | 难度 |\n|------|------|\n| tail | 低 |"), "方案，难度，tail，低");

// —— 整行噪音 ——
eq("纯 URL 丢弃", filterText("https://example.com/foo"), "");
eq("纯 Windows 路径丢弃", filterText("C:\\Users\\iFulling\\.claude\\projects"), "");
eq("纯 Unix 路径丢弃", filterText("/usr/local/bin/node"), "");
eq("纯相对路径丢弃", filterText("./src/foo.js"), "");
eq("纯 JSON 行丢弃", filterText('{"type":"assistant"}'), "");

// —— 组合 ——
eq(
  "混合段落",
  filterText("首选**方案①**：读 `*.jsonl` 文件最稳，详见 [说明](README.md)。"),
  "首选方案①：读 .jsonl 文件最稳，详见 说明。"
);
eq("空输入", filterText(""), "");
eq("纯代码块 -> 空", filterText("```\nfoo\n```"), "");

// —— isNoiseLine 直测 ——
eq("isNoiseLine 空行", isNoiseLine("   "), true);
eq("isNoiseLine 正常句", isNoiseLine("这是一句话"), false);

console.log(`\n通过 ${pass}，失败 ${fail}`);
process.exit(fail ? 1 : 0);
