# Literature Screening & Ranking

本包是玻尔 AI 产品挑战赛的 **Literature Screening & Ranking（文献筛选与排序）** Skill。挑战完整 ID 为 **challenge-2dd1f64c**（2026-12-15 登录态核实）。**3 个固定案例原文未拿到，按挑战名设计流程，未核实**。包内案例均为可重复运行的自造测试数据。

## 评分对照

| 挑战维度 | 权重 | 本包对应内容 |
| --- | ---: | --- |
| 实际效果 | 40 | `scripts/screen.py` 支持 CSV、JSON、BibTeX，容错字段、DOI/标题去重、规则排除、五项可配置评分、A/B/C/排除分级、证据句、unknown 与 PRISMA 式审计 |
| 输出质量 | 25 | Markdown 排名表易读，JSON 保留分项分数、原始输入来源、合并冲突、理由、证据句、不确定项和审计轨迹 |
| 技术实现 | 15 | 纯 Python 标准库、零第三方依赖、确定性计算、错误输入返回非零状态、单元测试与三组黄金用例 |
| 文档 | 10 | 本说明、`SKILL.md` 输入输出契约、评分量表、PRISMA 式流程、偏差清单和案例 README |
| 创新 | 10 | 标题命中比摘要命中更高的可解释相关度、每字段来源记录、冲突不静默覆盖、全文决定与自动评分分离、原文摘要证据句抽取 |
| GitHub 加分 | +5 | 设计依据为仓库外提供的 `github-research.md`，采用“小而专 Skill = 路由 + 确定性脚本 + 参考资料”的结构；不在本包虚构挑战资料或项目数据 |

## 快速开始

在本目录执行：

```bash
python3 scripts/screen.py \
  --input examples/case1-quantum-teaching/records.csv \
  --config examples/case1-quantum-teaching/config.json \
  --question "哪些量子教学研究值得优先全文复核？" \
  --format both \
  --output-prefix /tmp/quantum-screening
```

命令会把 `/tmp/quantum-screening.md` 和 `/tmp/quantum-screening.json` 写出。省略 `--output-prefix` 时，`--format md` 默认把 Markdown 写到标准输出。`--format json` 把 JSON 写到标准输出。规则、权重和阈值见各案例 `config.json`。

运行测试：

```bash
python3 -m unittest discover -s tests -v
```

## 文件清单

- `SKILL.md`：触发边界、输入输出契约、六步工作流、诚信红线和脚本入口。
- `scripts/screen.py`：标准库实现的解析、去重、规则、评分、分级、审计及 Markdown/JSON 输出。
- `references/scoring-rubric.md`：评分维度、锚点、权重调整和阈值建议。
- `references/prisma-workflow.md`：识别、去重、初筛、复筛、纳入的计数口径与双人筛选建议。
- `references/bias-checklist.md`：选择、发表、语言、数据库、确认等偏差的表现与对策。
- `examples/case1-quantum-teaching/`：CSV 量子教学案例。
- `examples/case2-battery-materials/`：JSON 电池材料案例。
- `examples/case3-single-cell-methods/`：BibTeX 单细胞方法案例，含嵌套花括号。
- `tests/test_screen.py`：标准库 `unittest` 黄金用例。
- `test-records.md`：真实运行记录的占位文件。

## 学术诚信声明

本 Skill 只整理和排序用户提供的记录。它不会检索并补写缺失文献，也不会编造文献、作者、DOI、引用、样本量或研究结果。缺失字段统一写为 `unknown`。证据句只能从输入摘要原句抽取，抽不到就写 `unknown`。示例中的标题、作者、DOI 和摘要全部是自造测试数据，不能作为真实引用。自动分级不能替代人工双人筛选，不执行 Meta 分析效应量合并。使用者应保存原始检索式、数据库、筛选者决定和全文核验记录。

本包是离线纯文本交付，不包含二进制文件，不提交任何活动或外部服务。
