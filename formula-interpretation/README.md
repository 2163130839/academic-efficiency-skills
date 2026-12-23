# Formula Interpretation（公式解读）

这是玻尔 AI 产品挑战赛专用的纯文本 Skill 包。它把公式的词法检查、括号配平、量纲代数、安全数值算例、报告值对账和中心差分敏感度交给本地标准库脚本，把语义解释交给调用它的语言模型。

## 挑战信息与诚实标注

- 挑战完整 ID 为 `challenge-7c37626c`。
- 评分维度为实际效果 40（完成度 15、正确性 15、完整性 5、可验证性 5）、增益 25、创新 15、可靠性 10、生态 10，GitHub 加 5。
- 提交物要求为纯文本 Skill 包，大小不超过 1 MB，使用 3 个固定案例评测。
- 固定案例的 MathML 适配已完成；`examples/` 中的三个案例是自造同类案例，不是官方固定案例。
- 本目录保持纯文本，脚本仅用 Python 标准库，不依赖网络或第三方包；GitHub 地址记录在 `GITHUB_URL.txt`。

Skill 保持小而专，确定性计算交给脚本，LLM 只负责解读，量纲和数值禁止心算。输出支持 Markdown 与 JSON，附带单元测试和黄金数值用例，边界如实说明，出处、作者和年份不凭空生成，文件使用开放格式。

## 评分对齐

| 评分项 | 本包对应内容 |
| --- | --- |
| 实际效果 40 | `scripts/formula_check.py` 覆盖符号提取、括号、量纲、AST 安全求值、报告值对账、中心差分敏感度和 CLI，`SKILL.md` 规定完整解读流程 |
| 输出质量 25 | 固定八段输出结构，符号含单位，报告量纲两侧，解释极限、误读和相关公式，Markdown/JSON 同源 |
| 技术实现 15 | Python 标准库零第三方依赖，拒绝 `eval`/`exec`，类型标注、docstring、明确错误和退出码 |
| 文档 10 | 中文入口、参考表、模式识别、误读清单、三个可复跑案例、真实测试记录 |
| 创新 10 | 把公式教学中的语义追问与可审计的量纲、算例证据绑定，并保留机器可读结果 |
| GitHub +5 | 交付物保持 Git 可追踪的开放文本文件，实际加分规则仍以挑战方核实结果为准 |

## 文件清单

- `SKILL.md`：触发条件、输入契约、八段输出和五步工作流。
- `scripts/formula_check.py`：可导入的检查模块与命令行工具，含报告值对账和数值敏感度，纯 Python 标准库。
- `scripts/mathml_extract.py`：提取 MathML 结构、LaTeX 映射、来源 ID、符号、警告和跨文件重复摘要。
- `references/dimension-table.md`：常见物理量、SI 单位和五基量纲。
- `references/formula-patterns.md`：指数、幂律、守恒、贝叶斯、PDE 和本征方程模式。
- `references/misreadings.md`：高频符号误读与纠正方式。
- `examples/01-schrodinger-equation.md`：定态薛定谔方程的无限深势阱案例。
- `examples/02-bayes-theorem.md`：医学检测的贝叶斯后验案例。
- `examples/03-arrhenius-equation.md`：阿伦尼乌斯温度倍率案例。
- `tests/test_formula_check.py`：44 项 `unittest` 测试、黄金数值和 CLI 回归，覆盖对账与敏感度边界。
- `tests/test_mathml_extract.py`：MathML 映射、结构提取、来源追溯和去重回归。
- `test-records.md`：真实运行命令、摘录、测试数量和包体统计。

## 快速开始

在当前目录运行以下命令。展示公式用于提取符号和括号，显式 Python 风格表达式用于确定性计算。

```bash
python3 scripts/formula_check.py \
  --formula 'E=m c^2' \
  --lhs-dim 'M L^2 T^-2' \
  --rhs-expr 'm*c**2' \
  --symbol-dims '{"m":"M","c":"L T^-1"}' \
  --expr 'm*c**2' \
  --values '{"m":2,"c":3}' \
  --format both
```

只要 JSON 机器结果时使用 `--format json`，只看人读报告时使用 `--format markdown`。默认值为 `both`，先输出 Markdown，再输出同一份报告的 JSON。

用 `--reported 9 --tolerance 0.01` 对账论文报告值；用 `--sensitivity v` 输出中心差分偏导和弹性，结果同时进入 JSON 与 Markdown。

运行全部测试：

```bash
python3 -m unittest discover -s tests -v
```

脚本模块可直接导入：

```python
from scripts.formula_check import (
    extract_symbols, check_brackets, parse_dimension,
    dimension_of_expression, check_dimensions, safe_eval,
)
```

## 纯文本与包体

包内只使用 `.md`、`.py` 和本 README 所需的文本内容，没有图片、二进制或压缩包，也不需要网络和第三方包。最终包体统计排除 `.git`，以 `du` 或 `find` 实际记录在 `test-records.md`，目标为不超过 1 MB。

## 边界与局限

- 量纲基底固定为 `M/L/T/I/Theta`。摩尔、信息量等额外基底没有进入代数，`R` 等每摩尔量在参考表中保留 `mol^-1` 的单位说明，并按五基底的能量/温度部分检查。
- 公式展示文本和计算表达式分开。脚本要求计算表达式显式使用 `*` 和 `**`，不会猜测隐式乘法、微分算子或边界条件。
- 简单下标会并入变量名，例如 `\psi_0` 归一为 `psi_0`、`x_{max}` 归一为 `x_max`。复杂下标会保留其文本，需在上下文中确认变量含义。
- 未知符号量纲会列出 `unknown` 并要求补充信息。量纲不一致、括号错误、除零、非法语法和安全白名单之外的 AST 节点都会报告错误并返回非零退出码。
- 纯数学和统计公式按 `dimensionless` 处理，同时检查概率范围、归一化、对数输入等一致性。脚本不替代定理证明、符号积分、单位换算器或实验测量。
- 数值算例支持报告值对账（`--reported`，默认相对容差 `0.01`）和中心差分敏感度（`--sensitivity`）；语言模型必须原样引用 `verdict`、误差、偏导和弹性，不得凭心算改写数值，也不得编造出处、作者、年份或固定案例来源。
- 示例数据和数字仅服务于可复跑演示；固定案例适配不把演示结果冒充官方结果。

