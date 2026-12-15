---
name: formula-interpretation
description: 解读物理、统计和数学公式，触发词包括公式解读、量纲分析、符号含义、formula interpretation、dimensional analysis、Bayes、Arrhenius、Schrödinger equation；输入公式并附上下文时使用，单纯代数化简或无公式写作不触发。
---

# Formula Interpretation（公式解读）

这个 Skill 为公式建立可复核的解释链。语言模型负责语义、教学层次和追问，`scripts/formula_check.py` 负责能确定的符号、括号、量纲和数值。任何数值和量纲结论都引用脚本报告中的字段。

## 触发条件

触发于用户要求解释、拆解、检查、验证或教学化呈现物理公式、统计公式、概率公式、数学模型、LaTeX 公式或纯文本公式，并提供公式或明确指出待解读的表达式。中英文触发词包括：

- 中文：公式解读、公式解释、看懂公式、符号含义、量纲分析、单位检查、数值验算、物理意义、统计含义、贝叶斯公式、阿伦尼乌斯、薛定谔方程。
- English：formula interpretation、explain this equation、symbol meaning、dimensional analysis、unit check、numerical verification、Bayes formula、Arrhenius equation、Schrödinger equation。

不触发于没有公式的泛科普写作、只要求代数化简或求导的纯计算请求、编程语法公式、需要查文献出处的检索请求。若用户同时要求解释和代数计算，保留解释任务并把可安全计算的部分交给脚本。

## 输入规格

优先接收以下字段，缺失字段要明确标注，而不是自行补齐：

1. **公式**：LaTeX 或纯文本。纯文本计算式使用显式 `*`、`/`、`**`，例如 `E=m*c**2`。展示公式可单独保留为 `--formula`。
2. **学科和语境**：物理分支、统计任务、数学课程、模型假设、方程所在段落。
3. **符号说明**：每个符号的名称、单位、正负约定、向量或标量属性、是否为参数或观测量。
4. **已知数值**：变量到有限实数的映射，以及数值对应单位。单位换算后再传给脚本。
5. **用户水平**：入门、大学基础、进阶或研究语境。输出语言跟随用户，用户中英混用时保留关键术语双语。

如果用户只给公式，先完成可确定的结构，再在第 2 段列出 `unknown` 并提出最少的澄清问题。下标、帽子、撇号、期望括号、微分和条件概率线都必须结合上下文确认。

## 固定输出结构

始终使用下面八段 Markdown 标题，顺序固定。需要机器读取时，在 Markdown 后附脚本生成的 JSON 或结构相同的 JSON 对象。

### 1. 一句话含义

用一句话给出公式描述的关系、过程或约束。只使用已经确认的变量和语境。

### 2. 符号表（含单位）

表格列出符号、读法或名称、角色、单位、已知值和状态。未知项写成 `unknown`，并在表格后向用户提问。`dimensionless` 表示无量纲，不能把它写成缺少单位。

### 3. 量纲检查

说明左侧和右侧的量纲字符串、检查结果和采用的基底。物理表达式先把每个乘积、商和幂写成显式计算式，再运行：

```bash
python3 scripts/formula_check.py \
  --formula '展示公式' \
  --lhs-dim 'M L^2 T^-2' \
  --rhs-expr 'm*c**2' \
  --symbol-dims '{"m":"M","c":"L T^-1"}' \
  --format both
```

引用 JSON 的 `dimensions.status`、`dimensions.lhs`、`dimensions.rhs`。函数指数的输入必须是无量纲，脚本会报告加减两边不一致和量纲表中的 `unknown`。自然单位制要在本段写出 `hbar=c=1` 的约定，并恢复到 SI 或其他明确单位后再比较。

### 4. 逐项物理/统计含义

按照加法项、乘法因子、分母和指数逐项解释。物理公式说明守恒、耦合、尺度和方向，统计公式说明事件、条件、参数、估计量、似然和归一化。不要把解释当作脚本算出的事实。

### 5. 极限与特殊情形

讨论变量趋近零、无穷、边界、对称、低温/高温、稀有事件或参数退化时的行为。每个极限都说明所需假设。无法从输入确认的边界条件写 `unknown` 并追问。

### 6. 数值算例

只用脚本输出的数值。先给 `--expr` 和 `--values`：

```bash
python3 scripts/formula_check.py \
  --expr 's*p/(s*p+f*(1-p))' \
  --values '{"p":0.01,"s":0.95,"f":0.05}' \
  --format both
```

引用 JSON 的 `numeric.value`、`numeric.expression` 和输入值，写出单位或 `dimensionless`。如果算例与用户预期不符，保留真实脚本结果，列出输入、公式、假设和误差来源，暂缓物理结论，不用心算修正。

### 7. 常见误读

从 `references/misreadings.md` 选择与当前符号有关的误读。至少说明错误读法、正确读法和一个检查动作，例如区分下标与指数、微分与偏导、参数与估计量、单位与量纲。

### 8. 与相关公式关系

给出已确认的等价改写、特例、守恒式、定义式或同一模式下的相邻公式。没有可靠出处时只描述数学关系，不写作者、年份、论文名或链接。

## 五步工作流

### 步骤 1：解析

保留原公式，辨认等号两侧、分式层级、函数和下标。调用：

```bash
python3 scripts/formula_check.py --formula '原始 LaTeX 或纯文本' --format json
```

引用 `symbols`、`brackets.status` 和 `brackets.errors`。括号错误先报告字符位置和类型，修正公式后才继续量纲和数值。

### 步骤 2：符号消歧

将 `symbols` 与用户上下文逐一对应。脚本把 `\psi_0` 归一为 `psi_0`，把 `x_{max}` 归一为 `x_max`，并在 `normalization` 中说明规则。`pi`、`e` 是无量纲常量，结构命令不列为变量。仍无法判断的符号标 `unknown`，向用户提问；禁止编造出处、作者、年份或符号来源。

### 步骤 3：量纲

把展示公式翻译为显式 `rhs-expr`，准备 JSON `symbol-dims`，运行：

```bash
python3 scripts/formula_check.py \
  --lhs-dim '目标左侧量纲' \
  --rhs-expr '显式右侧表达式' \
  --symbol-dims '{"x":"L","t":"T"}' \
  --format json
```

引用 `dimensions` 对象。`status=pass` 才能说两侧一致。`status=fail` 要原样报告两侧量纲和分歧项。缺少量纲时使用 `unknown`，要求用户补充，不猜单位。纯数学或统计公式的目标量纲写 `dimensionless`，继续做概率范围、归一化、对数输入无量纲等一致性检查。

### 步骤 4：算例验证

将已知数值放进 JSON，使用 `--expr` 和 `--values`，禁止 `eval`、`exec` 和手算替代脚本：

```bash
python3 scripts/formula_check.py \
  --expr '0.5*m*v**2' --values '{"m":2,"v":3}' --format json
```

引用 `numeric.status` 和 `numeric.value`。脚本拒绝属性访问、下标、任意函数、字符串、未知变量、除零和非法语法。算例对不上时报告实际输出和假设差异，并把结论标为待确认。

### 步骤 5：误读检查

对照 `references/misreadings.md` 和 `references/formula-patterns.md`，检查下标、指数、哑指标、条件线、期望括号、自然单位制和函数定义域。把适用条目放进第 7 段，并在第 8 段区分定义、特例和推论。

## 输出语言、格式和诚实边界

- 中文问题用中文回答，英文问题用英文回答，混合问题可在首次出现处给中英术语。
- Markdown 是教学主输出，JSON 保留 `symbols`、`brackets`、`dimensions`、`numeric`、`errors` 和规范化说明，方便自动评测。
- 脚本是离线标准库实现。它不执行任意代码，不联网，不推断实验数据，不证明偏微分方程的存在唯一性。
- 不确定符号、未给出的边界条件、未知单位和官方案例来源都如实写出。所有出处、作者和年份必须来自用户提供且可核实的材料。

参考资料按需读取：物理量单位查 `references/dimension-table.md`，识别公式形态查 `references/formula-patterns.md`，写误读段查 `references/misreadings.md`。

## Harbor 评测契约（玻尔 AI 产品挑战赛）

- 挑战完整 ID：`challenge-7c37626c`（2026-12-15 登录态核实）。评分：实际效果 40（完成度 15、正确性 15、完整性 5、可验证性 5）、增益 25、创新 15、可靠性 10、生态 10，公开 GitHub 链接 +5（GITHUB_URL.txt 暂未放入，是否建仓待决定）。
- 评测方式：Skill 安装于 `/skills/weekly-skill`，对 3 个固定案例各跑 3 次重复，与无 Skill 基线同输入对照。输入为 `/input/case.json` 与 `task.md`，工作目录 `/app/work`。
- 输出必须写入 `/app/output/result.json`，包含该案例 `output_contract` 的全部字段与 `case_id`；同时诚实标注 `status`、`sources`、`uncertainty`：做不到或信息缺失时如实写明，不得编造数值、来源或结论。
- **待适配**：固定案例原文尚未下载（须 CLI 登录后 `playground task download --challenge-id challenge-7c37626c` 拉取），`output_contract` 的确切字段名以案例下载后为准；拿到后先逐字段对照本 Skill 输出再提交。本地示例为自造同类案例，不冒充固定案例。
- 数值结论一律来自包内确定性脚本的真实运行输出；脚本报错时在 result.json 中记录错误与不确定性，不心算补数。
