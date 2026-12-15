# 案例二：电池材料文献筛选

**数据声明：自造测试数据，非真实文献，DOI 为虚构示例格式。** 条目用于功能测试，不可引用，也不是挑战组提供的固定案例。挑战固定案例原文未拿到，本案例按挑战名设计，未核实。

## 研究问题

哪些关于锂离子电池正极材料循环稳定性与容量保持的实验记录值得优先全文复核？

## 纳入与排除标准

- 标题、摘要或关键词命中 `battery`、`cathode`、`cycling`、`capacity retention` 或 `lithium-ion`。
- 排除词为 `editorial` 与 `advertisement`。
- 年份为 2019–2026，类型须为 experimental study、methods paper 或 rct。缺类型保留 unknown。
- 最小样本单位是独立电池/电芯，少于 5 时排除。电池重复与电极重复不可混为同一单位。
- DOI、题名和摘要全为虚构示例数据。

## 运行

```bash
python3 scripts/screen.py --input examples/case2-battery-materials/records.json --config examples/case2-battery-materials/config.json --question "哪些电池正极循环稳定性研究值得全文复核？" --format both --output-prefix /tmp/case2-battery-materials
```

## 预期看点

JSON 使用 `{ "records": [...] }` 包装。样本包含同题名去重、材料类型/年份硬排除、样本下限和缺失 DOI/样本数。摘要句证据来自输入文本，不能当成真实研究结果。
