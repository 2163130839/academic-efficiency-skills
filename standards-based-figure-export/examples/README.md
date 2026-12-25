# 示例

`fig_example.py` 是本包自造的两条电化学曲线示例，含半透明误差带、数学公式、网格和图例，不代表任何真实实验。

在包根目录执行：

```bash
tmpdir=$(mktemp -d)
python -X utf8 export_artwork.py examples/requirement-a-tiff.json \
  examples/fig_example.py "$tmpdir/a"
python -X utf8 export_artwork.py examples/requirement-b-pdf.json \
  examples/fig_example.py "$tmpdir/b"
python -X utf8 export_artwork.py examples/requirement-c-eps-outline.json \
  examples/fig_example.py "$tmpdir/c"
cat "$tmpdir/a/preflight.json"
cat "$tmpdir/b/preflight.json"
cat "$tmpdir/c/preflight.json"
```

预期示例 A 的 `all_pass` 为 `true`，检查键包含 `format`、`pages`、`width_mm`、`height_mm`、`file_size_mb`、`dpi`、`color_mode`、`compression` 和 `transparency`；示例 B 包含公共键、`fonts`、`min_line_width_pt` 和 `transparency`，若包含位图还会有 `dpi`；示例 C 的 `fonts` 应实测为 `none` 且通过 `outline`，`min_line_width_pt` 和 `transparency` 也应通过。具体数值以当前环境最终文件的 `preflight.json` 为准，不能把预期当成测量值。

三份要求分别覆盖 TIFF RGB+LZW、PDF TrueType embed、EPS outline。不要把导出的二进制结果提交到 examples；测试会使用临时目录生成它们。

