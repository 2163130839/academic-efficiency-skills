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

## Harbor 评测契约（玻尔 AI 产品挑战赛）

- 挑战完整 ID：`challenge-ec02b694`（2026-12-15 登录态核实）。评分：实际效果 40（完成度 15、正确性 15、完整性 5、可验证性 5）、增益 25、创新 15、可靠性 10、生态 10，公开 GitHub 链接 +5（GITHUB_URL.txt 暂未放入，是否建仓待决定）。
- 评测方式：Skill 安装于 `/skills/weekly-skill`，对 3 个固定案例各跑 3 次重复，与无 Skill 基线同输入对照。输入为 `/input/case.json` 与 `task.md`，工作目录 `/app/work`。
- 输出必须写入 `/app/output/result.json`，包含该案例 `output_contract` 的全部字段与 `case_id`；同时诚实标注 `status`、`sources`、`uncertainty`：做不到或信息缺失时如实写明，不得编造数值、来源或结论。
- **待适配**：固定案例原文尚未下载（须 CLI 登录后 `playground task download --challenge-id challenge-ec02b694` 拉取），`output_contract` 的确切字段名以案例下载后为准；拿到后先逐字段对照本 Skill 输出再提交。本地示例为自造同类案例，不冒充固定案例。
- 数值结论一律来自包内确定性脚本的真实运行输出；脚本报错时在 result.json 中记录错误与不确定性，不心算补数。
