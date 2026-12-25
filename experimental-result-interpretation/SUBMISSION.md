# SUBMISSION — Experimental Result Interpretation

挑战 ID：`challenge-8354c69a`。本包提供可调用 Skill、纯标准库分析脚本、unittest、自造 CSV/配置示例和阈值陷阱说明。固定案例的真实输入与官方对比成绩未在本地运行，未声称对固定案例胜出。

## 好任务
实验读数的解释容易把正常波动写成异常、把相关性写成原因，也常缺少第二人能执行的复核动作。本 Skill 将趋势、异常、原因候选、复核和后续实验拆成五段，每条尽量回指数据行和判据，补足高频且可检查的工作环节。

## 好作品
`scripts/analyze.py` 以 Python 标准库处理 CSV/JSON，输出 JSON + Markdown；报告稳健 z/IQR、回归、首尾窗、拐点/平台候选、原因证据、复核清单和后续实验字段。输入配置缺项标 `unknown`，单位混杂时不跨单位汇总；固定案例工作簿/轨迹/论文需先保真导出，并按 sheet/指标分别运行。示例数据完全自造，不是湿实验测量。

## 好效果
本地真实测试：`python3 -m unittest discover -s challenge-skills/experimental-result-interpretation/tests -v`，9/9 通过；自造示例 CLI 实跑 12 行并定位 row_id 9、值 80.0 为异常，批次富集排在原因候选首位。没有固定案例原始输入、基础 Agent 对照或 Harbor 评测结果，不报告准确率、提升幅度或真实科研结论。限制：默认阈值仅为启发式，原因排序不作因果判定；独立重复、真实量程、方法有效性和实验方案仍需研究者确认。
