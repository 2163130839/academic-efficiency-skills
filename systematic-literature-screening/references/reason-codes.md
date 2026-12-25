# 理由码字典

本字典供协议引用和脚本输出解释使用。理由码是稳定的机器可读标签，具体 criterion 的 `code` 由研究者在协议中定义。理由码不能替代原文证据句，也不能把未知字段伪装成排除事实。

## 前缀约定

| 前缀/代码 | 含义 | 使用规则 |
| --- | --- | --- |
| `INC-*` | 纳入维度命中 | 每个纳入 criterion 命中后保留其原始 code；多个维度可同时出现。 |
| `EXC-*` | 明确排除 | 排除 criterion 命中或硬范围规则触发；排除优先于纳入。 |
| `MISS-<code>` | 纳入维度未命中 | 仅在排除条件未命中且该纳入 criterion 未命中时使用。`<code>` 原样来自协议。 |
| `NEED-ABSTRACT` | 摘要缺失且标题不足以完成纳入判定 | 进入 `manual_review`，不得按“无证据”直接排除。 |
| `EXC-DATE` | 年份超出 `protocol.date_from` 至 `date_to` | 只有年份可解析且确实越界时使用；未知年份应进不确定项。 |
| `EXC-LANG` | 语言不在 `protocol.languages` | 只有语言字段有值且不在允许列表时使用；缺失语言不等同于不合格。 |
| `EXC-ANIMAL` | 动物研究排除示例 | 只有协议明确声明该排除 code 时使用，不可把示例当通用规则。 |
| `DUPLICATE` | 展示行是重复记录 | 只标记 `duplicate_of` 指向的非代表行，不计入去重后证据数。 |
| `unknown` | 没有可安全归类的理由 | 保留原始缺失信息，并在 `uncertainties` 说明原因。 |

## 组合和优先级

1. 先应用日期与语言硬范围，再检查 `exclude_criteria`；它们任一命中即为 `exclude`。
2. 排除 criterion 按“`keywords_any` 任一命中或 `keywords_all` 全部命中”判断。多个排除 criterion 命中时全部保留其 code，不能只留第一个。
3. 排除都未命中后，只有所有 `include_criteria` 命中才有 `INC-*` 组合；任一未命中则写对应 `MISS-*`。
4. 摘要缺失时，标题若已经满足所有纳入 criterion 可以判定；标题无法完成任一 criterion 才写 `NEED-ABSTRACT` 和 `manual_review`。
5. 有命中词的摘要原句写入 `evidence_sentence`。日期/语言硬排除没有命中摘要词时，证据句为 `unknown`。
6. `DUPLICATE` 是记录管理标签，不是研究内容排除理由。`doi_conflict` 是 `warning` 文本，用来提示同题名不同 DOI 的人工确认，不要把它伪装成普通 `EXC-*`。

## 自定义 code 约束

- 用大写短码并在同一协议版本内保持唯一，例如 `INC-POP`、`EXC-NOT-HUMAN`。
- `description` 要说明可观察的判定边界；关键词只作为可重复的标题/摘要线索。
- 改变 code 含义、关键词或优先级时升级 `protocol.version`，保留旧版结果，并对已筛记录回溯重判。
- 不要用 `INC-*` 表示“研究质量高”，也不要用 `EXC-*` 表示“作者结论不可信”；纳排理由和偏倚/质量评价是不同流程。
