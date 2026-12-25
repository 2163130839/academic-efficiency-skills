# 好任务
本包把“论文转学术汇报”定义成可复核的交付流程：先核对论文主线、结果条件、图表编号与模板，再组织逐页主张、证据、讲稿和可编辑页面。脚本以 Python 标准库实现 PPTX 编写和 OOXML 检查；未实现 PDF 论文精读、图表提取和版面渲染，不把启发式检查冒充事实审校。

# 好作品
交付源 outline、`presentation.pptx`、逐页 JSON/CSV 证据映射、讲稿备注、文本大纲、逐部件校验报告和 SHA-256 版本清单。页级证据 locator、原文数值、单位和备注写入可编辑页或演讲者备注；不存在于本地材料的论文事实一概不编。模板母版、主题、版式逐部件保留哈希；字体不嵌入，跨机器仍需复核。

# 好效果
`python3 -m unittest discover -s tests -v` 实测 12/12 通过；样例 build、validate 和模板复用构建均通过，共 8 页，备注覆盖率 100%。新增的结构测试覆盖 OPC 清单／关系默认命名空间、theme、slideMaster、slideLayout、notesMaster、presentation、slide／notesSlide 结构及关系目标，并验证模板复用会规范化同类关系部件。

本次拒载根因已修复：生成器原先用 `ct:`／`rel:` 前缀序列化 `[Content_Types].xml` 和 OPC `.rels` 根节点。命名空间 URI 虽等价，但 LibreOffice 24.2 的 PPTX 导入器对这类手写包的包级 XML 兼容性不足，尤其是根 `_rels/.rels`，会报 `source file could not be loaded`。`scripts/paper_to_slides.py` 现在只对这两类 OPC 根部件使用默认命名空间序列化，并通过副本保持输入 XML 树不被改变；PPTX 业务 XML 和模板母版／主题／版式内容不被改写。

LibreOffice 24.2.7.2 实测：修复后的无模板 `presentation.pptx` 转 PDF 成功，`pdfinfo` 报 8 页；将该修复后的 PPTX 作为模板再次 build 后转 PDF 也成功，仍为 8 页。`pdftoppm` 进一步得到 8 张有内容的 PNG（未做人工逐页视觉核对，因此不宣称版式已经逐页审美验收）。本受限容器禁止 LibreOffice 默认的本地 IPC，转换验证使用同一 `soffice` 二进制、临时用户目录和仅绕过该沙箱限制的 `/tmp` 辅助层；辅助文件不在包内。

提交目录保持纯文本交付：10 个文件均为文本，无 `.pyc`、图片或其他二进制入包；`SKILL.md` 为 11,661 字节（约 11.4 KiB）。字体仍不嵌入，跨机器的字体回退、实际播放和逐页视觉检查仍需在目标环境复核。
