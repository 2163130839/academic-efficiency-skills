---
name: experimental-plan-generation
description: 用于生成与完善实验方案、实验设计和 protocol design，特别适合需要可检验假设、对照组、变量操作定义、参数范围、排期预算、风险预案或 experimental plan 的请求；它把已给证据整理成可审核方案并运行离线校验，但不替代安全/伦理审查，不编造设备型号规格与价格，也不把未确认建议写成可执行事实。
---

# 实验方案生成与完善

## 目标与边界

本技能把案例中的目标、假设、变量、对照、步骤、资源、参数、约束和风险组织成可追溯方案，并用 `scripts/plan_check.py` 做确定性检查：标出证据来源、真实算过的数字、待确认项和止损点。

它不替用户判断科学真伪、功效、样本量、安全、伦理、法规、资源可用性或实测结果。涉及细胞、人体、动物、病原体、化学品、临床或其他现实风险时，输出只能是待审方案，不能包装成许可、SOP、应急指令或安全保证。`unknown` 不等于零或通过；没有价格、规格、量程、单位、来源、时长、阈值或判据就保留 `unknown` 并列确认项。自造数据必须标 `synthetic`，不能当作观测事实。

## 触发与不触发

**触发**：用户说“实验方案”“实验设计”“完善 protocol”“对照组”“变量操作定义”“参数范围”“排期预算”“风险预案/止损点”，或英文说 `experimental plan`、`protocol design`、experimental design、controls、operational definition、schedule/budget、risk fallback；也触发候选版本的查漏、比较与核算。

**不触发**：纯结果统计、文献综述、翻译记录、无方案设计的编程、真实采购、设备维修、安全/伦理审批、临床决策或在线检索厂商资料。混合请求只处理方案与证据缺口，其他部分转交相应流程；输入不足时列待补字段，不凭常识填充。

## 输入规格

将用户材料落成 UTF-8 JSON 后核算；自然语言或表格只作澄清。根对象字段如下：

```json
{
  "objective": "目标",
  "hypothesis": "可检验假设",
  "variables": [{"name": "变量名", "role": "independent|dependent|controlled|confounder", "operational_definition": "如何操作或判定", "measurement": "测量方法", "unit": "单位", "range": [0, 1]}],
  "controls": [{"type": "blank|positive|negative|dose_gradient|vehicle|sham", "description": "该对照做什么", "excludes": "排除哪类混杂"}],
  "steps": [{
    "id": "s1",
    "name": "步骤",
    "duration_min": 30,
    "depends_on": [],
    "equipment": [{"name": "设备", "model": "型号或 unknown", "range": [0, 1], "unit": "单位"}],
    "materials": [{"name": "材料", "spec": "规格", "quantity": 2, "unit_price": 50.0, "currency": "CNY"}],
    "parameters": [{"name": "参数", "value": 37, "unit": "degC", "allowed": [35, 39], "source": "设备手册|预实验|文献|unknown"}]
  }],
  "constraints": {"total_time_min": 480, "budget": 5000, "currency": "CNY", "sample_size": 24},
  "risks": [{"mode": "模式", "detection": "检测判据", "stop_point": "止损点", "fallback": "替代路径"}],
  "factors": [{"name": "剂量", "levels": [0, 1, 10]}]
}
```

省略字段不是已知；可写 `unknown`，不能用空字符串伪装证据。`range`/`allowed` 是含端点的 `[min, max]`；参数 `value` 须同单位。步骤 `id` 唯一且依赖必须存在。无汇率证据不混加币种；设备型号、规格和价格只来自材料，否则为 `unknown`。

## 六步工作流

按下面顺序工作。完整链路是：**目标 → 可检验假设 → 变量操作定义 → 对照设计（每个对照排除哪类混杂） → 步骤绑定设备、材料、参数（量程/单位/来源） → 排期与预算核算 → 风险异常与止损 → 确认项清单**；交付中收束为六步。

### 1. 目标与可检验假设

复述对象、比较关系、读出与边界，区分“想了解什么”和“要做什么”。假设写成可被观察结果支持或反驳的关系，不写成既成结论；指出变量与可能混杂。材料不足就列待确认；假设存在不证明因果、功效或样本量。

### 2. 变量操作定义

为每个变量填写 `name`、`role`、`operational_definition`、`measurement`、`unit` 与范围；操作定义说明如何施加、读出、记录和判定，不用“适当”等模糊词。显式化单位、量程、时间点、批次/操作者等混杂；测量方法、阈值、重复数或统计方法未知就列缺口。缺操作定义、单位、测量或范围须进入 completeness 与确认项。

### 3. 对照设计

每个对照写 `type`、描述和 `excludes`，说明排除的混杂、保持一致的条件与有效判据。`blank` 不等于 `negative`，`negative` 不等于 `vehicle`，`positive` 不保证目标结果阳性。无对照或仅有 `blank`/缺 `positive`、`negative` 时脚本给 warning，但不声称所有学科强制这些组别。读取 `references/control-checklist.md`；不适用时记理由和来源，不为满分虚增组别。

### 4. 步骤、设备、材料与参数绑定

每步有唯一 `id`、名称、时长、依赖，并绑定实际使用的设备、材料和参数。设备记型号/量程/单位，材料记规格/数量/单价/币种，参数记值/允许区间/单位/来源。来源只能是可定位的案例材料；否则 `unknown`。脚本只核对同一步骤且单位字符串相同的设备量程，不隐式换算；缺 `allowed` 为 `unverified`，来源 `unknown` 不能宣称已验证。

### 5. 排期与预算核算

用 `depends_on` 拓扑排序；有环就报告环成员，不给可执行排期。已知时长时计算允许并行的 `critical_path_min` 与步骤相加的 `serial_total_min`。关键路径与 `total_time_min` 比较并给出超出分钟；串行超限另警告，不能假定共享设备/人员/等待没有冲突。缺时长或依赖则保留 `unknown`。

预算只汇总每步材料的 `quantity * unit_price`。缺单价、数量、币种或币种不匹配时列入 `unknown_cost_items`，不填零；`total_known_cost` 是已知小计，`is_lower_bound: true` 表示下限。下限超预算可确定超支，下限未超不能证明最终不超。人工、设备占用、税费、运输和未声明材料既不自动加入也不自动免费。

### 6. 风险异常、止损与确认项

每个风险写 `mode`、可观察的 `detection`、`stop_point` 与有条件的 `fallback`；缺任一项保留缺口。对污染、越界、对照失效、数据丢失、设备不可用、样本不足及预算/时间超限，说明何时暂停解释、谁能决定重跑、替代需何批准。读取 `references/risk-register-template.md`；它不提供安全指令，只登记证据与版本。

最后审阅 `confirmation_items`：至少覆盖专家、safety/安全、ethics/伦理适用性和 equipment availability/设备可用性；脚本自动加入缺失、违规与未知费用。它是待人审清单，不是批准。输出前确认数字来自输入或脚本，建议区分候选/待确认/已确认，不暗示实测结果。

## 校验器与输出契约

在技能根目录运行：

```bash
python3 scripts/plan_check.py --input plan.json
python3 scripts/plan_check.py --input plan.json --output report.json
```

脚本只用 Python 标准库；省略 `--output` 写 UTF-8 JSON 到 stdout，给出时写文件。非法 JSON、步骤非列表、未知依赖、重复 id、参数结构错误或依赖环均非零退出并写 stderr。返回 0 只代表报告生成，不代表无 violation；必须读 `violations`、`warnings`、`uncertainty`。

报告顶层固定含 `objective`、`hypothesis`（原样回显，缺失为 `unknown`）、`completeness`、`violations`、`warnings`、`schedule`、`budget_check`、`design_table`、`confirmation_items`、`uncertainty`。`completeness.score` 是六要素等权平均，`elements` 含 `present`、`missing`、`status`、子项 `score`。量程违规带步骤 id、参数名、值、区间、单位；设备违规另带设备量程；无 `allowed` 只能 `unverified`。排期字段为 `order`/`critical_path_min`/`serial_total_min`/`within_time`，预算字段为 `total_known_cost`/`is_lower_bound`/`within_budget`/`unknown_cost_items`。

有 `factors` 时按各因素 `levels` 的笛卡尔积生成一行一个组合的 `design_table`，最多返回 512 行；超过上限必须在 `uncertainty` 说明全组合数和截断，不能把前 512 行称作完整设计。没有因素时返回空表并说明未推断因素。设计表不自动增加对照、重复、随机化、区组、样本量或功效证明。

示例/越界演示见 `examples/example-plan.json` 与 `examples/README.md`；对照和风险参考见两个 `references/` 文件。它们不是外部权威来源。

## 多版本方案比较与完善

案例有多个候选版本时，保留每版 JSON、来源、报告和改动理由并逐版运行脚本；按时间/预算、量程、依赖环及安全/伦理前置等硬约束淘汰或标记，再比较完整性、风险、对照、复现性和确认量。`unknown` 不是通过态，硬约束证据缺失应待确认或不足证据。

记录旧值、新值、证据定位、影响、接受者和时间。组合候选优点必须命名为新版本并全量重检；不静默合并、覆盖或抹去原案。比较时分开脚本事实与人工判断，不把建议分数、排序或风险等级写成实测对比。

## 诚信红线

- 参数、价格、设备规格、量程、单位换算依据和来源只来自案例材料；没有材料就标 `unknown`，不凭产品常识、搜索记忆或“行业通常”填数。
- 不把规划场景宣称为真实实验室报价、设备可用、已校准、已获安全批准或已通过伦理审查；不代替安全负责人、伦理委员会、设备管理员、统计专家或领域专家作决定。
- 不预测实测结果，不把假设、期望方向、示例输出、synthetic 数据或脚本通过态写成观测结果；不把“无 violation”写成“实验可安全执行”。
- 不将未知价格当零、不将缺失时长当零、不将未知参数当通过、不静默夹紧越界值、不用单位不一致的设备量程假装交叉验证。
- 发现输入不完整、冲突或危险时如实停在“待确认/insufficient evidence”，列出所需证据与负责人；不要用冗长解释掩盖缺口。

## Harbor 评测运行契约

官方评测安装在 `/skills/weekly-skill`，不要假设与本地路径相同。官方 DeepSeek Harness 对 3 个固定案例各运行 3 次，预算 64 次请求/900 秒/单次 16384 tokens。评测文件优先于示例：

1. 先逐字读取 `/input/case.json` 与 `task.md`，不能只看摘要；`case.json` 的 `output_contract` 字段名、嵌套、枚举和值域必须逐字保留，不得被本技能结构替换。
2. 尽早把合法初版写入 `/app/output/result.json`，顶层 `status: partial`，再补全；候选、脚本产物和日志放 `/app/work`。
3. 最终顶层至少含 `case_id`、`status`、`sources`、`uncertainty` 及 `output_contract` 全部字段。`status` 只能为 `complete`/`partial`/`insufficient_evidence`/`failed`；证据不足不虚报 complete。`sources` 写可定位的文件/字段/页段/产物。
4. 时长、预算、组合数、完整性分数等数字只取脚本真实输出；报错如实记录并保留 `unknown`/失败状态，绝不心算。
5. 提交前确认 JSON 合法 UTF-8、字段齐全、类型正确、状态/来源/不确定性一致，无 synthetic 冒充案例事实或半截 JSON。时间/预算紧张时先保证可解析的 partial 骨架。
