# 自造示例

`example-input.csv` 是完全自造的演示表，含一个明显异常值和 batch 标签；不代表真实实验、湿实验测量或有效科学阈值。`example-config.json` 也只演示方案字段登记。

从 Skill 包根目录运行：

```bash
python3 scripts/analyze.py --input examples/example-input.csv --config examples/example-config.json --format both --output-prefix /tmp/eri-example
```

生成 `/tmp/eri-example.json` 与 `/tmp/eri-example.md`。检查 JSON 的 `sources.rows` 可按 row_id 回到 CSV 行和 `sheet`/`cell` 来源字段。
