# 案例三：单细胞方法文献筛选

**数据声明：自造测试数据，非真实文献，DOI 为虚构示例格式。** BibTeX 记录与标题、作者、摘要全部为虚构测试数据，不可引用，不代表挑战提供的固定案例。挑战固定案例原文未取得，此案例按挑战名称设计，未核实。

## 研究问题

哪些单细胞 RNA 测序样本制备、质量控制和批次校正方法记录值得优先阅读全文？

## 纳入与排除标准

- 纳入词包括 `single-cell`、`single cell`、`scRNA-seq`、`RNA sequencing`、`quality control`、`batch correction`。
- 排除词为 `editorial` 与 `commentary`。
- 仅保留 2020–2026 年；类型限于 methods paper、experimental study、systematic review，editorial 等评论类排除。
- 样本量下限为 4 个独立样本，缺样本数保留 unknown。
- 测试条目特意包括带嵌套花括号的 BibTeX 标题、DOI 重复和标题重复。

## 运行

```bash
python3 scripts/screen.py --input examples/case3-single-cell-methods/records.bib --config examples/case3-single-cell-methods/config.json --question "哪些单细胞测序方法需要优先全文复核？" --format both --output-prefix /tmp/case3-single-cell-methods
```

## 预期看点

BibTeX 解析器保留 `{RNA}`、`{QC}` 这样的嵌套保护格式并处理 DOI/摘要字段。重复条目记录合并来源。评论、过早年份、低样本量触发排除，缺元数据写 unknown。作者或 DOI 的真实性不会从条目语法推断。
