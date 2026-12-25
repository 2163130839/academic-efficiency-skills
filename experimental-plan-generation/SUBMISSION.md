# challenge-cf1995b5：实验方案生成与完善

## 好任务

本包把“生成并完善实验方案”拆成可判定的任务：从目标和可检验假设出发，落到变量操作定义、对照排除的混杂、步骤绑定的设备/材料/参数、参数来源与量程、依赖排期、材料预算、风险止损和人工确认。输入契约与输出契约都写进 `SKILL.md`，而不是依赖隐含常识。

校验器的职责边界清晰：它检查可追溯证据和算术结构，不冒充领域专家、安全负责人、伦理委员会、设备管理员或统计分析。未知值保留为 `unknown`，缺失项、越界项、未知费用、依赖环和设计表截断都会进入报告的相应位置。

## 好作品

- `scripts/plan_check.py` 是零依赖纯标准库 CLI，支持 stdout/文件输出、严格 JSON/结构校验、六要素等权 completeness、参数/设备量程交叉检查、拓扑排序/环检测、关键路径与串行时长、预算下限、币种警示和最多 512 行全因子表。
- `examples/example-plan.json` 是明确标注 `synthetic` 的虚拟光学台架方案，有 2 个 factors、4 个有依赖步骤，以及 blank、positive、negative、dose_gradient 四类对照；通过态关键结果写在 `examples/README.md`，另有不修改原例的越界演示。
- `references/control-checklist.md` 强制逐对照说明排除的混杂；`references/risk-register-template.md` 强制登记检测判据、止损点、替代路径、授权和版本影响。
- 测试覆盖完整与缺失评分、参数/设备量程、排期/环/关键路径、预算超支/未知单价/币种、因子上限、对照 warning、坏输入及 CLI 输出一致性；总文件为用户要求的 10 个 UTF-8 文本文件。

## 好效果

以下是本地实际执行结果（不是编造的对比数据）：

```text
命令：python3 -m unittest discover -s tests -v
结果：Ran 32 tests in 0.833s；OK

命令：python3 scripts/plan_check.py --input examples/example-plan.json --output /tmp/experimental-plan-report.json
示例 completeness.score：1.0
示例 violations：[]；warnings：[]
示例 critical_path_min：110
示例 serial_total_min：140
示例 budget_check.total_known_cost：320 CNY
示例 budget_check.is_lower_bound：false
示例 budget_check.within_budget：true
示例 design_table 行数：6
```

限制如实声明：测试是标准库离线单元测试，不代表真实实验、统计功效、安全批准或伦理批准；示例的设备、价格、参数与来源均为 synthetic。关键路径只按声明依赖允许并行，未解决真实共享设备/人员资源冲突；预算只汇总声明的材料；同单位字符串不一致时不换算；超过 512 个全因子组合会截断并标注不确定性。官方 Harbor/DeepSeek Harness（`/skills/weekly-skill` 下的 3 个固定案例、每案 3 次）未在本离线环境运行，因此不声称有官方评测分数。
