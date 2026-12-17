# 测试记录（真实运行）

最近验证日期：2026-12-17；环境：Python 3 标准库，无第三方依赖。优化示例输出保留 2026-12-15 的真实运行记录，本轮新增校验器结果。

## 1. 单元测试

命令：`python3 -m unittest discover -s tests -v`

本轮真实输出，退出码 0：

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
test_all_units_tier_mode_and_ambiguous_schedule (test_plan_check.TestAdditionalConstraints.test_all_units_tier_mode_and_ambiguous_schedule) ... ok
test_composition_ratio_and_mutual_exclusion (test_plan_check.TestAdditionalConstraints.test_composition_ratio_and_mutual_exclusion) ... ok
test_fixed_fee_and_tiered_variable_cost (test_plan_check.TestAdditionalConstraints.test_fixed_fee_and_tiered_variable_cost) ... ok
test_minimum_batch_and_window_capacity (test_plan_check.TestAdditionalConstraints.test_minimum_batch_and_window_capacity) ... ok
test_missing_resource_price_is_not_assumed_free (test_plan_check.TestAdditionalConstraints.test_missing_resource_price_is_not_assumed_free) ... ok
test_unparseable_constraint_is_indeterminate (test_plan_check.TestAdditionalConstraints.test_unparseable_constraint_is_indeterminate) ... ok
test_bounds_finite_domain_step_cost_budget_and_booking (test_plan_check.TestPlanCheckCompatibility.test_bounds_finite_domain_step_cost_budget_and_booking) ... ok
test_feasible_plan_and_legacy_fields (test_plan_check.TestPlanCheckCompatibility.test_feasible_plan_and_legacy_fields) ... ok
test_step_off_grid_is_a_violation (test_plan_check.TestPlanCheckCompatibility.test_step_off_grid_is_a_violation) ... ok
test_all_three_infeasible_are_reported_without_executable_ids (test_plan_check.TestThreePlanExample.test_all_three_infeasible_are_reported_without_executable_ids) ... ok
test_three_versioned_differentiated_plans_and_infeasibility (test_plan_check.TestThreePlanExample.test_three_versioned_differentiated_plans_and_infeasibility) ... ok

----------------------------------------------------------------------
Ran 27 tests in 1.680s

OK
```

覆盖 LHS 分层与种子可复现、DOE 点数、约束过滤和优化模式、CLI 主入口、有限域与步进、配比/比例/互斥约束、最小批量、预订时段容量、固定费与阶梯价、预算对账、未知约束或缺价判定，以及三方案差异与不可行判定。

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

## 6. 包体大小与纯文本检查

本 Skill 的 18 个源码、示例、参考、测试与记录文件均为 Markdown、JSON、Python 纯文本，合计约 156 KiB，远低于 1 MiB。脚本和测试使用 Python 标准库，未发现网络请求、动态表达式执行或子进程调用。统计不含 `.git`、运行缓存和保持未修改的 `GITHUB_URL.txt`。

## 7. 有限域合同示例（2026-12-17）

命令：`python3 scripts/plan_check.py examples/bounded-contracts.json`

退出码：0。真实 JSON 输出摘要：

- A-conservative v1.0.0：`feasible`；重算 `6×120+50 + 8×35 = 1050 CNY`；预算余量 750 CNY；预订 `6≤10` 小时。
- B-balanced v1.0.0：`feasible`；重算 `8×120+50 + 10×35 + 2×25 = 1410 CNY`；预算余量 390 CNY；预订 `8≤10` 小时。
- C-frontier v1.0.0：`infeasible`；`120+10×4=160>150` 违反 `planning_safety_envelope`；重算 `10×120+50 + 10×35 + 6×25 = 1750 CNY`；预算余量 50 CNY，预订 `10≤10` 小时均通过。
- 三个方案的 `candidate_set.status` 为 `pass`，包含 3 个不同策略和参数/资源配置。整组 `all_feasible` 为 false，因为 C 明确不可行。

另运行 `python3 -m py_compile scripts/optimize.py scripts/plan_check.py tests/test_optimize.py tests/test_plan_check.py`，退出码 0。
