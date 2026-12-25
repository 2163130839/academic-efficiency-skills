# Preflight 检查清单

| 项目 | 实测方法 | 常见退稿原因 |
| --- | --- | --- |
| 格式/单页 | TIFF 用 Pillow `format`/`n_frames`；PDF/EPS 读 magic 和页面/BoundingBox | 扩展名是 `.pdf`，内容却是 EPS；PDF 多页。 |
| 宽度/高度 | TIFF 用像素 ÷ 实测 DPI × 25.4；PDF/EPS 用 MediaBox/BoundingBox pt 换算 | `bbox='tight'` 偷改物理宽度；限高时连宽度一起缩小。 |
| TIFF DPI | 读 XResolution/YResolution 标签，并核对像素宽度 | 只改标签不重渲染，像素数不足；X/Y 标签不一致。 |
| TIFF 色彩/压缩 | Pillow 模式 `RGB`/`CMYK`/`L` 和 tag 259 | RGB 冒充 CMYK；带 Alpha；要求 LZW 却写成无压缩。 |
| 透明度 | TIFF 检查 Alpha/ExtraSamples；PDF 检查 `/SMask`、`/CA`、`/ca`；EPS 必须白底 | `fill_between(alpha=...)` 原样写入；软蒙版遗留；仅把背景变白。 |
| 字体嵌入 | PDF 检查 FontFile、Type3、可提取文字；EPS 检查 FontType/字体程序 | PDF 使用 Type3；字体未嵌入；把“看起来像路径”当转曲。 |
| 字体转曲 | 检查没有字体对象，且 fitz/流解析没有可提取文字 | 只转了标题，漏掉刻度、图例、颜色条或数学公式。 |
| 线宽 | PDF drawing/内容流 `w`；EPS `setlinewidth`；取所有描边的最小正值 | 网格、刻度、误差棒、柱边、等高线仍是 0.3 pt；API 参数大但文件被后处理量化。 |
| 位图 DPI | 以嵌入图像像素与其页面显示尺寸计算有效 DPI | 只调 `savefig(dpi=...)`；imshow 被放大后实际分辨率不足。 |
| 文件大小 | 字节数除以 1048576 | 只看压缩前估计；超上限仍报告合规。 |
| 文字边界 | renderer `get_window_extent` 与 Figure bbox 比较，含刻度/图例/旋转 ylabel | `tight_layout` 后保存 tight bbox；负号、单位、图例被裁。 |

## 失败处理

`preflight.json` 的 `measured` 必须来自最终文件。任何未达到门槛的项目写 `pass: false`，并令 `all_pass` 与所有 `pass` 一致。上采样只能满足有效像素密度，不能声称恢复原始细节；没有 fitz 时应说明使用标准库回退，不能伪造精确外部工具结果。

