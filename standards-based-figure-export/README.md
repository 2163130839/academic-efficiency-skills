# standards-based-figure-export

离线科研绘图规范导出 Skill。它读取 12 字段要求 JSON 和提供 `make_figure()` 的 matplotlib 脚本，输出实际尺寸可测的 TIFF/PDF/EPS 与 `preflight.json`。

## 调用

```bash
python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>
```

根目录脚本是评测入口；`scripts/export_artwork.py` 为同步副本。输出目录写入 `file_name` 指定的图和 `preflight.json`，不会写入本包的 examples 或 tests 目录。

## 依赖

- 必需：Python 3、matplotlib、numpy、Pillow。
- 可选：fitz（PyMuPDF）用于 PDF 精确量测；没有它时使用脚本内置标准库回退解析。pypdf 不要求存在。
- 不联网、不安装包、不依赖 Ghostscript 或 Inkscape；后端固定为 matplotlib Agg。

## 限制

导出器不改变数据与科学内容，只进行尺寸/版式、线宽、透明度白底拼合、字体嵌入或转曲、位图上采样和文件预检。上采样不会恢复原生细节；复杂 PDF/EPS 的标准库回退解析是保守估算，fitz 存在时优先使用。任何超大小、裁切、字体、透明度或 DPI 失败都会在 `preflight.json` 如实写 `pass: false`。

