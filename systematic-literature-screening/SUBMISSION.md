# challenge-5b90f5e9：系统性文献检索与纳排筛选

## 好任务

- 把任务边界写进 `SKILL.md`：只处理已提供的题录快照，触发系统性文献检索、纳排筛选、系统综述、PRISMA、去重、双人筛选和冲突仲裁等场景。
- 以协议版本为入口，要求记录数据库、字段、日期、语言、检索式、criterion 和理由码；标准改版时升版本并回溯重判，不覆盖旧判定。
- 把“不能联网、不能补造摘要/DOI、不能声称全局召回、不能伪造人工复核”作为可执行边界，而不是把有限快照包装成真实综述。

## 好作品

- `scripts/screen_audit.py` 是零依赖标准库 CLI：规范化 DOI/标题去重，保留 `duplicate_of`、合并依据、版本变体和 DOI 冲突 warning；排除优先，支持缺摘要人工复核、逐字证据句、日期/语言硬排除。
- 输出同时保留原始候选行和去重代表，给出双人冲突类型、仲裁优先的 `final_decision`、三类别一致率/Cohen's kappa、理由码、不确定项和可重算的审计闭合计数。
- `SKILL.md` 提供六步工作流、标准漂移防护、学术诚信红线和 Harbor 评测运行契约；references 提供理由码字典和协议模板；synthetic 示例覆盖指定边界夹具。
- 测试使用 Python `unittest`，不依赖网络、第三方包或外部服务。

## 好效果

实际执行结果如下，数字来自本次本地运行，不是预估或对比数据：

- `python3 -m unittest discover -s tests -v`：13 个测试全部通过，结果为 `OK`。
- `python3 scripts/screen_audit.py --input examples/example-input.json --output /tmp/example-output.json`：成功生成 JSON。
- 示例审计计数：`input_count=9`、`duplicates_removed=2`、`after_dedup=7`、`included=2`、`excluded=3`、`manual_review=2`、`conflicts=2`、`pending_arbitration=1`、`closure_check=true`。

限制如实声明：没有联网检索、全文获取、人工实际复核或外部召回率基线；示例全是 synthetic 自造数据。脚本使用关键词文本包含规则，不能代替研究者的语义判断、全文筛选、偏倚评价或最终仲裁。
