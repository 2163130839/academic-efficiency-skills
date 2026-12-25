---
name: experimental-result-interpretation
description: >-
  对实验读数、轨迹、曲线或工作簿执行实验结果解读、异常分析、趋势判读、异常点定位、复核步骤设计与后续实验建议；适用于 experimental result interpretation 和 outlier analysis。优先在可追溯的 CSV/JSON 导出上运行标准库脚本，保留单位、方法、阈值歧义与来源定位，不把相关性写成因果。
---

# 目标与边界

本 Skill 输出可复跑、能回查的五段结论：**趋势、异常点、可能原因、复核步骤、后续实验**。数值结论给指标、判据、row_id 和来源；原因只作候选，并列支持/排除证据。它不认证实验结论，也不代替专家、统计审查、设备日志或原始记录检查。

边界红线：不补造测量、样本、对照、重复、设备状态或文献事实；不把行数当独立重复，不将共现写成因果，不混算异单位，不把缺失填 0，也不把观察最大值直接称设备上限。证据不足写 `unknown`/“待核验”，原样保留来源冲突与阈值歧义。相关不等于因果。

适用于读数、轨迹或工作簿数据的趋势、异常与复核。不从汇总图反推原值，不重建缺失过程、不作临床/安全判定、不替用户设科学阈值。论文+工作簿时，论文只登记原文方法/假设/参数/定义，不能当成本批实测结果。

## 输入规格

### 读数表

脚本接受 UTF-8 CSV（含 BOM）或 JSON 数组/`{"records": [...]}`。每条记录为对象；列名不区分大小写，空格、下划线和连字符忽略：

| 规范字段 | 可接受同义名 | 用途 |
|---|---|---|
| `value` | `y`、`reading` | 必须有可解析数值；空、非数值、NaN/Infinity 记为缺失/无效，不插补 |
| `x` | `time`、`index` | 数值自变量；缺失/非数值时逐行回退到 1-based row_id，并在不确定性中说明 |
| `metric` | `measure`、`measurement` | 按指标分别计算；无列或空值记为 `value` |
| `unit` | `units` | 原样保留；不自动换算 |
| `group`、`batch`、`channel`、`sample`、`condition` | 各自同名 | 分组定位与富集比较；缺少时记 `unknown` |
| `is_control` | `control` | `true/false`、`1/0`、yes/no、control/treated 等常见值；未能识别时不推断 |
| `replicate` | `replicate_id`、`repeat`、`repeat_id` | 可选的显式重复标识；不据此假定独立性 |

可选来源列 `source_file`、`sheet`、`cell`、`source_locator`、`page`、`paragraph` 原样登记。输出使用 1-based 数据行 row_id；CSV 同时记录物理行号，JSON 原始字段（含输入 row_id）留在 `sources.rows[].field_values`，可回查原行和列映射。

### 案例材料与配置

先读任务、论文/工作簿和设备/材料等实际来源，不按标签猜测。将原文中的假设、变量、对照、步骤、参数范围、资源、时间/成本、风险和判读标准登记到可选 `--config`：`hypothesis`、`variables`、`controls`、`steps`、`parameters`、`resources`、`interpretation_criteria`（允许 `control`、`procedure`、`criteria` 等别名）。配置值原样写入 `scheme`，缺项为 `unknown`；保留 `case_id`、`output_contract` 和其他键。

阈值可在 config 顶层或 `thresholds` 设置：`outlier_z_threshold`、`iqr_multiplier`、`trend_flat_relative_range_threshold`、`trend_active_relative_range_threshold`、`trend_min_r_squared`、`turning_point_range_fraction`、`plateau_window`、`plateau_rate_threshold`、`minimum_replicates`。`measurement_range` 接受 `{min,max}` 或二元素数组。默认值是启发式，不得称为实验预设值。

## 输出规格

脚本生成 JSON 与 Markdown。JSON 顶层含 `case_id`、`status`、五段 `trend`/`anomalies`/`possible_causes`/`review_steps`/`follow_up_experiments`，以及 `scheme`、`risks`、`confirmations`、`uncertainty`、`sources`。status 为 `complete`、`partial` 或 `insufficient_evidence`；运行失败非零退出。配置缺项为 `unknown`，不凭常识补值。

- `trend` 按 metric 给 n、缺失数、均值/中位数/样本标准差/min/max、回归、首尾窗、判据、拐点与最长平台。数字只来自脚本。
- `anomalies` 给 row_id、x/value、中位数偏离、稳健 z、命中阈值、IQR 围栏、分组、单位和有对照时的对照均值偏离；缺失分组为 `unknown`。
- `possible_causes` 按启发式排序；每条必含 candidate、支持/排除证据、strength、confidence。置信描述不是因果置信度。
- `review_steps` 绑定 row_id/字段/批次/通道，给出可执行回查、核日志、核单位或经批准的复测动作；不写空泛“检查数据质量”。
- `follow_up_experiments` 按证据缺口写目的、步骤和判读标准，可建议补对照/重复、加密采样或隔离批次；不编造样本数和参数。
- `scheme` 原样登记假设、变量、对照、步骤、参数、资源、标准和 `source_config`；`risks`/`confirmations`/`uncertainty` 写风险、确认项、缺口；`sources` 定位文件、行、字段、sheet/cell/页码。

## 判定规则

按 metric 分开计算。标准差为样本标准差（n-1），n<2 为空。回归用数值 x；缺失 x 回退行序号，不代表真实等间隔时间。首尾窗按 x 排序，各取 `ceil(20% * n)` 个有效点，报告均值、差和相对变化（头窗为 0 时未知）。

异常并用稳健 z 与 IQR：`z=0.6745*(value-median)/MAD`；默认 `|z|>3.5` 或超出 `Q1/Q3 ± 1.5*IQR` 标记。MAD=0 时用 IQR/1.349 作 z 尺度；MAD、IQR 都为 0 时 z 不可用但仍报围栏。规则可配置，仅用于复核优先级；小样本尤其需审查。单位混杂/部分缺失时不跨单位汇总。

趋势报告 OLS slope/intercept/R² 和首尾窗。默认 n≥3、拟合变化/量程≥0.10、R²≥0.40 才判升/降；比例≤0.05 判平稳，其余不确定。拐点要求 3 点平滑后差分反号且两侧幅度均达量程 10%。平台用 3 点滑窗，`abs(last-first)/max(abs(first),1e-12)≤0.02` 的连续窗口合并。均为默认启发式，不替代方法定义。

原因候选包括批次/通道/条件富集、后段异常或趋势漂移、重复观测最大值、对照同向变化、孤立点；无模式则写证据不足。逐条写支持与排除证据，提示混杂和相关≠因果，不把观察模式改写为根因。

## 工作流

1. 读取任务与真实材料，区分实测、文献陈述、假设和未知。
2. 原样导出每个 sheet/轨迹/表为 CSV/JSON；不删行/空值，保留单位、顺序及 source_file/sheet/cell/locator。清洗另存并记录变化。
3. 从原文填 config；未提供的假设、变量、对照、设备材料、时间/成本、范围和标准写 `unknown`，冲突保留来源。
4. 运行脚本，逐指标核 n、缺失、单位、对照、row_id 与判据；多 sheet/指标分别运行，不混池。
5. 写五段结论：趋势有区间/判据，异常有偏离，原因含排除证据，复核绑定来源，建议对准缺口并有标准。
6. 校验 JSON、来源和数字；留存输入、config、版本与输出供复跑。

## 脚本调用

在 Skill 根目录运行，纯 Python 标准库，无依赖：

```bash
python3 scripts/analyze.py --input examples/example-input.csv --config examples/example-config.json --format both --output-prefix /tmp/eri-demo
```

命令写出 `/tmp/eri-demo.json` 和 `/tmp/eri-demo.md`。仅需 Markdown 时用 `--format md`，只需 JSON 用 `--format json`。CSV 表头必须能识别 `value`/`y`/`reading`。脚本错误会输出 stderr 并以非零码退出；修复输入后重新运行，不从失败运行推测数值。

## 失败与异常处置

- **缺对照**：偏离为 `unknown`，不把任意组当对照；核漏导入，是否补做按原方案定。
- **重复不足**：写 uncertainty；不把时间点/通道当独立样本，按精度/功效/方案决定重复数。
- **单位不一致**：不混算、不猜换算；核原表和方法，确认后新输入重跑。
- **饱和/超量程**：最大值重复只是候选；单列越界行，核量程/信号/日志，不擅自扩范围。
- **缺失/非数值**：保留 row_id，不插补、不删行；按方案判断补测或剔除。
- **小样本、x 无效、映射或文件损坏**：写不确定或非零退出；失败如实标 partial/failed，不手算补数。

## Harbor 评测运行契约

评测时安装于 `/skills/weekly-skill`。先读 `/input/case.json`、`task.md` 和真实 artifacts；工作放 `/app/work`，尽早向 `/app/output/result.json` 写诚实 `partial` 初稿。预算：64 请求、900 秒、单次 16384 tokens。

最终 JSON 顶层含原样 `case_id`、`status`（complete/partial/insufficient_evidence/failed）、`sources`、`uncertainty`，并逐字段保留 `output_contract` 要求，不改名、不合并、不省略；额外契约字段按原名映射五段结果。脚本 config 可携带契约，但仍须逐项核对。分别说明缺失、未知和失败。

数字只来自脚本输出或案例原文，并有定位；报错写明，不手算补数。初稿落盘后再更新真实 status。未提供的测量、机理、重复、对照、参数不补造；单位/方法/阈值歧义留在 `uncertainty`。

## 固定案例专属要求

案例形态包括原始轨迹/工作簿（约 197 条 raw bending traces、原始样本工作簿/MATLAB）、Iris 计算实验（5 splits、2 estimators）和论文+工作簿的 Cefixime 案例（12 sheets 与全文）；标签不代表答案或测量。

工作簿按 sheet 保留行列、单位、空值、公式/值与来源；轨迹/MATLAB 保留点序和样本定位；计算实验区分 split/estimator/指标/配置；论文引用实际段落/表/页及单元格。**先原样导出为脚本输入**，留 row_id/字段定位；多 sheet/指标逐个运行；结论逐条回指数据行、文件、sheet、字段或论文位置，不无说明混池。

单位/方法/阈值歧义逐项进入 uncertainty，保留原文和来源，不擅自统一。不得虚构湿实验测量、原因、重复、日志或对照，也不把计算估计器输出叫实测。交付前核：趋势含区间/拟合、异常含阈值/row_id、原因含支持/排除、复核可执行、建议有依据/标准，缺项为 unknown。
