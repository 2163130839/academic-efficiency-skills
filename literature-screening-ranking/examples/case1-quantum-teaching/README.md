# 案例一：量子教学文献筛选

**数据声明：自造测试数据，非真实文献，DOI 为虚构示例格式。** 条目用于验证解析、筛选、去重和理由展示，不可引用，也不能代表真实量子教学证据。三个挑战固定案例原文没有提供，此案例按挑战名自拟，未核实。

## 研究问题

哪些面向高校学习者、涉及量子计算/量子线路教学且提供可辨识研究方法的记录，值得优先全文复核？

## 纳入与排除标准

- 标题、摘要或关键词至少命中 `quantum`、`qubit`、`circuit`、`teaching`、`learning` 中的纳入词之一。
- 仅排除词 `editorial`、`opinion` 命中时排除。模拟、教学、学习科学条目保留供人工判断。
- 保留 2018–2026 年记录，排除范围外年份。
- 样本数不足 10 时在细节复筛排除。没有样本数不等于自动排除，会标 unknown 并降低分数。
- 所有文献标题、作者和 DOI 是本案例的虚构格式数据。

## 运行

在包根目录执行：

```bash
python3 scripts/screen.py --input examples/case1-quantum-teaching/records.csv --config examples/case1-quantum-teaching/config.json --question "哪些量子教学研究值得优先全文复核？" --format both --output-prefix /tmp/case1-quantum-teaching
```

## 预期看点

输入 10 条，脚本会演示同 DOI 重复合并（标题去重由单元测试覆盖）；早期年份、排除关键词、过小样本、主题无关（未命中纳入词）和低分项进入排除统计；缺样本量或摘要保持 unknown。排名 A/B/C 只是阅读优先级，不代表已完成全文筛选。
