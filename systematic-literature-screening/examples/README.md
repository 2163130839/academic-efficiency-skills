# 示例

`example-input.json` 是明确标注为 `synthetic: true` 的自造夹具，不是真实文献，也不代表任何数据库检索结果。标题和摘要使用明显的 synthetic 英文句子，专门覆盖 DOI 重复、预印本/正式版同题名、缺摘要、日期越界、语言不符、排除词命中、已仲裁冲突和未仲裁冲突。

## 运行

在仓库根目录执行：

```bash
python3 scripts/screen_audit.py \
  --input examples/example-input.json \
  --output /tmp/synthetic-audit.json
```

省略 `--output` 会把 JSON 打到标准输出。脚本不联网，所有数字来自这个本地 synthetic 输入。

## 示意输出

本次示例运行的 `audit` 为：

```json
{
  "input_count": 9,
  "duplicates_removed": 2,
  "after_dedup": 7,
  "included": 2,
  "excluded": 3,
  "manual_review": 2,
  "conflicts": 2,
  "pending_arbitration": 1,
  "closure_check": true
}
```

- `r2` 以 DOI 规范化结果合并到 `r1`；`r4` 以标题合并到 `r3`。
- `r3`/`r4` 组显示 `preprint` 与 `journal` 两种 `version_variants`，并显示 `doi_conflict` warning。
- `r3` 的 `include`/`exclude` 冲突有仲裁，最终为 `include`；`r9` 的 `include`/`maybe` 冲突无仲裁，最终为 `pending_arbitration`，按约定计入 `manual_review`。
- `r5` 因缺摘要且标题不能完成所有纳入标准而进入 `manual_review`；`r6`、`r7` 分别由日期和语言排除；`r8` 命中 `EXC-ANIMAL`。

以上只说明脚本对自造输入的行为，不能外推到真实研究或全局召回率。
