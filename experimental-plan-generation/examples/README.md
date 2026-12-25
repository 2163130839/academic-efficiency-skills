# Synthetic 示例：虚拟光学台架

本目录只演示输入格式与校验行为。`example-plan.json` 顶层为 `synthetic: true`，目标、假设、设备型号、物料、参数来源及价格全部是人为构造的虚拟案例，不代表真实实验规程、厂商规格、预实验数据、报价或批准。来源字段中的“预实验/设备手册”带有明确 synthetic 注释，不可作为真实证据引用。

## 通过态调用

在技能根目录执行：

```bash
export PYTHONDONTWRITEBYTECODE=1
python3 scripts/plan_check.py --input examples/example-plan.json
```

以下是该示例运行结果的关键字段摘录，不是另一份完整报告，也不是实测实验结果：

```json
{
  "completeness": {"score": 1.0},
  "violations": [],
  "warnings": [],
  "schedule": {
    "order": ["s1", "s2", "s3", "s4"],
    "critical_path_min": 110,
    "serial_total_min": 140,
    "within_time": true
  },
  "budget_check": {
    "total_known_cost": 320,
    "is_lower_bound": false,
    "within_budget": true,
    "unknown_cost_items": []
  }
}
```

完整 JSON 另有六要素明细、6 行 `design_table`、4 类人工确认项与 `uncertainty`。4 个步骤有分叉与汇合；`s2` 和 `s3` 在声明依赖下可并行。预算币种是案例的 CNY。样本量只是输入约束：组合表不自动分配参考对照槽位或推导重复次数，也没有功效保证。两处“代表性”参数不是对全部因素水平的自动范围证明，所有水平仍需逐项确认。

## 故意越界演示（只改副本）

以下命令会在当前目录生成两份可删除的示例产物，不修改随包示例。它把 `s1` 的环境温度改为 31，演示超出 allowed、但仍在设备量程内的情形。

```bash
python3 - <<'PY'
import json
from pathlib import Path

plan = json.loads(Path("examples/example-plan.json").read_text(encoding="utf-8"))
plan["steps"][0]["parameters"][0]["value"] = 31
Path("example-out-of-range.json").write_text(
    json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
PY
python3 scripts/plan_check.py --input example-out-of-range.json --output example-violation-report.json
```

示意输出会包含以下 violation；其他字段仍由脚本真实计算，不能用这段摘录代替运行：

```json
{
  "code": "parameter_out_of_allowed_range",
  "step_id": "s1",
  "parameter": "环境温度",
  "value": 31,
  "allowed": [20, 30],
  "unit": "degC"
}
```

若再将设备量程上限改为 24，则同时出现 `parameter_out_of_equipment_range`。若删除 `allowed`，对应参数记作 `unverified`，不会伪造一次通过。若删除第一步材料的 `unit_price`，已知小计变为 200、`is_lower_bound` 为 true、`within_budget` 为 `unknown`；预算下限不是最终报价。以上行为均有单元测试，实际使用请执行对应输入再引用报告。
