# Experimental Parameter Optimization（实验参数优化 Skill）

玻尔 AI 产品挑战赛（2026 年 12 月期）专用 Skill 包：面向带约束的连续实验参数优化，提供 DOE 实验设计、二次响应面分析与贝叶斯优化（GP + EI）下一轮推荐，纯文本、纯 Python 标准库、零依赖。

## 诚实标注（提交前须知）

- 挑战完整 ID 为 `challenge-ec02b694`（2026-12-15 登录态核实）。
- 评分维度（2026-12-15 登录态核实）：实际效果 40（完成度 15、正确性 15、完整性 5、可验证性 5）、增益 25、创新 15、可靠性 10、生态 10，GitHub 链接 +5（本包暂未含 GitHub 链接，待补充）。
- **3 个固定评测案例原文尚未拿到、未核实**；本包按挑战名与概要（约束优化、DOE/贝叶斯）设计通用但具体的处理流程。`examples/` 中三个案例（材料合成、电解液配比、酶反应）为**自造同类测试案例，非固定案例**，其数据由案例说明中明示的合成公式生成，不冒充真实实验数据。
- 设计借鉴同目录上层调研的通用决策：小而专、确定性脚本算数值（LLM 只解读不心算）、JSON + Markdown 双输出、零重依赖、黄金用例测试、边界诚实标注。

## 快速开始

```bash
# 生成实验设计（材料合成案例：LHS + 温度上限约束）
python3 scripts/optimize.py --input examples/material-synthesis-input.json --format both

# 分析已有数据（酶反应案例：二次响应面找最优点）
python3 scripts/optimize.py --input examples/enzyme-reaction-input.json --format markdown

# 贝叶斯优化推荐下一轮（电解液配比案例：GP + EI，组分和为 1）
python3 scripts/optimize.py --input examples/battery-electrolyte-input.json --format json

# 运行测试
python3 -m unittest discover -s tests -v
```

输入 JSON 规格见 `SKILL.md`。三种模式：`design`（全因子/部分因子/LHS/CCD/Box-Behnken + 约束过滤）、`analyze`（二次响应面 + 约束内预测最优）、`recommend`（RBF 核 GP + Expected Improvement 推荐 top-N）。

## 文件清单

| 文件 | 说明 |
|---|---|
| `SKILL.md` | 触发/不触发、五步工作流、输入输出规格、边界与安全 |
| `scripts/optimize.py` | 核心脚本（纯标准库）：DOE 生成、约束过滤、响应面、GP/EI、CLI |
| `references/method-selection.md` | 方法选择表、点数公式、优缺点 |
| `references/constraints-and-safety.md` | 约束类型清单、安全清单、停止准则 |
| `examples/material-synthesis-*` | 自造案例 A：温度/时间/浓度，产率最大化，温度上限约束（design） |
| `examples/battery-electrolyte-*` | 自造案例 B：电解液配比，组分和约束（recommend） |
| `examples/enzyme-reaction-*` | 自造案例 C：pH/温度/底物浓度，活性最大化，pH 安全范围（analyze） |
| `tests/test_optimize.py` | unittest：LHS 分层、点数公式、约束过滤、已知二次函数最优找回、EI、CLI 端到端 |
| `test-records.md` | 真实运行命令、输出与通过情况、包体大小 |

## 评分维度对应

- **实际效果（40）**：五种 DOE 方法、线性/总和/上下界约束过滤（报告过滤数与原因）、二次响应面、GP+EI 推荐、随机化运行顺序、配比归一化、错误输入清晰报错。
- **输出质量（25）**：Markdown 报告（因子表、设计表、模型系数表、推荐表、警告）+ 机器可读 JSON 双输出；区分最佳观测与预测最优；探索/利用属性标注。
- **技术实现（15）**：纯标准库实现最小二乘（高斯消元）、Cholesky GP 后验、EI 解析式、按分辨率优化的部分因子生成元选择；种子可复现。
- **文档（10）**：SKILL.md 工作流与规格、两份 references、三个可运行案例、测试记录。
- **创新（10）**：约束过滤与设计完整性的联动警告（过滤破坏正交性/分层时提示重做范围而非硬用残缺设计）、配比归一化对设计结构的诚实说明、批量推荐的最小距离多样性选择。
