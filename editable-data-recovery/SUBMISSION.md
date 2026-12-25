# 好任务

挑战 ID：`challenge-c429b75d`，S05「曲线图片的数据恢复与可编辑重绘」。针对只有 PNG/JPG 历史曲线图、但仍可提供坐标说明的资料整理：输入图片和 meta.json，恢复可辨认的彩色折线、正向竖棒，输出 `data.csv`、真正可编辑的 `figure.svg` 及审计报告。估读不等于原始测量记录；不处理自然照片、工程图纸、双轴、透视图和不可见的数据。价值在于让重绘、改字和复核有可运行的数据基础，而不是给原位图套 SVG 外壳。

# 好作品

`SKILL.md` 定义边界、兼容元数据、执行顺序和 Harbor 运行契约；包根 `digitize.py` 是优先 CLI 入口，`scripts/digitize.py` 实现标准库 PNG 解码、坐标框检测、线性/对数/高度比例及像素最小二乘标定、颜色提取/系列聚类、棒列段分离和 SVG 重绘。调用：`python3 digitize.py <图片> <meta.json> <输出目录>`；安装路径为 `python3 /skills/weekly-skill/digitize.py ...`。示例和合成图均为自造，参考笔记说明误差。评测执行时代理另写 `/app/output/result.json`，保留当次 output_contract 并按 CSV、SVG 和报告的真实状态定 status。

# 好效果

实际运行 `python3 -m unittest discover -s challenge-skills/editable-data-recovery/tests -v`：**51/51 测试通过**。自造线图恢复 200 点并验证 y=2x 误差；自造棒图恢复 2 根，中心 x 为 2、7，顶部 y 为 5、8。新增验证根目录 CLI、线性与 log10 像素标定最小二乘/范围优先级、RGB 字符串/中文色名、缺 series 自动聚类和最多四系列、缺范围 0–1 产物、嵌套 meta、图表类型别名、空提取 partial 产物与零退出。图像回归覆盖 PNG 五种过滤器、五类颜色、8/16 位、透明度、CRC、文件头嗅探；验证 Pillow/Adam7 路由、JPEG 外部转换命令后备与失败清理（JPEG 解码命令以 mock 测试）。验证 CSV 表头及 SVG 可编辑 text/polyline/rect、不含 image。

限制：这些是自造样例本地测试，不是平台分数或真实文献精度承诺。未实测真实 JPG 文件；Pillow/系统命令回退经路由与失败行为测试。Adam7 需要可选 Pillow，缺依赖时明确降级错误；低位深图须转换。交叉/同色曲线会串扰，近似色、黑轴和框内图例会污染；自动颜色聚类的命名和代表色需人工核对。相邻粘连棒会合并，同色棒跨系列身份只是待核假设；自动框检测和全图回退有误差，不填补被遮挡数据。
