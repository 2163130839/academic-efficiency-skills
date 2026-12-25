# 实验方案生成与完善

面向玻尔 AI 产品挑战赛 `challenge-cf1995b5`（Generating and Refining Experimental Plans）的离线 Agent Skill。将需求整理为可检验假设、变量、对照和可追溯步骤，再用零依赖脚本检查完整性、量程、依赖排期、材料预算及全因子组合。不替代专家、安全或伦理审查。

## 目录

```text
experimental-plan-generation/
├── SKILL.md
├── SUBMISSION.md
├── README.md
├── GITHUB_URL.txt
├── scripts/plan_check.py
├── examples/example-plan.json
├── examples/README.md
├── references/control-checklist.md
├── references/risk-register-template.md
└── tests/test_plan_check.py
```

## 快速开始

在本目录执行，需 Python 3.9+；无需联网或安装任何包。

```bash
export PYTHONDONTWRITEBYTECODE=1
python3 scripts/plan_check.py --input examples/example-plan.json
python3 scripts/plan_check.py --input examples/example-plan.json --output report.json
```

第二条调用会在当前目录生成用户报告，不属于提交包的十个文件。输入结构见 `examples/example-plan.json`，字段与输出语义见 `SKILL.md`。Agent 从 `SKILL.md` 的触发条件和工作流开始；按需读取两个参考文件。示例全部是 synthetic，不是实际实验建议。

## 测试

```bash
export PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s tests -v
```

测试使用标准库 `unittest`，临时文件仅写在当前技能目录并自动清理。保留环境变量可避免产生非文本字节码文件。

## 限制

- `completeness.score` 衡量证据字段覆盖，不证明科学有效、统计功效或安全合规；满分仍有人工确认项。
- 未知值为 `unknown`，不补造设备型号、参数来源、价格、汇率或结果。预算仅汇总已声明材料，未知费用使已知小计成为下限。
- 排期按声明依赖允许并行，未解设备/人员资源冲突；时间判定比较关键路径，串行超限另作警告。缺时长或依赖则关键路径为 `unknown`。
- 只按完全相同单位字符串交叉核对同一步骤设备量程，不隐式换算；参数来源真实性由人工复核。全因子表最多返回 512 行，不自动生成重复、随机化或样本量论证。
- CLI 返回 0 表示报告成功生成，不表示没有 violation；结构错误、依赖环或读写失败返回 2 并写入 stderr。
- 官方 Harbor/DeepSeek 评测未在此离线环境运行；`SUBMISSION.md` 仅记录本地真实验证。
