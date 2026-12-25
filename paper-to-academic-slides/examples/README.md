# 虚构样例与运行方法

`outline-example.json` **全部为自造的虚构电池循环寿命研究**，不存在所述论文、作者、期刊、图表、数值、检验和定位。文中的百分比、循环次数等皆为**示例数据**，禁止当作真实科研结果引用或拿来证明论文主张。

在仓库根目录运行：

```sh
python3 scripts/paper_to_slides.py build --outline examples/outline-example.json --out-dir /tmp/paper-slides-example
python3 scripts/paper_to_slides.py validate --pptx /tmp/paper-slides-example/presentation.pptx --outline examples/outline-example.json
```

脚本没有运行时第三方依赖，不会联网或调用 LibreOffice。输出 `presentation.pptx` 是**文本框 + 页脚 + speaker notes 的可编辑示例**，不嵌入任何图表图片；实际项目需要自行对源论文逐图核对后换掉全部虚构数据。LibreOffice 转 PDF 仅作为外部人工验证，不属于脚本运行要求。
