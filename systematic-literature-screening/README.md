# Systematic Literature Screening

这是一个面向玻尔 AI 产品挑战赛 `challenge-5b90f5e9` 的 Agent Skill 包，用于对**已经提供的**系统性文献题录快照做可追溯的去重、标题/摘要纳排筛选、双人冲突审计和计数闭合。它不联网，不安装依赖，不编造文献或 DOI。

## 目录结构

```text
SKILL.md                         技能入口与工作流
SUBMISSION.md                    挑战提交说明
GITHUB_URL.txt                   目标仓库地址
scripts/screen_audit.py          纯 Python 标准库审计脚本
examples/example-input.json      synthetic 自造夹具
examples/README.md               示例调用和示意输出
references/reason-codes.md       理由码字典
references/protocol-template.md  检索协议模板
tests/test_screen_audit.py       unittest 测试
```

## 快速开始

```bash
python3 scripts/screen_audit.py \
  --input examples/example-input.json \
  --output /tmp/audit.json
```

不传 `--output` 时 JSON 打到 stdout；坏 JSON 或输入结构错误会写 stderr 并返回非零码。

## 测试

```bash
python3 -m unittest discover -s tests -v
```

## 限制

- 只处理本地提供的 JSON 题录快照；不执行数据库、网页或全文检索。
- 关键词是大小写不敏感的文本包含匹配，不做词干、同义词、语义推断或质量评价。
- 去重代表和版本变体仍需研究者确认；缺摘要、未仲裁冲突和未知字段不会被模型补齐。
- 审计闭合表示记录口径完整，不表示召回率、证据质量或最终研究结论已经得到保证。
