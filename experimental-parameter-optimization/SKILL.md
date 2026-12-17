---
name: experimental-parameter-optimization
description: 实验参数优化与实验设计（DOE）。当用户要优化实验条件（温度、时间、浓度、pH、配比等连续参数）、设计实验方案（全因子/部分因子/拉丁超立方 LHS/中心复合 CCD/Box-Behnken）、分析已有实验数据找最优点（响应面 RSM），或根据已有结果用贝叶斯优化（高斯过程 GP + 期望改进 EI）推荐下一轮实验时使用。触发词：实验设计、DOE、参数优化、响应面、贝叶斯优化、下一轮实验、配方优化、工艺优化。适用于材料合成、电池电解液、酶反应、化学合成、发酵、器件工艺等带约束的连续参数优化。
---

# Experimental Parameter Optimization（实验参数优化）

小而专的领域 Skill：**数值一律由确定性脚本 `scripts/optimize.py` 计算（纯 Python 标准库，零依赖），你只负责澄清问题、选方法和解读结果，禁止心算设计点、最优点或 EI。**

## 触发 / 不触发

触发：

- 「帮我设计一组实验，变量有温度、时间、浓度，想看产率」→ design
- 「这是我做过的 15 组数据，帮我找最优条件」→ analyze（响应面）或 recommend（GP/EI）
- 「下一轮该做哪几个点」→ recommend
- 配比/配方优化（组分和为 1）、带安全上限的工艺优化

不触发：

- 纯理论推导、文献综述、数据绘图美化（不涉及参数选择）
- 离散组合优化（选哪种催化剂、排课、路径规划）——本 Skill 只处理连续参数
- 需要真实设备控制/自动实验平台对接——本 Skill 只给方案，不执行实验
- 统计推断报告（显著性检验、置信区间全套）——可给 R²/RMSE，但不替代专业统计分析

## 工作流（五步）

### 1. 澄清目标与约束（先问清，再算）

必须确认，缺失时向用户追问，不要臆造：

- 目标量是什么、最大化还是最小化、单位与测量方法
- 每个因子：名称、上下限、单位；上下限是「探索范围」还是「硬安全限」
- 约束：安全上限（温度/压力/pH）、成本上限、配比和为 1、线性组合限制
- 实验预算：本轮能做多少个点、单点成本、能否重复
- 已有数据：做过哪些点、结果多少（有则走 analyze/recommend，不要从零设计）
- 噪声水平：同一条件重复测量的波动大概多大

### 2. 选 DOE 方法

按 `references/method-selection.md` 的选择表选，并向用户说明理由：

- 筛选阶段、因子多（≥5）、预算紧 → 部分因子（注意分辨率与混杂）或 LHS
- 因子少（2–4）、想估交互作用 → 全因子 + 中心点
- 已接近最优区、要拟合曲面找峰值 → CCD（可旋转/面心）或 Box-Behnken（3 因子起、无极端角点）
- 连续空间均匀探索、后续接 GP → LHS
- 已有 ≥3 个数据点且每轮只能加少数点 → 直接 recommend（GP + EI）

### 3. 生成实验设计

把澄清结果写成输入 JSON，运行：

```bash
python3 scripts/optimize.py --input in.json --format both
```

输出 Markdown 报告 + JSON。检查 `n_filtered`：被约束过滤的点过多时，优先建议用户收紧/移动因子范围重做设计，而不是接受残缺设计（正交性/分层会被破坏，脚本会给出 warning）。提醒用户按 `run_order`（已随机化）执行，并保留中心点重复以估计纯误差。

### 4. 分析结果

数据回来后用 analyze 模式拟合二次响应面：看 R²（<0.7 时脚本会警告）、系数符号与量级（编码单位，low=-1、high=+1）、预测最优点是否在边界上。在边界上说明真最优可能在范围外，建议平移范围做下一轮，而不是外推。预测值不是实测值，必须安排验证实验（最优点 + 邻近点重复）。

### 5. 贝叶斯优化建议下一轮

用 recommend 模式：GP（RBF 核）+ Expected Improvement 在约束内候选池中选 top-N，并给出每个点的预测均值/标准差/EI 与探索-利用属性。把推荐点交给用户执行，结果追加进 `data` 后重复本步，直到 EI 普遍很小或预算耗尽（停止准则见 `references/constraints-and-safety.md`）。

## 输入 / 输出规格

输入 JSON（三种 mode 共用 factors/objective/constraints）：

```json
{
  "mode": "design | analyze | recommend",
  "objective": {"name": "yield_pct", "direction": "maximize"},
  "factors": [
    {"name": "temperature_C", "low": 120, "high": 220, "unit": "degC"},
    {"name": "time_h", "low": 2, "high": 12, "unit": "h"}
  ],
  "method": "lhs | full_factorial | fractional_factorial | ccd | box_behnken",
  "n": 16, "seed": 42, "center_points": 3, "fraction_p": 1, "alpha": "face",
  "constraints": [
    {"name": "equipment_limit", "coefficients": {"temperature_C": 1.0},
     "rhs": 200, "sense": "<="},
    {"name": "fractions_sum", "type": "sum",
     "factors": ["a_frac", "b_frac"], "rhs": 1.0, "sense": "==",
     "tolerance": 0.001}
  ],
  "normalize_sum": {"factors": ["a_frac", "b_frac"], "target": 1.0},
  "data": [{"x": {"temperature_C": 150, "time_h": 4}, "y": 62.5}],
  "recommend_n": 3, "candidate_pool": 4000, "xi": 0.01
}
```

字段说明：

- design 模式用 method/n/seed/center_points/fraction_p/alpha；analyze 与 recommend 用 data
- constraints 在真实单位下求值；sense 支持 `<=`、`>=`、`==`（== 需给 tolerance）
- normalize_sum 用于配比问题：把所列因子缩放至和为 target（会破坏 LHS 分层/正交性，脚本会警告；教科书做法是单纯形格子/重心设计）
- 错误输入返回清晰报错与非零退出码，不要绕过报错编造结果

输出：Markdown 报告（人读）+ JSON（机读）。design 给 points（含 run_order）与 filtered_points（含过滤原因）；analyze 给模型系数/R²/RMSE/最佳观测点/预测最优点；recommend 给 top-N 推荐点及预测均值/标准差/EI。`--out-md/--out-json` 可写文件。

## 边界与安全提醒

- **实验安全优先于优化**：涉及危险化学品、高温高压、强酸强碱、易燃易爆、生物危害时，先确认实验室安全规程与设备上限，把硬安全限写成 constraints；脚本过滤不替代安全审查，推荐点执行前须经实验人员确认。
- **约束不可违反**：不要为了「更优」建议用户突破已声明的安全/设备/法规约束；约束冲突导致无可行点时，如实报告并请用户放宽非安全类约束。
- **预测 ≠ 实测**：响应面/GP 给出的是模型估计。最优点必须做验证实验；报告时区分「最佳观测值」与「预测最优值」。
- **外推风险**：模型只在已探索范围内可信。CCD 轴点超出因子范围是设计本身的要求（脚本会警告），执行前确认设备与安全允许，否则用面心设计（alpha="face"）。
- **重复与随机化**：保留中心点重复估计噪声；按随机化顺序执行，避免时间趋势与因子效应混杂。
- **数据质量**：异常点先核查记录再决定去留，不要悄悄删点；噪声大时增加重复而不是加密设计点。
- 本 Skill 不保证全局最优：响应面假设二次曲面、GP 假设平稳 RBF 核，多峰/突变型响应需要更多探索点。

## 参考资料

- `references/method-selection.md`：方法选择表、点数公式、优缺点（选方法时读）
- `references/constraints-and-safety.md`：约束类型、安全清单、停止准则（澄清约束与收尾时读）
- `examples/`：三个自造同类案例（材料合成/电解液配比/酶反应），含可直接运行的输入 JSON
- `tests/` 与 `test-records.md`：数值正确性验证（LHS 分层、点数公式、约束过滤、已知二次函数最优找回、EI 非负）

## 固定案例专属要求（bounded_parameter_optimization）

组织方修订说明：案例来自真实科学来源，含明确的资源/价格/预订合同（prospective resource/price/booking contracts）、有限参数域（finite parameter domains），每案例要给出 **3 个带版本号的候选方案**（3 versioned candidate plans），做真实算术并通过校验。规划场景不是真实实验室、供应商报价、安全审批或已测响应，不得如此宣称。

执行要点：

1. 从真实 `case.json`、`task.md` 和 artifacts 抽取参数域（上下限、步进、有限取值集）、约束、资源/价格/预订合同。保留合同原文与来源定位；缺失、冲突、无法解析项逐条放入 `uncertainty`，不臆造参数范围、单价、库存、设备能力或响应值。
2. 仅在存在可用数据时用 `scripts/optimize.py` 做 DOE、响应面或 GP+EI 分析；其连续建议点还须由 `scripts/plan_check.py` 验证有限域和步进。形成恰好 3 个候选方案，分别给唯一版本号和策略轴，例如保守、均衡、前沿探索。三者须在参数组合、资源分配或目标权衡上有实质差异，不能只是改一个参数的相邻数值。每个方案写出取舍理由、适用条件和放弃的目标或覆盖范围。
3. **先逐方案运行 `scripts/plan_check.py`，再写入 result.json。**为检查器提供有限域、约束、合同和三个版本化方案，并设置 `required_candidate_count: 3`。检查通过才可标为当前合同下可执行候选。存在违反项的方案必须标 `infeasible`，逐条写违反约束和实际算术，不得标成可执行。存在 `cannot_determine` 的方案不得声称可行，须指出缺失的合同/约束定义。若三者全不可行，依据有限参数域寻找参数/资源改动最少的修正方向，生成新版本并重新运行校验；不得靠修改安全约束造出可行方案。仍无可行方案时，报告最接近的修正路径和阻断项，写 `partial` 或 `insufficient_evidence`，并列出需有权限的人澄清或调整的非安全合同项。
4. 逐项对账每个方案的资源与合同：逐资源列出单价×数量、小计、固定费、阶梯价各档、总价、预算上限与余量；逐项列预订数量/时段与合同容量、资源需求与可用量。任何分项没有合同数值时写明无法核算，不能按 0 计。引用检查器的 `cost_lines`、`checks` 和 `verdict`，不只抄总数。
5. 每个参数的点估计必须在有限域内且符合步进。若输出推荐区间，同时给区间端点、单位和限制端点的具体约束；无法从合同或检查结果确定区间端点时，标明未知，不用连续范围替代离散域。每方案或全局写明停止准则、风险与异常处置、需专家确认项，至少涉及安全/伦理、设备适用性、可用时段和执行前审批。
6. result.json 保留 `output_contract` 每个原始字段名且逐字段赋值，并另外填写顶层 `case_id`、真实 `status`、可定位的 `sources` 和逐条 `uncertainty`。清楚区分“合同原文”“推导结果”“规划假设”。方案字段须覆盖假设、变量、对照、步骤、参数、资源和成本口径、判读标准、搜索策略与停止判据；风险部分含来源、风险及异常处置；确认项列出安全/伦理/设备和专家确认。若字段不能确定，保留其原名和预期类型并明确标注未知。

## Harbor 评测运行契约（玻尔 AI 产品挑战赛，固定案例）

评测时你被安装在 `/skills/weekly-skill`，在官方 DeepSeek Harness 中运行 3 个固定案例（每案例 3 次重复，与基础 Agent 同输入对照）。预算：64 次模型请求、900 秒、单次回复 16384 tokens。按下面顺序执行，先存部分结果再完善：

1. **先读真实输入**：`/input/case.json` 与 `task.md`，以及案例附带的 artifacts/材料文件。不要凭标签猜内容；案例的 `output_contract` 字段名以 case.json 原文为准，逐字段原样保留到输出，不得改名、合并或省略。
2. **尽早落盘**：先在 `/app/output/result.json` 写一份结构完整、诚实标注 `status: "partial"` 的初版，再逐步补全主结果；工作文件放 `/app/work`。
3. **result.json 结构**：顶层必须含 `case_id`（取自 case.json）、`status`（`complete` / `partial` / `insufficient_evidence` / `failed`）、`sources`（每条关键结论的来源定位：文件、字段、页码/段落/公式 ID）、`uncertainty`（缺失、冲突、无法判断项逐条列明），以及 output_contract 的全部字段。材料缺失、无法判断、运行失败要分别说明，不得把未知填 0、不得反推编造。
4. **数值只来自脚本**：包内脚本真实运行的输出才可写进结果；脚本报错就记录错误与不确定性，不心算补数。脚本路径以 Skill 安装目录为准（`scripts/` 相对路径），纯 Python 标准库、零依赖。
5. **自查后定稿**：提交前核对 result.json 是合法 JSON，逐字段比对 case.json 的 `output_contract`，确认原字段没有改名、合并或省略；逐个候选方案确认检查结果和算术对账完整。每个数字须回溯到脚本输出或合同原文定位，假设须与原文事实分开。最后按真实证据把 `status` 更新为 `complete`、`partial`、`insufficient_evidence` 或 `failed`，不得因已生成三方案就自动写 `complete`。
