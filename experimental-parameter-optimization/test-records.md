# 测试记录（真实运行）

运行日期：2026-12-15；环境：Python 3 标准库，无第三方依赖。以下输出均为真实命令的实际输出（长表格有截断标注）。

## 1. 单元测试

命令：`python3 -m unittest discover -s tests -v`

退出码：0

```
test_bad_input_nonzero_exit (test_optimize.TestCLI.test_bad_input_nonzero_exit) ... ok
test_both_format_contains_markdown_and_json (test_optimize.TestCLI.test_both_format_contains_markdown_and_json) ... ok
test_examples_end_to_end (test_optimize.TestCLI.test_examples_end_to_end) ... ok
test_constraint_filtering_actually_filters (test_optimize.TestConstraints.test_constraint_filtering_actually_filters) ... ok
test_sum_constraint_and_normalize (test_optimize.TestConstraints.test_sum_constraint_and_normalize) ... ok
test_box_behnken_count (test_optimize.TestDesigns.test_box_behnken_count) ... ok
test_ccd_count (test_optimize.TestDesigns.test_ccd_count) ... ok
test_fractional_factorial_count_and_resolution (test_optimize.TestDesigns.test_fractional_factorial_count_and_resolution) ... ok
test_full_factorial_count (test_optimize.TestDesigns.test_full_factorial_count) ... ok
test_lhs_reproducible_with_seed (test_optimize.TestDesigns.test_lhs_reproducible_with_seed) ... ok
test_lhs_stratification (test_optimize.TestDesigns.test_lhs_stratification) ... ok
test_ei_nonnegative_and_zero_sigma (test_optimize.TestGaussianProcessEI.test_ei_nonnegative_and_zero_sigma) ... ok
test_gp_interpolates_training_points (test_optimize.TestGaussianProcessEI.test_gp_interpolates_training_points) ... ok
test_recommendations_feasible_and_counted (test_optimize.TestGaussianProcessEI.test_recommendations_feasible_and_counted) ... ok
test_optimum_respects_constraint (test_optimize.TestResponseSurface.test_optimum_respects_constraint) ... ok
test_recovers_known_quadratic_optimum (test_optimize.TestResponseSurface.test_recovers_known_quadratic_optimum) ... ok

----------------------------------------------------------------------
Ran 16 tests in 2.162s

OK
```

覆盖：LHS 分层性质（每维每层恰一）、种子可复现、全/部分因子点数与分辨率、CCD/Box-Behnken 点数公式、约束过滤真实生效（被过滤点与原因）、配比和约束与归一化、已知二次函数 y=10-(x1-0.3)^2-2(x2+0.2)^2 响应面找回最优点 (0.3,-0.2) 附近且 R²>0.9999、约束下最优点贴边、EI 非负、GP 插值训练点、推荐点在约束内且数量正确、CLI 三案例端到端、错误输入非零退出。

## 2. 案例 A 材料合成（design）

命令：`python3 scripts/optimize.py --input examples/material-synthesis-input.json --format markdown`

退出码：0

```
# Experimental Parameter Optimization - design

Objective: maximize **yield_pct**

## Factors
| factor | low | high | unit |
|---|---|---|---|
| temperature_C | 120 | 220 | degC |
| time_h | 2 | 12 | h |
| concentration_mol_L | 0.1 | 1 | mol/L |

## Design: lhs
Generated 16 points, kept 12, filtered 4 (seed=42). Run in the given run_order (randomized) to guard against time trends.

| run_order | temperature_C | time_h | concentration_mol_L |
|---|---|---|---|
| 1 | 124.772 | 3.21041 | 0.574099 |
| 2 | 180.013 | 7.44036 | 0.666223 |
| 3 | 190.096 | 5.29186 | 0.76077 |
| 4 | 161.975 | 3.39244 | 0.188154 |
| 5 | 139.389 | 9.90502 | 0.414074 |
| 6 | 131.683 | 6.54873 | 0.36116 |
| 7 | 146.737 | 10.2559 | 0.299067 |
| 8 | 171.739 | 10.8131 | 0.824763 |
| 9 | 137.243 | 2.3973 | 0.445537 |
| 10 | 154.758 | 5.77864 | 0.938864 |
| 11 | 185.122 | 8.92487 | 0.84321 |
| 12 | 165.204 | 11.7358 | 0.628816 |

### Filtered out by constraints
- temperature_C=211.883, time_h=8.43087, concentration_mol_L=0.140383 - equipment_temperature_limit: 211.883 <= 200 violated
- temperature_C=197.808, time_h=4.02049, concentration_mol_L=0.971832 - thermal_load_proxy: 236.681 <= 235 violated
- temperature_C=202.248, time_h=4.72802, concentration_mol_L=0.501604 - equipment_temperature_limit: 202.248 <= 200 violated
- temperature_C=216.391, time_h=7.85636, concentration_mol_L=0.254406 - equipment_temperature_limit: 216.391 <= 200 violated

## Warnings
- 4 of 16 points were removed by constraints; the remaining design may lose orthogonality/balance - consider re-centering ranges instead of filtering.
```

## 3. 案例 B 电解液配比（recommend）

命令：`python3 scripts/optimize.py --input examples/battery-electrolyte-input.json --format markdown`

退出码：0

```
# Experimental Parameter Optimization - recommend

Objective: maximize **capacity_retention_pct_200cycles**

## Factors
| factor | low | high | unit |
|---|---|---|---|
| ec_frac | 0.15 | 0.55 | mass fraction |
| dmc_frac | 0.15 | 0.55 | mass fraction |
| emc_frac | 0.1 | 0.45 | mass fraction |
| additive_frac | 0.005 | 0.06 | mass fraction |

## Bayesian optimization recommendations (GP + EI)
Observed points: 10; candidate pool 6000 (1038 filtered by constraints).
Best observed: ec_frac=0.33, dmc_frac=0.33, emc_frac=0.31, additive_frac=0.03 -> capacity_retention_pct_200cycles = 87.397

| rank | point | predicted mean | predicted std | EI | character |
|---|---|---|---|---|---|
| 1 | ec_frac=0.361157, dmc_frac=0.280334, emc_frac=0.345527, additive_frac=0.012981 | 88.8506 | 1.06992 | 1.48742 | balanced explore/exploit |
| 2 | ec_frac=0.357895, dmc_frac=0.292182, emc_frac=0.332124, additive_frac=0.017798 | 88.7908 | 0.825294 | 1.39977 | balanced explore/exploit |
| 3 | ec_frac=0.351046, dmc_frac=0.256981, emc_frac=0.379201, additive_frac=0.012772 | 88.5591 | 1.45682 | 1.33009 | balanced explore/exploit |

## Warnings
- GP predictions are model estimates, not measurements; run the recommended points, append results to data, and repeat.
- Expected Improvement balances exploration (high sigma) and exploitation (high predicted mean); xi controls the exploration bonus.
```

## 4. 案例 C 酶反应（analyze）

命令：`python3 scripts/optimize.py --input examples/enzyme-reaction-input.json --format markdown`

退出码：0

```
# Experimental Parameter Optimization - analyze

Objective: maximize **relative_activity_pct**

## Factors
| factor | low | high | unit |
|---|---|---|---|
| ph | 5.5 | 8.5 | pH |
| temperature_C | 27 | 47 | degC |
| substrate_mmol_L | 0.2 | 1.2 | mmol/L |

## Quadratic response surface (coded units)
Data points: 15, R^2 = 0.9998, RMSE = 0.469405

| term | coefficient |
|---|---|
| intercept | 98.94 |
| ph | 8.39563 |
| temperature_C | -2.67537 |
| substrate_mmol_L | 5.65575 |
| ph^2 | -31.4503 |
| temperature_C^2 | -8.93875 |
| substrate_mmol_L^2 | -13.933 |
| ph:temperature_C | 17.7735 |
| ph:substrate_mmol_L | 0.09925 |
| temperature_C:substrate_mmol_L | 0.01825 |

Best observed: ph=7, temperature_C=37, substrate_mmol_L=0.7 -> relative_activity_pct = 99.385
Predicted optimum: ph=7.19101, temperature_C=36.7716, substrate_mmol_L=0.801701 -> predicted relative_activity_pct = 100.08
```

## 5. JSON 输出关键字段（酶案例）

退出码：0

```
r2= 0.999828
predicted_optimum= {'point': {'ph': 7.191011, 'temperature_C': 36.771576, 'substrate_mmol_L': 0.801701}, 'coded': [0.127341, -0.022842, 0.203401], 'predicted_y': 100.080303, 'on_boundary': False}
```

## 6. 包体大小与纯文本检查（不含 .git/__pycache__）

| 文件 | 字节 | UTF-8 纯文本 |
|---|---|---|
| README.md | 4076 | 是 |
| SKILL.md | 7824 | 是 |
| scripts/optimize.py | 37363 | 是 |
| references/constraints-and-safety.md | 3311 | 是 |
| references/method-selection.md | 3524 | 是 |
| examples/battery-electrolyte-input.json | 2805 | 是 |
| examples/battery-electrolyte.md | 1377 | 是 |
| examples/enzyme-reaction-input.json | 2819 | 是 |
| examples/enzyme-reaction.md | 1239 | 是 |
| examples/material-synthesis-input.json | 827 | 是 |
| examples/material-synthesis.md | 1053 | 是 |
| tests/test_optimize.py | 9866 | 是 |

文件数：12（含本文件生成前的统计口径，见下注）；总大小约 76084 字节，远低于 1MB 上限；全部为 UTF-8 纯文本，无二进制。

注：本表在 test-records.md 写入前统计，写入后总大小以汇报中的复测值为准。

## 2026-12-15 固定案例适配试跑（等价输入，非固定案例原文）
固定案例输入在评测时以 /input/case.json 注入，下载包只有题目说明。按组织方修订（有限参数域、资源/价格/预订合同、3 个带版本候选方案、真实算术校验）构造等价输入试跑 `scripts/plan_check.py`：
- A-conservative（70°C, 2 bar）：feasible，重算成本 1070 CNY
- B-balanced（80°C, 3 bar，claimed 1380）：feasible，重算 1380 CNY 一致
- C-aggressive（115°C, 5 bar）：不可行，正确报 safety 约束违反（temperature+10*pressure<=150），成本 1760 CNY
unittest：20/20 全过（新增 test_plan_check.py 4 项）。
