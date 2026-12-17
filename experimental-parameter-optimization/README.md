# Experimental Parameter Optimization（实验参数优化 Skill）

玻尔 AI 产品挑战赛（2026 年 12 月期）专用 Skill 包：面向带约束的连续实验参数优化，提供 DOE 实验设计、二次响应面分析与贝叶斯优化（GP + EI）下一轮推荐，纯文本、纯 Python 标准库、零依赖。

## 诚实标注（提交前须知）

- 挑战完整 ID 为 `challenge-ec02b694`（2026-12-15 登录态核实）。
- 评分维度（2026-12-15 登录态核实）：实际效果 40（完成度 15、正确性 15、完整性 5、可验证性 5）、增益 25、创新 15、可靠性 10、生态 10，GitHub 链接 +5（本包暂未含 GitHub 链接，待补充）。
- 固定评测时由 Harness 注入 `/input/case.json`、`task.md` 与 artifacts；Skill 要求运行时读取原文并保留 `output_contract` 字段。`examples/` 的材料合成、电解液配比、酶反应和资源合同案例均为**自造同类测试案例，非固定案例**，不冒充真实实验、供应商报价、安全审批或实测响应。
- 设计借鉴同目录上层调研的通用决策：小而专、确定性脚本算数值（LLM 只解读不心算）、JSON + Markdown 双输出、零重依赖、黄金用例测试、边界诚实标注。

## 快速开始

```bash
# 生成实验设计（材料合成案例：LHS + 温度上限约束）
python3 scripts/optimize.py --input examples/material-synthesis-input.json --format both

# 分析已有数据（酶反应案例：二次响应面找最优点）
python3 scripts/optimize.py --input examples/enzyme-reaction-input.json --format markdown

# 贝叶斯优化推荐下一轮（电解液配比案例：GP + EI，组分和为 1）
python3 scripts/optimize.py --input examples/battery-electrolyte-input.json --format json

# 校验三个有限域方案、逐项成本和预订合同（合成示例）
python3 scripts/plan_check.py examples/bounded-contracts.json

# 运行测试
python3 -m unittest discover -s tests -v
```

输入 JSON 规格见 `SKILL.md`。三种模式：`design`（全因子/部分因子/LHS/CCD/Box-Behnken + 约束过滤）、`analyze`（二次响应面 + 约束内预测最优）、`recommend`（RBF 核 GP + Expected Improvement 推荐 top-N）。

## 文件清单

| 文件 | 说明 |
|---|---|
| `SKILL.md` | 触发/不触发、五步工作流、输入输出规格、边界与安全 |
| `scripts/optimize.py` | 核心脚本（纯标准库）：DOE 生成、约束过滤、响应面、GP/EI、CLI |
| `scripts/plan_check.py` | 有限域与步进、表达式/比例/互斥/批量/容量约束、合同成本与预订校验 |
| `references/method-selection.md` | 方法选择表、点数公式、优缺点 |
| `references/constraints-and-safety.md` | 约束类型清单、安全清单、停止准则 |
| `examples/material-synthesis-*` | 自造案例 A：温度/时间/浓度，产率最大化，温度上限约束（design） |
| `examples/battery-electrolyte-*` | 自造案例 B：电解液配比，组分和约束（recommend） |
| `examples/enzyme-reaction-*` | 自造案例 C：pH/温度/底物浓度，活性最大化，pH 安全范围（analyze） |
| `examples/bounded-contracts.*` | 自造三方案示例：参数域与步进、差异策略、固定费/阶梯价、预算/预订对账 |
| `tests/test_optimize.py` | unittest：LHS 分层、点数公式、约束过滤、已知二次函数最优找回、EI、CLI 端到端 |
| `tests/test_plan_check.py` | unittest：有限域、扩展约束、合同算术、无法判定、候选差异与不可行性 |
| `test-records.md` | 真实运行命令、输出与通过情况、包体大小 |

## 评分维度对应

- **实际效果（40）**：DOE 生成、响应面与 GP+EI 分析，加上有限域、约束、预算和合同检查。
- **增益（25）**：来源可定位、候选方案可复核，预算与预订信息逐项对账。
- **创新（15）**：三个差异化、版本化候选方案，结构化检查通过/违反/无法判定。
- **可靠性（10）**：标准库确定性计算、固定和阶梯费用重算、27 项单元测试。
- **生态（10）**：Skill 工作流、参考资料、示例和测试记录可直接复用。
