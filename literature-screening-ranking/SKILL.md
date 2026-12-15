---
name: literature-screening-ranking
description: 对用户提供的学术文献 CSV、JSON 或 BibTeX 做可审计的去重、标题摘要初筛、细节复筛接收、可解释评分与 A/B/C/排除排序。触发词包括文献筛选、系统综述、初筛、全文复筛、纳入排除、PRISMA、文献排序、DOI 去重、证据句、literature screening、study selection、paper ranking。仅处理已有记录，不负责检索真实文献、生成引用或替代人工双人筛选。
---

# 目标与边界

使用 `scripts/screen.py` 将用户已有的文献记录转换为机器可复跑的排名与审计记录。脚本负责数值、规则、去重、计数和原文句子抽取，模型只解读这些结果并指出待核实项。默认产出开放格式 Markdown 和 JSON。

## 触发与不触发

触发场景包括已有 CSV、JSON、BibTeX 文献库的系统综述初筛、证据地图候选排序、研究问题相关度排名、DOI/标题去重、纳入排除审计、PRISMA 式数量记录。

不触发场景包括要求联网检索或下载文献、凭空补写 DOI/引用、从摘要推断未提供的样本量、撰写未经来源支持的研究结论、替代双人全文筛选、统计 Meta 分析效应量合并，以及只要求通用写作或参考文献格式化的任务。

## 输入规格

调用者提供研究问题、纳入标准、排除标准以及文献列表。文献列表支持 CSV、JSON 和基础 BibTeX。推荐所有字段都保留原始值，未知值写 `unknown` 或留空。

| 字段 | 类型 | 用途 |
| --- | --- | --- |
| `title` | 字符串 | 标题去重、关键词相关度、排名展示 |
| `authors` | 字符串或数组 | 可追溯作者信息，不参与自动事实补全 |
| `year` | 四位整数 | 年份硬排除与新近度 |
| `doi` | 字符串 | 优先 DOI 去重，规范化为小写裸 DOI |
| `abstract` | 字符串 | 标题摘要初筛、摘要证据句、完整度 |
| `type` | 字符串 | 类型硬排除与类型质量 |
| `sample_size` | 非负整数 | 最小样本量排除与对数缩放分 |
| `venue` | 字符串 | 展示和审计 |
| `keywords` | 字符串 | 关键词相关度，可用分号分隔 |
| `full_text_decision` | `include`/`exclude`/`unknown` | 人工全文复筛决定；缺失为 `unknown` |
| `full_text_reason` | 字符串 | 人工全文决定的原始理由 |

CSV 列名大小写、空格和常见同义名可容忍。JSON 顶层可为数组，或 `{ "records": [...] }`。BibTeX 支持 `@article{key, title={...}, author={...}, year={...}, doi={...}, abstract={...}}` 基本字段，花括号可以嵌套。未识别的额外字段保存在来源快照中，不用来推断事实。

规则配置 JSON 可设置 `include_keywords`、`exclude_keywords`、`year_min`、`year_max`、`types_include`、`types_exclude`、`min_sample_size`、`weights`、`thresholds`、`type_quality`、`reference_year`、`recency_window`、`sample_size_cap` 和 `abstract_target_length`。权重会归一化到总和 1，分项加权贡献之和等于总分。

## 输出规格

每篇记录包含 `grade`（`A`、`B`、`C` 或 `excluded`）、`rank`、`score`、`score_raw`、`score_breakdown`、`reasons`、`evidence_sentence`、`evidence_source`、`uncertainties`、`review_status`、规则结果、输入来源快照和去重合并项。命中排除关键词、年份或类型硬规则即为 `excluded` 并给出原因。无法判断的字段、人工全文决定和证据句写 `unknown`。

JSON `meta` 包含输入数、去重移除数、排除数、A/B/C/排除计数、全文已确认/待复核数、去重合并与冲突、有效配置和六步审计轨迹。Markdown 输出提供排名表、每篇理由、摘要原文证据句、分项分数、不确定项和审计表。

## 六步工作流

1. **标准结构化与识别**：统一列名、整数和 DOI 格式，保留未知值与字段问题。
2. **去重**：先按规范化 DOI，再按规范化标题。每组保留信息更全者，补齐缺失字段并记录被合并项、字段来源、冲突和不同 DOI 的同标题警告。
3. **标题摘要初筛**：应用纳入/排除关键词。标题命中优先于摘要命中；缺标题或摘要时不猜测，写 `unknown`。
4. **全文/细节复筛**：接收用户已填写的 `full_text_decision`。没有人工决定就保持 `unknown`，不会假装已经读过全文。最小样本量和其他细节规则在此阶段审计。
5. **评分排序**：按配置计算关键词相关度、年份新近度、类型质量、样本量和摘要完整度，输出每个分项的原始分与加权贡献，再依据阈值分级。
6. **审计轨迹**：输出 PRISMA 式每步输入、移除和输出计数，检查计数守恒，并保留可复跑配置与来源。

## 脚本调用

```bash
python3 scripts/screen.py --input <file> \
  [--config cfg.json] [--question '研究问题'] \
  [--format md|json|both] [--output-prefix out]
```

默认 Markdown 写标准输出。`both` 写 `<output-prefix>.md` 与 `<output-prefix>.json`，未给前缀时使用 `screening-results`。脚本只使用 Python 标准库，配置错误、输入结构错误和不安全的输出覆盖会返回非零退出状态。

## 学术诚信红线

- 不编造文献、作者、DOI、引用、样本量、研究结果或全文内容。
- 缺失字段必须标记 `unknown`，不能用常识、标题或模型记忆填充。
- `evidence_sentence` 必须逐字来自输入摘要，且包含配置的纳入关键词。没有摘要或没有命中原句时为 `unknown`。
- DOI 只做格式规范化和去重键，真实性与解析有效性仍是 `unknown`，由人工核验。
- 示例数据明确是自造测试数据，不可作为真实文献引用。

## 边界

自动排名用于安排阅读优先级，不替代人工双人筛选、冲突裁决、全文资格判断或研究者的纳入决定。本 Skill 不做 Meta 分析效应量合并、偏倚统计推断或因果结论。偏差识别与流程建议见 [references/bias-checklist.md](references/bias-checklist.md) 和 [references/prisma-workflow.md](references/prisma-workflow.md)，评分锚点见 [references/scoring-rubric.md](references/scoring-rubric.md)。

## Harbor 评测契约（玻尔 AI 产品挑战赛）

- 挑战完整 ID：`challenge-2dd1f64c`（2026-12-15 登录态核实）。评分：实际效果 40（完成度 15、正确性 15、完整性 5、可验证性 5）、增益 25、创新 15、可靠性 10、生态 10，公开 GitHub 链接 +5（GITHUB_URL.txt 暂未放入，是否建仓待决定）。
- 评测方式：Skill 安装于 `/skills/weekly-skill`，对 3 个固定案例各跑 3 次重复，与无 Skill 基线同输入对照。输入为 `/input/case.json` 与 `task.md`，工作目录 `/app/work`。
- 输出必须写入 `/app/output/result.json`，包含该案例 `output_contract` 的全部字段与 `case_id`；同时诚实标注 `status`、`sources`、`uncertainty`：做不到或信息缺失时如实写明，不得编造数值、来源或结论。
- **待适配**：固定案例原文尚未下载（须 CLI 登录后 `playground task download --challenge-id challenge-2dd1f64c` 拉取），`output_contract` 的确切字段名以案例下载后为准；拿到后先逐字段对照本 Skill 输出再提交。本地示例为自造同类案例，不冒充固定案例。
- 数值结论一律来自包内确定性脚本的真实运行输出；脚本报错时在 result.json 中记录错误与不确定性，不心算补数。
