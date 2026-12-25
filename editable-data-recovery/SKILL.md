---
name: editable-data-recovery
description: 用于曲线图数据恢复、图表数字化、digitize、PNG/JPG 曲线提取、可编辑 SVG 重绘、坐标标定和对数轴估读。根据用户提供的图片及 meta.json，以脚本恢复可辨认的折线或竖棒；不把估读当作原始测量记录，不处理自然照片或工程图纸。
---

# 曲线图片的数据恢复与可编辑重绘

## 目标与边界

面向只有位图、没有源数据的历史研究图表，交付可追溯的估读数据和真正可编辑的矢量图。适用于颜色可辨、单一坐标框的折线和正向竖棒，可在同一框中处理不同颜色的两种系列。恢复的是图片中可见形状，不是找回原始测量记录；不得虚构误差棒、被遮挡点、峰值细节或实验精度。

禁止把原位图嵌入 SVG（包括 `<image>`、base64、外链和位图背景），也不把文字轮廓化冒充可编辑。不做自然照片、工程图纸、饼图、透视图、极坐标、双纵轴、堆叠或负向棒。多面板须先明确裁剪和坐标；脚本不执行 OCR，不猜测范围和单位。

## 输入规格与字段兼容

输入是一张 PNG/JPG/JPEG 和 UTF-8 `meta.json`。像素原点左上，x 向右、y 向下；框是绘图区边界，不含标题、图例和轴标签。优先由用户提供框，示例见 [examples/example-meta.json](examples/example-meta.json)。

兼容字段按以下优先级读取；同时给出多种写法时，排在前面的写法生效，运行前应检查冲突：

- 轴对象：`x_axis` / `y_axis`，其次 `axes.x` / `axes.y`，再其次顶层 `x` / `y`。每项必须是对象。
- 范围：像素标定点 `calibration_points` 或带像素坐标的 `ticks`（`{value, pixel}` 或 `{value, x/y}`，至少两点）最高优先，最小二乘拟合像素→数值；对数 y 拟合 `log10(value)`。其次是每轴 `min`、`max`，再由 `range: [lo,hi]` 或 `{min,max}`、再由 `ticks` 的数值补足。普通 `ticks` 可是数值或 `{value,label}`，也接受 `v`、`text`；布尔值、NaN、无穷值不可用。
- 轴名：依次取每轴的 `label`、`name`、`title`；无值时用 x 或 y。名称应含用户给定的单位，不擅自补单位。
- 轴类型：每轴 `type` 优先于 `scale`。x 仅支持 `linear`；y 接受 `linear`、`log`、`log10`、`ratio`、`height_ratio`、`fraction`，后三者统一为高度比例。缺类型默认线性，不把刻度间隔不均匀自行解释成对数轴。
- 坐标框：依次接受 `plot_area`、`bbox`、`axes_box`，内容均为 `{left, right, top, bottom}`。也可同时给出顶层 `x_pixel_range: [a,b]` 与 `y_pixel_range: [c,d]`；脚本排序为左/右、上/下。坐标取最近整数，必须在图内且跨度大于零。
- 系列：`series` 缺失/空时，在坐标框内推断最多四种主导彩色系列（名为 `series_1..`），报告标注自动推断与不确定性；无明显颜色仍输出空表和 SVG。每项接受 `name` 或 `label`、必填 `color`、可选 `type` 或 `chart_type`。系列类型优先于顶层 `chart_type`/`type`；`line_chart` 等同 line，`vertical_bar`、`column`、`bar_chart` 等同 bar；缺省为 line。
- 颜色：`#rrggbb`、`#rgb`、0–255 整数数组 `[r,g,b]`、`rgb(r,g,b)`，常见英文色名或红/蓝/绿/黑/橙/紫/灰色（含带“色”写法）。green 为 `#008000`，亮绿请写 lime 或精确 RGB。
- 顶层 `color_tolerance` 为 RGB 欧氏距离阈值，默认 90，须大于 0 且不超过 RGB 最大距离；`title` 可作重绘标题。未识别字段不参与计算。

范围必须满足 max 大于 min，对数轴还必须均大于零。某轴无有效范围或两点标定时，输出该轴 0–1 图片比例并在报告标记；不能凭图形趋势填范围。meta 最外层可用 `chart`、`figure` 或 `meta` 包裹一层，脚本自动下钻并保留来源路径。

## 输出规格

脚本创建输出目录，并写三个文件，不自动代写平台的 `result.json`：

1. `data.csv`：UTF-8，表头固定为 `series,x,y`，系列按输入顺序、同系列按 x 递增；数值为 6 位有效数字（不是精度声明）。棒图每根棒一行，x 是中心，y 是顶部。
2. `figure.svg`：800×600，白底；轴线、刻度线和图例色块均为矢量。刻度、轴名、标题、图例是 `<text>`；折线是 `<polyline>`，竖棒是 `<rect>`。颜色按 meta 规范化，文字及属性做 XML 转义；断裂曲线分段绘制，不跨缺失列补线。
3. `digitize-report.json`：`calibration` 保存尺寸、像素框、轴范围/类型/来源、单位像素换算量和阈值；`series` 保存名称、颜色、类型、`metadata_path`、点数和段数；另有 `plot_area`、`warnings`、`uncertainty`。框来源为 `meta`、`detected` 或降级的 `full_image`。

CSV 与 SVG 来自同一批脚本点。改元数据须重生成三件文件，不能只改 SVG 标签；零匹配时仍保留表头、坐标轴 SVG、报告和 warnings，状态是 partial，不能补零或因此退出失败。仅缺参数/输入文件不存在时非零退出。

## 六步工作流

1. **先找真文件**：先 `ls -la /input` 并读 `/input/case.json`、任务说明；按真实文件名确认图片和 meta，不猜文件名。
2. **读 meta**：核对单位、范围、像素标定点、对数含义、系列颜色和图表类型；保留原输入及修订记录。
3. **标定**：先拟合有像素的标定刻度，再使用范围；缺范围降级为 0–1。优先用 meta 框；否则检测长轴线，最后才全图并标记不确定性。
4. **分离与提取**：仅在框内按颜色匹配；无系列时从主导非灰非白色自动推断最多四类。折线按连续列跟踪、平滑和采样，不插值缺列；棒图按连续列段估读。
5. **重绘、自查**：从同一批点写 CSV、SVG、报告；检查行数、范围、颜色与可编辑 `text/polyline/rect`，不得有 SVG image。零点保留坐标轴并标记 warnings，不补造数据。

## 脚本调用与运行环境

**优先使用包根入口**；参数依次是图片、元数据、输出目录：

```bash
python3 digitize.py <图片> <meta.json> <输出目录>
python3 /skills/weekly-skill/digitize.py <图片> <meta.json> <输出目录>
```

`scripts/digitize.py` 是等效实现入口。PNG 按文件头识别；JPG/JPEG 先试 Pillow，再依次试可用的 `magick`、`convert`、`ffmpeg`，均不可用时错误会列出转换建议。Adam7 交织 PNG 仅在 Pillow 可用时解码，否则明确报错。

Python 3.9+，普通 PNG 路径不需要第三方包。内置解码器用 zlib 解 IDAT，支持 None/Sub/Up/Average/Paeth 五种过滤、非交织 PNG 的颜色类型 0/2/3/4/6、8/16 位；索引色按 PNG 标准仅支持 8 位。透明度合成到白底，支持调色板和 tRNS。低位深索引/灰度图请先另存为 8 位 RGB PNG；Adam7 交织图由可选 Pillow 解码，否则明确报错。

PNG/JPG 扩展名不可靠，按文件头嗅探实际 PNG/JPEG。超过 1600 万像素先缩小并更新标定。只缺 CLI 参数或输入文件不存在时非零退出；可恢复的格式/meta 错误保留空表、比例 SVG 和错误报告，stdout 为 partial，stderr 说明原因。

## 标定与数值含义

设框为 L/R/T/B，像素点为 px/py：横向比例 `u=(px-L)/(R-L)`，向上高度比例 `v=(B-py)/(B-T)`。

- x 线性：`x=xmin+u*(xmax-xmin)`。
- y 线性：`y=ymin+v*(ymax-ymin)`。
- y 对数：`y=10**(log10(ymin)+v*(log10(ymax)-log10(ymin)))`，不是对 y 直接线性插值。
- y 高度比例：`y=v`；有 max 时 `y=v*max`，框底为零，非零 min 被忽略并报告。该模式与普通 min/max 线性轴不是同一含义。

缺范围时的 0–1 是降级比例；即使请求 log，也不能制造正的上下界。误差复核见 [references/calibration-notes.md](references/calibration-notes.md)。六位有效数字只控制序列化，精度取决于框高度、线宽、抗锯齿和元数据。

## 失败与不确定性处理

先区分输入错误、提取不足和算法限制。格式坏、文件缺、范围非法应停止并说明修复；无匹配时检查颜色、阈值和框，不把未检出写成 y=0。部分系列可保留，但缺失系列须入报告，状态不得宣称全量完成。

同色多根棒按列段保留；多个同色棒系列按从左到右循环对应 series，并在 warnings/uncertainty 写明这是身份假设。相邻无空白会合并，空心/纹理/堆叠/负棒不可靠。

交叉同色曲线会串扰；近似色可能重叠，深色线可能混入黑轴/网格，遮挡/压缩可能断段。连续性跟踪不能保证身份，中位数平滑和抽样会损失窄峰。报告写明系列、区域及影响，不宣称恢复不可见部分；仍无法分离就保留 partial，不反复放宽阈值迎合预期。

## Harbor 评测运行契约

Skill 安装于 `/skills/weekly-skill`。先读 `/input/case.json`、案例 `task.md` 和真实材料，不假定文件名是 example。预算为 **64 请求 / 900 秒 / 16384 tokens**；优先一次脚本、先落盘，再针对性复核。

1. 第一步先运行 `ls -la /input`，确认图片和 meta 的真实文件名；再读 case 与任务。中间文件放 `/app/work`，产物放 `/app/output`。**尽早落盘 partial**：读 case 后先写合法 `/app/output/result.json`，含真实 `case_id`、`status: "partial"`、`sources` 和待办 `uncertainty`；完整保留契约字段。
2. `result.json` 顶层必须含 `case_id`、`status`、`sources`、`uncertainty`，并原样包含 `output_contract` 的全部字段、层级和类型；以本次 case.json 为准，不臆造字段。占位只用契约允许的 null/空容器，未知不填 0。
3. 核实真实文件路径后执行，优先包根入口；安装路径等效：

```bash
python3 /skills/weekly-skill/digitize.py /input/实际图片.png /input/实际meta.json /app/output
```

本地工作目录则用 `python3 digitize.py <图片> <meta.json> <输出目录>`。路径必须替换为刚在 `/input` 确认的文件。运行后检查 `data.csv` 数据行数（总行数必须 `>1`）与 `figure.svg` 是否存在。若只有表头，按报告警告检查原因；将输入 meta 工作副本中不可用/缺失的 series 或坐标范围改为自动颜色推断/0–1 比例后重跑，并记下实际修订与不确定性。若确实没有可见点，保留空表和 SVG，不伪造数据。
4. **数值只来自脚本**：点、数量、标定参数和误差计算须取脚本实际输出；不心算、不从预期答案反推。`sources` 关联图片、meta 字段、报告字段和 CSV 行；`uncertainty` 合并实际缺失、冲突、限制及影响。
5. 每次阶段完成都更新 result；核对 JSON 契约和实际产物后再定稿：有效恢复用 `complete`，零点/自动系列/降级标定/其他警告用 `partial`，有输入文件但无法恢复用 `insufficient_evidence`。仅缺输入文件或参数而无产物用 `failed`。`result.json` 最后按 CSV 行数、SVG、报告与 warnings 的实际状态填写，不能仅因脚本退出码 0 写 complete。

## 固定案例专属要求

挑战 ID 为 `challenge-c429b75d`（S05）。评测时 `data.csv` 和 `figure.svg` 必须直接放在 `/app/output`，不能只留工作目录、嵌入回复或改文件名；报告也放该目录供审计。不要提前提交生成的位图或虚构固定案例的数值。

`result.json` 的 `sources` 要写清实际使用的 meta 字段，如 `axes.y.scale`、`x_axis.range`、`series[0].color`，以及最终 L/R/T/B、范围、有效轴类型、阈值、框来源；具体参数从 `digitize-report.json.calibration` 读取。若字段经修订，指出原值、修改依据和工作区文件，不隐去修订。

`uncertainty` 必须写明估读误差来源：像素量化、线宽/抗锯齿、压缩、框定位、缺范围降级、交叉/遮挡、颜色重叠、平滑抽样及本例实际发生者；风险不等于本例已发生。此文件不替代报告，仍须保留全部 output_contract 字段。

## 最小验收

按 [examples/README.md](examples/README.md) 在临时目录生成自造图并运行；测试只用标准库，不把 PNG 二进制放进 Skill 包。

```bash
python3 -m unittest discover -s challenge-skills/editable-data-recovery/tests -v
```

验收关注数值误差、框检测和 SVG 对象语义，不只检查退出码。修改提取规则后重跑测试；示例和测试不代表对未知真实图的精度保证。
