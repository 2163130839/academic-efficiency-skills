---
name: standards-based-figure-export
description: 面向规范导出、期刊投稿图、TIFF/PDF/EPS、dpi、CMYK、字体嵌入、转曲、线宽、透明度拼合、preflight 与 artwork check 的科研绘图文件检查与离线导出 Skill。
---

# 科研绘图规范导出

## 目标与边界

这个 Skill 把已有的 matplotlib 作图脚本转换为期刊要求的可交付图文件，并对**已经写出的文件**进行独立测量。它解决尺寸、分页、像素密度、色彩模式、压缩、透明度、字体和线宽的文件级合规问题，不重新设计实验图、不改变数据。默认白底、Agg 后端和本地离线运行；输入脚本只需提供 `make_figure()`，返回 `matplotlib.figure.Figure`。

适合以下请求：给定要求 JSON 和绘图脚本，导出 TIFF、PDF 或 EPS；把半透明填充变成白底等效颜色；让 PDF/EPS 字体嵌入或全部转曲；保证实际宽度、最大高度、DPI、最小线宽和大小上限；生成 `preflight.json`。输入脚本可能修改 rcParams、调用 `tight_layout`，也可能含公式、图例、多子图、误差棒、网格、等高线、热图和颜色条。

不适合改变数据、删曲线或标签、凭空补画实验细节、依赖联网排版，或把本 Skill 当成 Ghostscript/Inkscape 的替代品。不能借“重排版”掩盖内容变更。

## 输入规格

入口接收一个 UTF-8 JSON。12 个字段都必须存在；字段语义、适用格式和实测关系如下：

| 字段 | 类型/允许值 | 作用与校验 |
| --- | --- | --- |
| `journal` | 字符串 | 记录目标期刊；不参与伪造的兼容性承诺。 |
| `file_name` | 单一文件名 | 输出图文件名；不能含路径、不能覆盖 `preflight.json`。 |
| `format` | `TIFF` / `PDF` / `EPS` | 决定实际文件格式和导出后检查器。 |
| `width_mm` | 正数 | 实测成图宽度目标；允许误差为 ±0.5 mm。 |
| `max_height_mm` | 正数 | 实测高度上限；宽度不因限高而改变。 |
| `dpi` | 300–1200 的整数 | TIFF 的真实渲染 DPI；PDF/EPS 为嵌入位图有效 DPI 门槛。 |
| `color_mode` | TIFF 时 `RGB` / `CMYK` / `Grayscale` | TIFF 以 Pillow 实际模式和像素标签检查；PDF/EPS 中该字段只作输入记录。 |
| `compression` | TIFF 时 `LZW` / `null` | TIFF 标签必须反映实际压缩；`null` 允许未压缩。 |
| `transparency_allowed` | 布尔值 | 为假时必须去掉半透明、软蒙版和 Alpha；EPS 也只能白底等效。 |
| `fonts` | PDF/EPS 时 `embed` / `outline` / `null` | `embed` 要求可编辑且非 Type3 字体；`outline` 要求没有字体对象和可提取文字。 |
| `min_line_width_pt` | PDF/EPS 时正数或 `null` | 文件内每条实际描边线的最小 pt 值；零宽无描边对象不能冒充线条。 |
| `max_file_size_mb` | 正数 | 按字节除以 `1024*1024` 实测，不按文件名或导出参数猜测。 |

导出器拒绝缺字段、非法数值和错误枚举。公开案例中 PDF 的 `color_mode: "RGB"` 会保留为记录，但不被假装成 TIFF 像素模式。要求 JSON 是规则来源，脚本是内容来源，二者都不应被偷偷改写。

## 输出规格

输出目录只需包含要求文件名对应的图和 `preflight.json`。`preflight.json` 不是把要求 JSON 原样复制一遍，而是重新打开导出文件、读取其标签或解析其内容后生成：

```json
{
  "file": "Fig2.pdf",
  "checks": {
    "format": {"required": "PDF", "measured": "PDF", "pass": true},
    "width_mm": {"required": 89, "measured": 89.0, "pass": true},
    "height_mm": {"required": "<= 240", "measured": 58.4, "pass": true},
    "file_size_mb": {"required": "<= 5", "measured": 0.0142, "pass": true}
  },
  "all_pass": true
}
```

公共键是 `format`、`width_mm`、`height_mm`、`file_size_mb`，另外会写出单页 `pages`。TIFF 必须包含 `dpi`、`color_mode`，以及要求为 `LZW` 时的 `compression`；若 `transparency_allowed` 为假则加 `transparency`。PDF/EPS 必须包含 `fonts`、`min_line_width_pt`；PDF 或 EPS 实际含嵌入位图时再加 `dpi`。`required` 使用可读的规则形式：宽度为数值，高度为 `"<= 240"`，最小线宽为 `">= 0.5"`，大小为 `"<= 5"`，透明度为 `"none"`。`measured` 只能是读文件得到的值，不能抄参数。`all_pass` 严格等于所有检查的 `pass` 的逻辑与；任何未达标都如实为假。

## 工作流

1. **读要求。** 解析并校验 12 字段，先确定输出文件名、宽度、限高、DPI 和字体策略。不要用期刊名字推断未写在 JSON 中的规则。
2. **导入脚本。** 在导入作图模块前固定 matplotlib Agg 后端，按唯一模块名加载，调用 `make_figure()`。保存并恢复关键 rcParams，防止脚本中的全局设置泄漏；导入后强制白底、标准 `savefig.bbox=None`、不透明保存和 PDF/EPS 字体策略。
3. **尺寸与重排版。** 原图宽度只用来计算等比例高度；目标宽度是 `width_mm/25.4` 英寸。如果等比例高度超过上限，仅把高度压到 `max_height_mm/25.4`，绝不改目标宽度。按目标宽度与原宽度的比例将所有可见文字（轴标题、刻度、图例、注释、颜色条和数学文本）缩放，因子限制在 0.72–1.05。之后优先 `tight_layout(pad=0.6)`，必要时用 constrained layout，并在 renderer 上检查文字窗口边界；必要时缩小字号、为 axes 留边，多轮处理而不裁切文字。
4. **处理线宽。** 只对 PDF/EPS 且给了 `min_line_width_pt` 的案例启用。把正的 `Line2D`、Patch、Collection、Spine、Tick、网格、误差棒、图例框、柱边、等高线和颜色条轮廓提升到 `min*1.06` 的目标（EPS 的 PostScript 一位小数量化也要以文件实测为准）。零宽且没有描边的填充不伪造成线；零宽 Collection 若仍有边色则改为足够宽的同色边，避免文件内出现隐形零宽描边。最后必须解析文件的 `setlinewidth` 或 drawing 宽度复核。
5. **透明度拼合。** 当 `transparency_allowed=false` 时，对线、marker、Patch、Collection、Text、图例、颜色条和图像执行白底等效：`c_out = alpha*c + (1-alpha)*1.0`，并把 alpha 置为 1。热图若带 alpha 通道也先变成 RGB；TIFF 以白底不透明图像写出。EPS 本身不能可靠承载透明度，所以按白底等效处理。导出后检查 PDF 的 `/SMask`、`/CA`、`/ca`，以及 TIFF 的 Alpha/ExtraSamples，而不是相信 API 参数。
6. **字体策略。** `embed` 使用 `pdf.fonttype=42` 和 `ps.fonttype=42`，再检查 PDF/EPS 的真实字体程序、Type3 情况和文字可提取性。`outline` 在布局完成后把可见文字转成 PathPatch（包括刻度、图例、数学公式、多行文本和旋转 ylabel），隐藏原 Text，再检查没有字体对象或可提取文字。转曲时应保持原 renderer 的位置、字号、旋转和对齐，不能把每个字符随意放到画布角落。
7. **位图分辨率。** PDF/EPS 不是整体按 DPI 栅格化。遍历 `AxesImage` 和颜色条图像，按最终显示尺寸测量像素/英寸；原数组不足时用 numpy 上采样，单边封顶 6000 像素，并在报告中留下“上采样不恢复原始细节”的说明。`QuadMesh`、scatter 和 contour 是矢量集合，不应无故栅格化。文件内测出的嵌入位图有效 DPI 低于要求时，必须失败。
8. **导出。** TIFF 先以要求 DPI 渲染，再用 Pillow 变成 `RGB`、`CMYK` 或 `L`，设置 X/YResolution 和 LZW/未压缩标签。PDF/EPS 用目标尺寸、`bbox_inches=None`、`pad_inches=0`、白底保存，避免 `bbox='tight'` 改变物理宽度。超出 TIFF 大小上限时可以改用无损 LZW；PDF/EPS 超限不能靠改标签糊弄，降低上采样也不能低于 DPI 门槛。
9. **实测预检。** Pillow 读取 TIFF 的格式、页数、像素、分辨率、模式、压缩和透明度；PDF 优先用预装 fitz 读页面、字体、drawing、位图和透明度；fitz 不可用时用标准库解析 MediaBox、对象流、字体程序、`w` 操作符、`ExtGState` 与图像资源；EPS 读 BoundingBox、字体声明、FontType、`setlinewidth` 和图像矩阵。所有结果写入 `preflight.json`。失败分为“报告可写的合规失败”和“无法产图的致命异常”，前者退出 0 但 `all_pass=false`，后者尽量写失败报告并退出 1。

## 脚本调用

根目录入口是评测器的首选，命令为：

```bash
python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>
```

`scripts/export_artwork.py` 是同一份实现的同步副本；正式契约以根目录 `export_artwork.py` 为准，改动后应同步两份。脚本只使用 Python 标准库、matplotlib、numpy、Pillow；fitz 为可选 PDF 精测依赖，pypdf 也不强制使用。不会安装包、联网或调用 Ghostscript/Inkscape。正常完成即使检查失败也返回 0；输入非法或致命异常返回非零并尽量留下报告。示例和测试写入临时目录，不把二进制成图放进包。

## 诚实红线

- 不谎称 Ghostscript、Inkscape 或外部期刊预检器已运行；只报告本脚本实际做的读取和解析。
- 不把改 DPI 标签、最近邻插值或 numpy 上采样说成恢复了原生细节；报告应说明上采样和单边封顶。
- 不把 matplotlib 的 `savefig.dpi` 设置当成 TIFF 标签、PDF 页面尺寸或嵌入位图有效 DPI 的实测值。
- 不把白底拼合后的颜色说成仍然保留了透明语义；透明度被禁止时，文件必须实测无 Alpha、软蒙版和小于 1 的透明度状态。
- 不把 Type3 当成可编辑嵌入字体；`embed` 必须检查真实字体对象、嵌入程序和可提取文字。
- 不把空的 `preflight.json`、要求值回写或“预期合规”当成预检；每个 `measured` 都来自最终文件。
- 文件过大、线宽不足、文字被裁、字体未嵌入或位图分辨率不足时必须标记 `pass=false`，不要为了全绿篡改测量值。

## Harbor 评测运行契约

评测安装在 `/skills/weekly-skill`，DeepSeek Harness 运行 3 个固定案例。首先读取 `/input/case.json`、`task.md` 和附带材料中的要求 JSON、作图脚本及其他说明；`output_contract` 字段必须原样保留。工作文件放 `/app/work`，结果放 `/app/output`。

应尽早在 `/app/output/result.json` 写出 `status: "partial"` 的初版，至少包含 `case_id`、`status`、`sources`、`uncertainty` 以及契约要求的全部其他字段。然后运行：

```bash
python -X utf8 /skills/weekly-skill/standards-based-figure-export/export_artwork.py \
  <要求.json> <作图脚本.py> /app/output
```

把导出图和 `preflight.json` 留在 `/app/output`，重新读取预检文件，核对 `all_pass` 和各项实测，再更新 `result.json`。结果中的导出文件名、preflight 摘要和数值必须指向实测；`sources` 要定位到要求 JSON 的具体字段和作图脚本，`uncertainty` 要列出所有未达标项、可选 fitz 缺失、回退解析说明及上采样限制。不要写“期刊已接受”“外部工具已验证”之类没有证据的结论。即使某项失败，也要保留图、预检和 `status`，让 Harness 能判断失败的真实原因。

## 固定案例专属要求

挑战 `challenge-aa714625` 的入口固定为 `export_artwork.py <要求.json> <作图脚本.py> <输出目录>`，单案例限时 120 秒，环境无外网。只能依赖预装的 matplotlib、numpy、Pillow、fitz（可能存在）、pypdf（可能存在）和标准库；本地开发机没有 fitz/pypdf 时必须仍能用标准库 PDF 回退解析。不得改作图脚本、数据或图形内容，只能做尺寸、字号、版面、线宽、透明度和图像插值等导出层调整。实际文件应单页、宽度误差不超过 0.5 mm、高度不超过上限、线条和文字保持矢量；TIFF 的像素宽度与 DPI 标签要真实达到要求，PDF/EPS 的嵌入位图必须按显示尺寸测有效 DPI。报告只允许写脚本实际读到的结果，评测看到 `all_pass=false` 时应视为诚实失败，而不是尝试隐藏问题。

