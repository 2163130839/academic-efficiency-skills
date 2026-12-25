# Editable Data Recovery

`challenge-c429b75d` / S05：由 PNG/JPG 曲线图与 `meta.json` 恢复估读数据，生成可编辑 SVG。入口为 [SKILL.md](SKILL.md)，调用无需联网；PNG 主路径使用标准库，JPG 先试 Pillow，再尝试本机转换工具。

```bash
cd challenge-skills/editable-data-recovery
python3 digitize.py chart.png meta.json /tmp/digitize-output
cd ../..
python3 -m unittest discover -s challenge-skills/editable-data-recovery/tests -v
```

也可从任意目录直接执行包根入口：`python3 /path/to/editable-data-recovery/digitize.py <图片> <meta.json> <输出目录>`；安装为 skill 时用 `python3 /skills/weekly-skill/digitize.py ...`。输出 `data.csv`（`series,x,y`）、`figure.svg`（text/polyline/rect）与 `digitize-report.json`。平台的 `result.json` 按当次契约另行组织。支持像素刻度最小二乘、缺系列自动聚类、缺范围比例降级、JPG 外部命令后备及可选 Pillow Adam7；估读不等于原始记录，不编造遮挡值。查看 [自造示例](examples/README.md)、[标定笔记](references/calibration-notes.md) 与 [提交说明](SUBMISSION.md)。包内不含图片二进制或真实实验样本。
