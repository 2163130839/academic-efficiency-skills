# 运行记录

运行日期：2026-12-15

## 单元测试

命令：

```text
python3 -m unittest discover -s tests -v
```

结果：10 个用例通过，0 个失败，0 个错误。

## 案例运行

命令及输出均来自本次实际运行。排除数以去重后记录为口径，分级计数包含 excluded。

```text
python3 scripts/screen.py --input examples/case1-quantum-teaching/records.csv --config examples/case1-quantum-teaching/config.json --format json > /tmp/literature-screening-case1.json
python3 scripts/screen.py --input examples/case2-battery-materials/records.json --config examples/case2-battery-materials/config.json --format json > /tmp/literature-screening-case2.json
python3 scripts/screen.py --input examples/case3-single-cell-methods/records.bib --config examples/case3-single-cell-methods/config.json --format json > /tmp/literature-screening-case3.json
```

| 案例 | 输入 | 去重移除 | 去重后 | 排除 | A | B | C | excluded | 第一名标题 | 得分 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| case1 quantum teaching | 10 | 1 | 9 | 5 | 1 | 2 | 1 | 5 | Quantum Circuit Teaching with Stepwise Statevector Feedback | 66.443648 |
| case2 battery materials | 10 | 1 | 9 | 4 | 2 | 3 | 0 | 4 | Electrolyte Additive Screening for Lithium-Ion Battery Cycling | 65.158803 |
| case3 single-cell methods | 10 | 1 | 9 | 3 | 1 | 1 | 4 | 3 | {scRNA-seq} Quality Control with Nested {RNA} Labels | 62.184502 |

三个案例的审计守恒标志均为 true。

独立复核（2026-12-15）：复跑 unittest 10/10 通过；逐篇校验 score_breakdown 五个分项之和与总分差 < 1e-6，全部成立；三例排除原因分别为 case1 排除词/年份/样本下限/未命中纳入词/低分各 1，case2 排除词/年份/样本下限/未命中纳入词各 1，case3 排除词/年份/样本下限各 1。复核中调整了示例 A 级阈值（62/63/58）以演示 A 级，并把两条主题无关干扰条目改到不命中纳入词，使其按纳入规则排除；上表为调整后真实复跑结果。

## 包体统计

包体大小：87413 bytes，共 17 个文件。统计范围为当前目录及子目录中的全部普通文件，包含本运行记录；排除 `.git`、`__pycache__`、`.pyc`、`.pyo` 和写入 `/tmp` 的 CLI 输出。缓存清理后统计。

## 2026-12-15 固定案例适配试跑（等价输入，非固定案例原文）
按候选池含重复/版本变体/缺失元数据的案例形态，用 examples/case1 等价候选池试跑 `scripts/screen.py`：输入 10 条，去重合并 1 条（DOI 匹配，保留 merged_ids），排除 5 条，候选 4 条（A1/B2/C1），计数对平 10=1+5+4，覆盖审计完整。
unittest：10/10 全过。
