# 好任务

本包提供根目录 `export_artwork.py` 和同步的 `scripts/export_artwork.py`，入口符合 `python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>`。要求 JSON 校验、Agg 导入、固定尺寸、限高重排、白底透明度拼合、PDF/EPS 字体策略、位图有效 DPI 和文件级 `preflight.json` 都在同一实现中完成。

# 好作品

- `SKILL.md` 含输入 12 字段表、输出键表、工作流、诚实红线、Harbor 契约和固定案例约束。
- `README.md`、`references/preflight-checklist.md`、`examples/README.md` 和三个自造示例要求文件齐全。
- `tests/test_export_artwork.py` 使用系统临时目录真实调用脚本，覆盖 TIFF RGB/CMYK/Grayscale、PDF/EPS embed/outline、热图颜色条、透明度、细线、尺寸、失败报告和预检结构。
- 运行 `/home/hatch/.codex/skills/.system/skill-creator/scripts/quick_validate.py .` 的结果为 `Skill is valid!`。

# 好效果

实际运行 `python3 -m unittest discover -s tests -v`：`Ran 20 tests`，结果 `OK`。本地环境没有 fitz/pypdf，因此 PDF/EPS 数字来自脚本的标准库回退解析；TIFF 来自 Pillow 标签实测。

三份示例实际运行结果：

- 示例 A `Figure2.tif`：`all_pass=true`；85.01 mm × 55.80 mm，600 dpi，RGB，LZW，0.1206 MB，单页，无透明度。
- 示例 B `Fig2.pdf`：`all_pass=true`；89.00 mm × 58.41 mm，TrueType embedded，最小描边 0.530 pt，0.0134 MB，单页，无透明度。
- 示例 C `Fig2-outline.eps`：`all_pass=true`；89.00 mm × 58.41 mm，字体 `none`，最小描边 0.500 pt，0.0654 MB，单页，无透明度。

已知限制：标准库 PDF 回退解析对复杂 Form XObject、剪切变换和非标准 PDF 的位图 DPI 是保守估算；存在 fitz 的评测环境会优先走 fitz 精测。numpy 上采样只满足显示像素密度，不恢复原始细节。EPS 的 PostScript 字体嵌入检测按实际字体程序标志判断，不把兼容性代码冒充为使用字体。未运行 Ghostscript、Inkscape 或外部期刊预检器。

