---
name: systematic-literature-screening
description: 用于系统性文献检索、纳排筛选、系统综述与 PRISMA 工作流，尤其适合检索协议版本化、题录快照去重、双人筛选、冲突仲裁、理由码和 systematic review screening；只处理用户已经提供的题录或案例快照，不联网检索、不编造文献或 DOI，也不替代研究者的最终判断。
---

# 系统性文献检索与纳排筛选

## 目标与边界

本技能把一份已经取得的题录快照变成可复核的筛选审计，关注协议、记录保真、标题/摘要纳排、重复记录、版本变体、双人判断和计数闭合。目标不是替研究者“决定真相”，而是让决定可追溯到协议、题录文本、理由码和人工确认点。

输入必须来自用户、案例文件或本地导出的数据库结果。技能不访问数据库或其他网络服务，不补写缺失的摘要、年份、语言、来源、DOI 或研究结论。只有标题/摘要快照时，不能声称完成全文筛选、全局召回或 PRISMA 全流程；无法判定的条目进入 `manual_review` 或不确定项清单。

脚本是确定性的审计辅助器，不是医学、法律或研究伦理审批器。研究者负责定义标准、证据边界、最终仲裁和论文中的方法学表述。

## 触发与不触发

**触发本技能：**

- 用户说“系统性文献检索”“纳排筛选”“系统综述”“PRISMA”或 `systematic review screening`。
- 用户要建立或审查检索协议、版本、数据库检索记录、去重、预印本/正式版归并或理由码。
- 用户要比较双人独立筛选、计算一致率/Cohen's kappa、列出冲突或记录仲裁。
- 用户提供 `case.json`、CSV/JSON 题录快照、标题摘要清单，并要求透明筛选或审计计数。

**不触发或应转交：**

- 要求联网搜索、自动下载全文、绕过付费墙、抓取数据库或声称“所有相关研究”；应先取得允许的本地快照，不能用本技能假装完成检索。
- 只想做普通关键词搜索、新闻/网页去重、专利检索、引文格式化或全文语义总结；这些任务不需要本技能的纳排审计。
- 要求模型替研究者做最终医学结论、风险/偏倚评级、Meta 分析效应量或伦理审批；可以整理提供的结果，但要明确交由相应流程。

## 输入规格

脚本接受 JSON 对象。必需顶层键是 `protocol`、`include_criteria`、`exclude_criteria` 和 `records`；`protocol.version` 应存在且每次标准改动都升级。缺失可选字段不补造，输出写 `unknown` 或把问题放入 `uncertainties`。

| 部分 | 关键字段 | 约束与核查 |
| --- | --- | --- |
| `protocol` | `version`、`research_question`、`databases`、`fields`、`date_from`、`date_to`、`languages`、`query`、`searched_on` | 原样回显；核对范围、字段、语言、日期和检索日期。 |
| `include_criteria` | `code`、`description`、`keywords_any`、`keywords_all` | 每一条 criterion 都要命中；`keywords_any` 任一命中或 `keywords_all` 全部命中即算该 criterion 命中。 |
| `exclude_criteria` | 同上 | 先于纳入条件检查；任一排除 criterion 命中即排除。 |
| `records` | `id`、`title`、`abstract`、`doi`、`year`、`language`、`source`、`version_type` | `reviewer_a`/`reviewer_b` 可为 `include`、`exclude`、`maybe`；`arbitration` 可为 `include`、`exclude` 或 `null`。 |

`title` 和 `abstract` 是判定文本。关键词匹配是大小写不敏感的文本包含匹配，不等同于词干分析、同义词扩展或语义等价。协议若要求这些能力，必须在快照外另行记录具体策略，不能把脚本的简单匹配写成高级检索能力。

## 六步工作流

### 1. 协议版本化

先写清研究问题、PICO/PECO 或等价框架、数据库、字段、日期窗口、语言、检索式、检索日期、纳入/排除 criterion 和理由码。给协议一个不可含糊的 `version`，把每次改动作为新版本。保存旧协议和旧判定，不在原地覆盖历史。

### 2. 检索记录

对每个数据库记录实际使用的检索式、字段、日期、过滤器、返回数量、导出文件和快照哈希（如果用户提供）。导入时保留原始 `id`、题名、摘要、DOI、年份、语言和来源。字段缺失要显式记录，不能根据题名猜摘要或用当前日期填 `searched_on`。快照不等于数据库全量结果，报告中要说明它的边界。

### 3. 去重与版本变体

先规范化 DOI：去 `https://doi.org/`（也接受等价的 HTTP 形式）前缀、小写、去空白；再规范化题名：小写、去标点、多空格合并。重复组保留摘要和 DOI 信息更全的代表记录，其他输入行保留在输出并以 `duplicate_of` 指向代表。每组保留 `doi_match` 或 `title_match` 依据。预印本和正式版同题名只算一个证据组，组内列出 `version_variants`，而不是把版本数当独立研究数。

相同规范化题名但 DOI 不同仍按题名归组，但必须在 `warning` 中写明 `doi_conflict`，并保留冲突信息；不可以静默抹掉其中一个 DOI。去重只解决证据计数，不替研究者判断版本是否为同一研究；必要时将该组送人工确认。

### 4. 标题/摘要纳排、理由码与证据句

对去重代表记录先查排除 criterion，再查纳入 criterion。排除命中即 `exclude`；排除未命中且所有纳入 criterion 命中才 `include`；缺一个纳入 criterion 时 `exclude`，并加 `MISS-<criterion-code>`。年份在协议区间外加 `EXC-DATE`，语言不在协议允许列表加 `EXC-LANG`，这两类直接排除。摘要缺失、且标题无法判定所有纳入 criterion 时用 `manual_review` 和 `NEED-ABSTRACT`，不得把缺失当作“没有该特征”。

`evidence_sentence` 必须是摘要中逐字存在、且含实际命中关键词的原句；不能改写、拼接或翻译。没有摘要、命中只发生在标题、或摘要没有包含命中词的完整句子时写 `unknown`。理由码必须来自协议或 [references/reason-codes.md](references/reason-codes.md)，同时记录不确定项。

### 5. 双人独立判断与冲突仲裁

两位筛选者应在看对方决定前独立填 `reviewer_a`、`reviewer_b`。二者都存在且不同就产生冲突，分类为 `include_vs_exclude`、`include_vs_maybe` 或 `exclude_vs_maybe`。有 `arbitration` 时 `final_decision` 只采用仲裁值并记录仲裁；无仲裁时使用 `pending_arbitration`，不能用平均、投票或多数掩盖分歧。

一致率只统计两位都有合法判断的记录，类别固定为 `include`、`exclude`、`maybe`。Cohen's kappa 按三类别边际分布计算；没有成对判断或期望一致率导致分母为零时，`kappa` 为 `null`，并在 `note` 解释。重复行不作为独立证据重新计入去重后的协议统计。

### 6. 审计计数闭合与人工确认

检查 `input_count = duplicates_removed + after_dedup`，以及 `after_dedup = included + excluded + manual_review`。在后一条等式中，`pending_arbitration` 按最终决定口径计入 `manual_review`，并由 `closure_note` 明示；重复行可展示但不进入 `after_dedup`。冲突数、待仲裁数、实际人工确认清单和全局 `uncertainty` 必须同时给出。闭合为真只是数据管道完整，不代表研究结论可靠；研究者仍需核对样本、版本组、边界条目和仲裁。

## 脚本调用

在仓库根目录运行标准库脚本：

```bash
python3 scripts/screen_audit.py --input examples/example-input.json
python3 scripts/screen_audit.py \
  --input case.json \
  --output /app/output/result.json
```

不带 `--output` 时把 UTF-8 JSON 打到 stdout；带 `--output` 时写文件。输入结构错误、JSON 解析失败或文件错误会写入 stderr 并以非零码退出。输出顶层固定包含 `protocol`、`records`、`dedup_groups`、`conflicts`、`agreement`、`audit` 和 `uncertainty`。输出中的重复行 `decision` 为 `duplicate`、`screened` 为 `false`，代表行才参与 `after_dedup` 的判定计数；这使原始快照和审计分母都可追溯。

## 理由码体系要点

理由码要短、稳定、可检索，并和协议版本绑定。`INC-*` 说明满足的纳入维度；`EXC-*` 说明主动排除原因；`MISS-*` 说明未满足的纳入 criterion；`NEED-ABSTRACT` 说明题名不足以完成判定；`DUPLICATE` 只用于展示重复行，不是研究排除结论。脚本在日期/语言检查后执行排除词检查，排除优先于纳入。自定义 code 不能复用另一个含义，变更含义必须升协议版本并保留映射表。理由码不是证据句，二者分别记录“为什么”与“原文在哪里”。

## 标准漂移防护

标准改版必须升 `protocol.version`，例如从 `v1` 到 `v2`；不得在旧版本结果上直接覆盖。保存旧协议、原始题录、旧输出和改版说明。新标准生效后，对已经筛过的记录执行回溯重判，标注 `reviewed_under_version` 或等价版本信息，旧判定保留为历史值。比较版本时区分“标准造成的变化”和“题录/去重造成的变化”，分别报告新增、移除、理由码、仲裁和计数变化。

## 学术诚信红线

- 不联网时不声称检索过任何数据库，不把案例快照写成全局召回，也不伪造来源、DOI、年份、作者、摘要、检索次数或 PRISMA 流程数字。
- 不把预印本和正式版机械计为两项独立证据，不因 DOI 冲突而静默删除记录；有疑点就留下 warning 和人工确认点。
- 不把缺失摘要、未知语言、未知年份当成排除事实；只按可证明的协议规则判定，其余进入不确定项或人工复核。
- 不伪造双人判断、仲裁、人工复核或一致率；未仲裁冲突必须是 `pending_arbitration`，统计分母必须能从输出重算。
- 证据句必须逐字来自提供的摘要；不得为了让结果看起来完整而改写原文或补充外部知识。

## 固定案例执行要点

遇到固定评测案例时，先读取 `case.json` 和任务说明原文，完整保留要求的字段。全部候选必须一条不丢；标准只能来自案例原文，不能偷偷添加条件。合成重复、版本变体和冲突夹具要如实标注，不能写成真实文献。有限快照不能宣称全局召回、真实数据库覆盖或真实人工复核；没有人工参与时不得伪造复核或仲裁。`output_contract` 与默认字段不同，以案例原文为准并逐字保留。

## Harbor 评测运行契约

Harbor 评测安装在 `/skills/weekly-skill`。官方 DeepSeek Harness 会运行 3 个固定案例，每个案例 3 次；运行预算是 64 次请求、900 秒、单次 16384 tokens。开始时先读取 `/input/case.json` 与 `task.md` 原文，不能凭记忆重述任务；`output_contract` 的字段名和值域必须逐字保留。

尽早在 `/app/output/result.json` 落盘一个 `status: partial` 的初版，再继续补全；中间工作文件放在 `/app/work`，不要把临时草稿混进最终输出。最终 `result.json` 顶层至少要有 `case_id`、`status`、`sources`、`uncertainty` 和 `output_contract` 的全部字段。`status` 只能是 `complete`、`partial`、`insufficient_evidence` 或 `failed`；`sources` 要定位到真实提供的文件/字段，`uncertainty` 要写明缺口和未解决冲突。所有数值必须来自脚本真实运行结果，报错如实记录，不能心算或用预期数字替换失败结果。提交前自查 JSON 可解析、字段齐全、协议版本存在、候选没有丢失、重复和冲突有审计证据，并确认没有把有限快照描述成互联网检索。
