# 检索协议模板

> 这是可复制的空白模板，不是检索结果。填写前先确定研究问题和证据边界；填写后把版本、原始查询和导出快照一并保存。

## 1. 协议元数据

- `protocol_id`：
- `version`：`v1`
- `owner`：
- `approved_on`：
- `change_log`：

## 2. 研究问题

- 研究问题（原文）：
- 人群/对象（P）：
- 暴露或干预（I/E）：
- 对照（C）：
- 结局（O）：
- 研究设计边界：

## 3. 检索计划

| 数据库/来源 | 平台或版本 | 字段 | 完整检索式 | 过滤器 | 检索日期 | 导出文件/哈希 |
| --- | --- | --- | --- | --- | --- | --- |
|  |  |  |  |  |  |  |

- 日期范围：`date_from` ______ 至 `date_to` ______
- 允许语言：
- 是否检索灰色文献/预印本：
- 去重工具和顺序：先规范化 DOI，再规范化标题。
- 快照限制：

## 4. 纳入标准

每一条标准都应有唯一 code。脚本将同一 criterion 的 `keywords_any` 解释为任一命中，将 `keywords_all` 解释为全部命中；所有 include criteria 都命中才纳入。

| code | description | keywords_any | keywords_all | 人工判定说明 |
| --- | --- | --- | --- | --- |
| `INC-POP` |  |  |  |  |

## 5. 排除标准

排除标准先于纳入标准运行。日期和语言范围是硬规则；无法由题录确认的情况不要臆测，放入人工复核。

| code | description | keywords_any | keywords_all | 人工判定说明 |
| --- | --- | --- | --- | --- |
| `EXC-` |  |  |  |  |

## 6. 筛选与仲裁计划

- 标题/摘要初筛者 A：
- 标题/摘要初筛者 B：
- 独立判断值：`include` / `exclude` / `maybe`
- 冲突类型：`include_vs_exclude` / `include_vs_maybe` / `exclude_vs_maybe`
- 仲裁者：
- 仲裁完成条件：
- 缺摘要或信息不足如何处理：`manual_review`
- 不允许的做法：平均两个决定、以多数票掩盖未仲裁冲突、补造摘要或 DOI。

## 7. 输出和审计

预期输入 JSON 至少包含如下结构；完整题录应单独保存，不能只保留汇总数字：

```json
{
  "protocol": {
    "version": "v1",
    "research_question": "",
    "databases": [],
    "fields": ["title", "abstract"],
    "date_from": 0,
    "date_to": 0,
    "languages": [],
    "query": "",
    "searched_on": "YYYY-MM-DD"
  },
  "include_criteria": [
    {
      "code": "INC-POP",
      "description": "",
      "keywords_any": [],
      "keywords_all": []
    }
  ],
  "exclude_criteria": [],
  "records": []
}
```

运行：

```bash
python3 scripts/screen_audit.py --input case.json --output audit.json
```

提交前核对：

- `input_count = duplicates_removed + after_dedup`；
- `after_dedup = included + excluded + manual_review`；
- `manual_review` 明确是否包含 `pending_arbitration`；
- 题名重复的不同 DOI 有 `warning: doi_conflict`；
- 预印本/正式版归组且 `version_variants` 可见；
- 每个 `evidence_sentence` 要么逐字来自摘要，要么是 `unknown`；
- 协议版本、原始快照、脚本输出和人工复核清单可互相定位。
