# paper-to-academic-slides

把经过核对的论文证据组织成可编辑、逐页可追溯的学术演示，不把段落整段贴入幻灯片。使用时向 Skill 提供论文原件或可检索文本、既定的 PPTX 模板（若有）、受众、报告时长、页数上限以及软件约束；先从来源中摘录并人工核对证据，再依照 `SKILL.md` 制作 outline。对 PDF 逐页定位困难、来源无法读取、图像中文字无法辨认等情况保留 `unknown` 并披露不确定性；该包不负责 OCR、论文事实核验或学术结论背书。

## 调用

1. 准备符合下文结构的 UTF-8 `outline.json`；页数上限是硬限制，超限时先重排叙事。
2. 无模板时运行 `python3 scripts/paper_to_slides.py build --outline outline.json --out-dir out --aspect 16:9`。模板必须使用时加 `--template path/to/template.pptx`；模板无法解析会明确记入 `validation.json` 并退出失败，不能把回退包当成模板交付。
3. 检查 `out/validation.json`、`out/evidence_map.json`、`out/evidence_map.csv`、`out/outline.md` 和 `out/version_manifest.json`。用目标演示软件播放全部页面，并在目标机器导出 PDF 逐页复核；脚本只估算文字溢出，**不渲染、不证明演示软件可用，也不验证论文引文真实**。
4. 独立复核时运行 `python3 scripts/paper_to_slides.py validate --pptx out/presentation.pptx --outline outline.json`。不提供 outline 仍可检查 OOXML，但证据对齐与数字对账未知，不能宣称完整通过契约。

`build` 与 `validate` 都以 JSON 输出报告；没有致命结构/对账错误时返回 `0`，失败时返回 `2`。密度、估算溢出及缺少备注来源警告不会静默消失。结果目录每次成功构建会重写输出工件，因此源 outline、模板和导出文件应各自保存在单独位置。

## Outline schema

根对象：`title`、`subtitle`、`authors`、`audience`、`duration_min`、`slide_limit`、`language`、`source`、`slides`。标题、受众、语言非空；报告时长为正数；`slide_limit` 为正整数。`source` 要有 `paper_title`、`venue`（未知时写明 `unknown`）与整数或 `unknown` 年份。slides 按演讲次序排列，数量不超过 `slide_limit`；超限直接失败。

每页字段：`kind` 只能是 `title|problem|method|results|discussion|limitations|conclusion|appendix`；`title` 是主张式短标题；非标题页的 `claim` 非空；`bullets` 是短语字符串数组；`figure_ref` / `table_ref` 是原文明示的编号或 `null`；`evidence` 至少有一项（标题页也需完整的书目信息定位）；`notes` 是补充讲稿字符串；`timing_sec` 为正数秒数或省略。每条 evidence 必须写 `locator`、`quote_or_value`、`note`，三者均是字符串。图表引用必须在同页 evidence locator 中找到对应编号。

```json
{
  "title": "演示标题", "subtitle": "副标题", "authors": "作者",
  "audience": "听众", "duration_min": 15, "slide_limit": 10,
  "language": "zh",
  "source": {"paper_title": "论文题目", "venue": "期刊", "year": 2025},
  "slides": [{
    "kind": "results", "title": "主张式页标题",
    "claim": "在该条件下观察到原文报告的结果",
    "bullets": ["原文指标及条件：数值与单位"],
    "figure_ref": "Fig. 2", "table_ref": null,
    "evidence": [{"locator": "Fig. 2 / Section 3.2 / p.5",
      "quote_or_value": "原文逐字摘录或数值", "note": "原始单位、条件或未知"}],
    "notes": "从研究设计过渡，解释该条件，并补充一条答疑定位。",
    "timing_sec": 90
  }]
}
```

构建器用 Python 标准库直接写 OOXML；不依赖 PowerPoint、LibreOffice、PDF 工具、第三方包或联网。它不会读取论文 PDF、提取图表图片、重绘数据、合成 OCR、修复公式图片或核实来源。生成可编辑的是文本框、页脚、备注和证据映射；PPTX 只标注图表编号，不嵌入原图，除非人工另外通过授权编辑补入。字体不嵌入；跨机器可能回退或换行，需在播放软件中按实际字体复核。模板会保留其母版、主题和版式部件，布局选空白版式或第一版式；模板存在自定义日期、品牌内容或页脚时，文本可能受主题格式影响，应检查溢出与重叠；解析失败时回退原因写入记录且构建失败。参考 [references/slide-structure-guide.md](references/slide-structure-guide.md) 选择页型与控制密度；参考 [references/evidence-mapping.md](references/evidence-mapping.md) 写可复查定位；最小虚构样例及执行步骤见 [examples/README.md](examples/README.md)。
