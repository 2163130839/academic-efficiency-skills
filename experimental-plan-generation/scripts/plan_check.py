"""Validate experimental planning evidence without inventing missing facts."""

import argparse
from decimal import Decimal
from graphlib import CycleError, TopologicalSorter
import itertools
import json
import math
from pathlib import Path
import sys


UNKNOWN = "unknown"
MAX_DESIGN_ROWS = 512
ROLES = {"independent", "dependent", "controlled", "confounder"}
CONTROL_TYPES = {"blank", "positive", "negative", "dose_gradient", "vehicle", "sham"}
ELEMENTS = {
    "hypothesis_and_variables": "expert",
    "controls": "expert",
    "equipment_and_materials": "equipment_availability",
    "time_and_cost": "equipment_availability",
    "parameter_ranges": "expert",
    "risks_and_exceptions": "safety",
}


class PlanError(ValueError):
    """An input cannot be interpreted as an experimental plan."""


def known_text(value):
    return isinstance(value, str) and bool(value.strip()) and value.strip().lower() != UNKNOWN


def missing(value):
    return value is None or isinstance(value, str) and not known_text(value)


def value_or_unknown(value):
    return UNKNOWN if missing(value) else value


def numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and (
        not isinstance(value, float) or math.isfinite(value)
    )


def interval_known(value):
    return isinstance(value, list) and len(value) == 2 and all(numeric(bound) for bound in value)


def as_decimal(value):
    return Decimal(str(value))


def json_number(value):
    if value == value.to_integral_value():
        return int(value)
    converted = float(value)
    if not math.isfinite(converted):
        raise PlanError("计算结果超出 JSON 有限数值范围")
    return converted


def list_field(record, field, path):
    value = record.get(field, [])
    if not isinstance(value, list):
        raise PlanError(f"{path} 必须是列表")
    return value


def object_items(items, path):
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise PlanError(f"{path}[{index}] 必须是对象")


def text_fields(record, fields, path):
    for field in fields:
        value = record.get(field)
        if value is not None and not isinstance(value, str):
            raise PlanError(f"{path}.{field} 必须是字符串或 null")


def number_field(record, field, path, nonnegative=False):
    value = record.get(field)
    if missing(value):
        return
    if not numeric(value):
        raise PlanError(f"{path}.{field} 必须是有限数值或 unknown")
    if nonnegative and value < 0:
        raise PlanError(f"{path}.{field} 不得小于 0")


def range_field(record, field, path):
    value = record.get(field)
    if missing(value):
        return
    if not isinstance(value, list) or len(value) != 2:
        raise PlanError(f"{path}.{field} 必须是 [min, max] 或 unknown")
    for bound in value:
        if not missing(bound) and not numeric(bound):
            raise PlanError(f"{path}.{field} 的边界必须是有限数值或 unknown")
    if interval_known(value) and value[0] > value[1]:
        raise PlanError(f"{path}.{field} 的 min 不得大于 max")


def validate_structure(plan):
    if not isinstance(plan, dict):
        raise PlanError("输入根节点必须是 JSON 对象")
    text_fields(plan, ("objective", "hypothesis"), "plan")
    for field in ("variables", "controls", "steps", "risks", "factors"):
        object_items(list_field(plan, field, field), field)
    for index, variable in enumerate(plan.get("variables", [])):
        path = f"variables[{index}]"
        text_fields(variable, ("name", "role", "operational_definition", "measurement", "unit"), path)
        if known_text(variable.get("role")) and variable["role"] not in ROLES:
            raise PlanError(f"{path}.role 不受支持: {variable['role']}")
        range_field(variable, "range", path)
    for index, control in enumerate(plan.get("controls", [])):
        path = f"controls[{index}]"
        text_fields(control, ("type", "description", "excludes"), path)
        if known_text(control.get("type")) and control["type"] not in CONTROL_TYPES:
            raise PlanError(f"{path}.type 不受支持: {control['type']}")
    identifiers = set()
    for index, step in enumerate(plan.get("steps", [])):
        path = f"steps[{index}]"
        text_fields(step, ("id", "name"), path)
        identifier = step.get("id")
        if not known_text(identifier) or identifier in identifiers:
            raise PlanError(f"{path}.id 必须非空且唯一")
        identifiers.add(identifier)
        dependencies = list_field(step, "depends_on", f"{path}.depends_on")
        if any(not known_text(dependency) for dependency in dependencies):
            raise PlanError(f"{path}.depends_on 的成员必须是非空步骤 id")
        if len(dependencies) != len(set(dependencies)):
            raise PlanError(f"{path}.depends_on 不得重复引用")
        number_field(step, "duration_min", path, nonnegative=True)
        for field in ("equipment", "materials", "parameters"):
            object_items(list_field(step, field, f"{path}.{field}"), f"{path}.{field}")
        for equipment_index, equipment in enumerate(step.get("equipment", [])):
            equipment_path = f"{path}.equipment[{equipment_index}]"
            text_fields(equipment, ("name", "model", "unit"), equipment_path)
            range_field(equipment, "range", equipment_path)
        for material_index, material in enumerate(step.get("materials", [])):
            material_path = f"{path}.materials[{material_index}]"
            text_fields(material, ("name", "spec", "currency"), material_path)
            for field in ("quantity", "unit_price"):
                number_field(material, field, material_path, nonnegative=True)
        for parameter_index, parameter in enumerate(step.get("parameters", [])):
            parameter_path = f"{path}.parameters[{parameter_index}]"
            text_fields(parameter, ("name", "unit", "source"), parameter_path)
            number_field(parameter, "value", parameter_path)
            range_field(parameter, "allowed", parameter_path)
    for index, step in enumerate(plan.get("steps", [])):
        for dependency in step.get("depends_on", []):
            if dependency not in identifiers:
                raise PlanError(f"steps[{index}].depends_on 引用不存在的 id: {dependency}")
    constraints = plan.get("constraints", {})
    if not isinstance(constraints, dict):
        raise PlanError("constraints 必须是对象")
    text_fields(constraints, ("currency",), "constraints")
    for field in ("total_time_min", "budget", "sample_size"):
        number_field(constraints, field, "constraints", nonnegative=True)
    sample_size = constraints.get("sample_size")
    if not missing(sample_size) and (not isinstance(sample_size, int) or sample_size < 1):
        raise PlanError("constraints.sample_size 必须是正整数或 unknown")
    for index, risk in enumerate(plan.get("risks", [])):
        text_fields(risk, ("mode", "detection", "stop_point", "fallback"), f"risks[{index}]")
    factor_names = set()
    for index, factor in enumerate(plan.get("factors", [])):
        path = f"factors[{index}]"
        name = factor.get("name")
        if not known_text(name) or name in factor_names:
            raise PlanError(f"{path}.name 必须非空且唯一")
        factor_names.add(name)
        levels = list_field(factor, "levels", f"{path}.levels")
        for level in levels:
            if not (known_text(level) or numeric(level)):
                raise PlanError(f"{path}.levels 仅接受已知字符串或有限数值")
        if len(levels) != len(set(levels)):
            raise PlanError(f"{path}.levels 不得包含重复水平")


class Evidence:
    def __init__(self):
        self.elements = {name: {"present": [], "missing": []} for name in ELEMENTS}
        self.confirmations = [
            {"category": "expert", "path": "hypothesis", "reason": "确认假设可检验性、设计适用性与样本量依据"},
            {"category": "safety", "path": "risks", "reason": "由安全负责人确认危害、处置权限与止损条件"},
            {"category": "ethics", "path": "objective", "reason": "确认伦理审查是否适用；本报告不构成批准"},
            {"category": "equipment_availability", "path": "steps", "reason": "确认设备可用性、校准、占用与价格来源"},
        ]

    def confirm(self, category, path, reason):
        item = {"category": category, "path": path, "reason": reason}
        if item not in self.confirmations:
            self.confirmations.append(item)

    def check(self, element, path, condition):
        self.elements[element]["present" if condition else "missing"].append(path)
        if not condition:
            self.confirm(ELEMENTS[element], path, "缺失或 unknown；必须补充有来源的证据")

    def finish(self):
        scores = []
        for element in self.elements.values():
            total = len(element["present"]) + len(element["missing"])
            score = len(element["present"]) / total
            scores.append(score)
            element["status"] = "missing" if element["missing"] else "present"
            element["score"] = round(score, 6)
        return {"score": round(sum(scores) / len(scores), 6), "elements": self.elements}


def completeness(plan, evidence):
    element = "hypothesis_and_variables"
    for field in ("objective", "hypothesis"):
        evidence.check(element, field, known_text(plan.get(field)))
    variables = plan.get("variables", [])
    evidence.check(element, "variables", bool(variables))
    for role in ("independent", "dependent"):
        evidence.check(element, f"variables.role={role}", any(item.get("role") == role for item in variables))
    for index, variable in enumerate(variables):
        for field in ("name", "role", "operational_definition", "measurement", "unit", "range"):
            value = variable.get(field)
            condition = interval_known(value) if field == "range" else known_text(value)
            evidence.check(element, f"variables[{index}].{field}", condition)
    controls = plan.get("controls", [])
    evidence.check("controls", "controls", bool(controls))
    for index, control in enumerate(controls):
        for field in ("type", "description", "excludes"):
            evidence.check("controls", f"controls[{index}].{field}", known_text(control.get(field)))
    steps = plan.get("steps", [])
    for element in ("equipment_and_materials", "time_and_cost", "parameter_ranges"):
        evidence.check(element, "steps", bool(steps))
    for index, step in enumerate(steps):
        path = f"steps[{index}]"
        evidence.check("equipment_and_materials", f"{path}.name", known_text(step.get("name")))
        for field, fields in (
            ("equipment", ("name", "model", "range", "unit")),
            ("materials", ("name", "spec", "quantity", "unit_price", "currency")),
            ("parameters", ("name", "value", "unit", "allowed", "source")),
        ):
            element = "parameter_ranges" if field == "parameters" else "equipment_and_materials"
            items = step.get(field, [])
            evidence.check(element, f"{path}.{field}", bool(items))
            for item_index, item in enumerate(items):
                for subfield in fields:
                    value = item.get(subfield)
                    if subfield in ("range", "allowed"):
                        condition = interval_known(value)
                    elif subfield in ("value", "quantity", "unit_price"):
                        condition = numeric(value)
                    else:
                        condition = known_text(value)
                    evidence.check(element, f"{path}.{field}[{item_index}].{subfield}", condition)
                if field == "materials":
                    for subfield in ("quantity", "unit_price", "currency"):
                        value = item.get(subfield)
                        condition = known_text(value) if subfield == "currency" else numeric(value)
                        evidence.check("time_and_cost", f"{path}.materials[{item_index}].{subfield}", condition)
        evidence.check("time_and_cost", f"{path}.duration_min", numeric(step.get("duration_min")))
        evidence.check("time_and_cost", f"{path}.depends_on", "depends_on" in step)
    constraints = plan.get("constraints", {})
    for field in ("total_time_min", "budget", "currency", "sample_size"):
        value = constraints.get(field)
        condition = known_text(value) if field == "currency" else numeric(value)
        evidence.check("time_and_cost", f"constraints.{field}", condition)
    risks = plan.get("risks", [])
    evidence.check("risks_and_exceptions", "risks", bool(risks))
    for index, risk in enumerate(risks):
        for field in ("mode", "detection", "stop_point", "fallback"):
            evidence.check("risks_and_exceptions", f"risks[{index}].{field}", known_text(risk.get(field)))


def check_parameters(plan, violations, warnings, uncertainty):
    for step_index, step in enumerate(plan.get("steps", [])):
        for parameter_index, parameter in enumerate(step.get("parameters", [])):
            path = f"steps[{step_index}].parameters[{parameter_index}]"
            value = value_or_unknown(parameter.get("value"))
            allowed = value_or_unknown(parameter.get("allowed"))
            unit = value_or_unknown(parameter.get("unit"))
            source = value_or_unknown(parameter.get("source"))
            context = {"step_id": step["id"], "parameter": value_or_unknown(parameter.get("name")), "value": value, "unit": unit, "source": source}
            unverified_reasons = []
            if not numeric(value) or not interval_known(allowed) or not known_text(unit):
                unverified_reasons.append("value_allowed_or_unit_unknown")
                uncertainty.append(f"{path}: value、allowed 或 unit 未知，参数未验证。")
            elif not allowed[0] <= value <= allowed[1]:
                violations.append({"code": "parameter_out_of_allowed_range", "allowed": allowed, **context})
            if not known_text(parameter.get("source")):
                unverified_reasons.append("source_unknown")
                uncertainty.append(f"{path}.source: unknown，区间即使匹配也不代表来源获确认。")
            if unverified_reasons:
                warnings.append({"code": "unverified_parameter", "status": "unverified", "path": path, "allowed": allowed, "reasons": unverified_reasons, **context})
            equipment_verified = False
            for equipment in step.get("equipment", []):
                if not known_text(unit) or equipment.get("unit") != unit:
                    continue
                if not numeric(value) or not interval_known(equipment.get("range")):
                    continue
                equipment_verified = True
                lower, upper = equipment["range"]
                if not lower <= value <= upper:
                    violations.append({"code": "parameter_out_of_equipment_range", "equipment": equipment.get("name", UNKNOWN), "equipment_range": equipment["range"], **context})
            if not equipment_verified:
                uncertainty.append(f"{path}: 没有可核对的同单位设备量程；不进行隐式单位换算。")


def check_schedule(plan, violations, warnings, uncertainty):
    steps = plan.get("steps", [])
    graph = {step["id"]: step.get("depends_on", []) for step in steps}
    try:
        order = list(TopologicalSorter(graph).static_order())
    except CycleError as error:
        raise PlanError("depends_on 存在环，环成员: " + " -> ".join(error.args[1])) from error
    schedule = {"order": order, "critical_path_min": UNKNOWN, "serial_total_min": UNKNOWN, "within_time": UNKNOWN}
    durations_known = bool(steps) and all(numeric(step.get("duration_min")) for step in steps)
    dependencies_known = all("depends_on" in step for step in steps)
    if durations_known:
        durations = {step["id"]: as_decimal(step["duration_min"]) for step in steps}
        schedule["serial_total_min"] = json_number(sum(durations.values(), Decimal(0)))
        if dependencies_known:
            finish_times = {}
            for identifier in order:
                start = max((finish_times[parent] for parent in graph[identifier]), default=Decimal(0))
                finish_times[identifier] = start + durations[identifier]
            schedule["critical_path_min"] = json_number(max(finish_times.values()))
    if not durations_known or not dependencies_known:
        uncertainty.append("schedule: 步骤、duration_min 或依赖声明缺失；不将未知时长或依赖当作 0。")
    limit = plan.get("constraints", {}).get("total_time_min")
    critical = schedule["critical_path_min"]
    serial = schedule["serial_total_min"]
    if numeric(limit) and numeric(critical):
        schedule["within_time"] = critical <= limit
        if critical > limit:
            violations.append({"code": "time_limit_exceeded", "critical_path_min": critical, "limit_min": limit, "over_by_min": json_number(as_decimal(critical) - as_decimal(limit))})
    else:
        uncertainty.append("schedule.within_time: unknown，缺少可核算的关键路径或时间上限。")
    if numeric(limit) and numeric(serial) and serial > limit:
        warnings.append({"code": "serial_time_exceeded", "serial_total_min": serial, "limit_min": limit, "over_by_min": json_number(as_decimal(serial) - as_decimal(limit)), "message": "串行安排超限；关键路径可行不代表资源排班已获确认。"})
    if len(steps) > 1:
        uncertainty.append("schedule: 关键路径仅按已声明依赖、允许并行计算，未优化共享设备、人员、工作日及等待窗口。")
    return schedule


def check_budget(plan, violations, warnings, uncertainty):
    constraints = plan.get("constraints", {})
    currency = constraints.get("currency")
    total = Decimal(0)
    unknown_items = []
    material_count = 0
    for step_index, step in enumerate(plan.get("steps", [])):
        for material_index, material in enumerate(step.get("materials", [])):
            material_count += 1
            path = f"steps[{step_index}].materials[{material_index}]"
            reasons = []
            for field in ("quantity", "unit_price"):
                if not numeric(material.get(field)):
                    reasons.append(f"{field}=unknown")
            if not known_text(currency) or not known_text(material.get("currency")):
                reasons.append("currency=unknown")
            elif material["currency"] != currency:
                reasons.append("currency_mismatch")
                warnings.append({"code": "currency_mismatch", "path": path, "currency": material["currency"], "budget_currency": currency, "message": "未提供汇率，不混加币种。"})
            if reasons:
                unknown_items.append({"path": path, "step_id": step["id"], "name": value_or_unknown(material.get("name")), "unit_price": value_or_unknown(material.get("unit_price")), "reasons": reasons})
            else:
                total += as_decimal(material["quantity"]) * as_decimal(material["unit_price"])
    material_declarations_known = bool(plan.get("steps")) and all("materials" in step for step in plan["steps"])
    lower_bound = bool(unknown_items) or not material_declarations_known
    known_cost = json_number(total) if material_count or material_declarations_known else UNKNOWN
    within_budget = UNKNOWN
    limit = constraints.get("budget")
    if numeric(limit) and numeric(known_cost) and known_text(currency):
        if total > as_decimal(limit):
            within_budget = False
            violations.append({"code": "budget_exceeded", "total_known_cost": known_cost, "budget": limit, "currency": currency, "over_by": json_number(total - as_decimal(limit))})
        elif not lower_bound:
            within_budget = True
    if lower_bound:
        uncertainty.append("budget_check: 总价仅为已知材料费用下限，未知数量、价格或币种未按 0 填补。")
    if within_budget == UNKNOWN:
        uncertainty.append("budget_check.within_budget: unknown，证据不足以证明未超支。")
    uncertainty.append("budget_check: 仅汇总逐步骤声明的材料，不含未声明人工、设备、税费及运输；重复列项会重复计费。")
    return {"total_known_cost": known_cost, "is_lower_bound": lower_bound, "within_budget": within_budget, "unknown_cost_items": unknown_items}


def make_design(plan, warnings, uncertainty):
    factors = plan.get("factors", [])
    if not factors:
        uncertainty.append("design_table: 未提供 factors，设计表为空，未推断因素或水平。")
        return []
    if any(not factor.get("levels") for factor in factors):
        uncertainty.append("design_table: 至少一个因素的 levels 缺失或为空，无法生成设计表。")
        return []
    count = math.prod(len(factor["levels"]) for factor in factors)
    if count > MAX_DESIGN_ROWS:
        uncertainty.append(f"design_table: 全因子共有 {count} 个组合，超出上限 {MAX_DESIGN_ROWS}，仅返回前 {MAX_DESIGN_ROWS} 行；截断不是有效缩减设计。")
        warnings.append({"code": "design_truncated", "total_combinations": count, "returned_combinations": MAX_DESIGN_ROWS})
    uncertainty.append("design_table: 仅为组合枚举，不自动增加对照、重复、随机化或区组，不构成样本量与功效证明。")
    combinations = itertools.product(*(factor["levels"] for factor in factors))
    return [dict(zip((factor["name"] for factor in factors), combination)) for combination in itertools.islice(combinations, MAX_DESIGN_ROWS)]


def check_plan(plan):
    validate_structure(plan)
    evidence = Evidence()
    completeness(plan, evidence)
    violations = []
    warnings = []
    uncertainty = []
    controls = plan.get("controls", [])
    control_types = {control.get("type") for control in controls}
    absent = sorted({"positive", "negative"} - control_types)
    if not controls:
        warnings.append({"code": "missing_controls", "message": "未声明对照组。"})
    if absent:
        warnings.append({"code": "missing_reference_controls", "missing_types": absent, "message": "请确认阳性/阴性对照适用性；blank 不自动替代二者。"})
        evidence.confirm("expert", "controls", "确认缺少的参考对照是否适用，记录不采用的理由")
    check_parameters(plan, violations, warnings, uncertainty)
    schedule = check_schedule(plan, violations, warnings, uncertainty)
    budget = check_budget(plan, violations, warnings, uncertainty)
    design_table = make_design(plan, warnings, uncertainty)
    for violation in violations:
        evidence.confirm("expert", violation.get("step_id", "constraints"), f"处理校验违规: {violation['code']}")
    for item in budget["unknown_cost_items"]:
        evidence.confirm("equipment_availability", item["path"], "补充费用证据或可追溯汇率；不得假定未知费用为零")
    for index, factor in enumerate(plan.get("factors", [])):
        if not factor.get("levels"):
            evidence.confirm("expert", f"factors[{index}].levels", "补充因素水平后重新生成设计表")
    if any(warning["code"] == "design_truncated" for warning in warnings):
        evidence.confirm("expert", "factors", "组合表已截断；须审批缩减设计或分批策略，不能直接执行前 512 行")
    uncertainty.extend(f"{name}: 缺失或 unknown: {', '.join(element['missing'])}" for name, element in evidence.elements.items() if element["missing"])
    return {
        "objective": plan.get("objective", UNKNOWN),
        "hypothesis": plan.get("hypothesis", UNKNOWN),
        "completeness": evidence.finish(),
        "violations": violations,
        "warnings": warnings,
        "schedule": schedule,
        "budget_check": budget,
        "design_table": design_table,
        "confirmation_items": evidence.confirmations,
        "uncertainty": uncertainty,
    }


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PlanError(f"JSON 含重复字段: {key}")
        result[key] = value
    return result


def finite_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise PlanError(f"JSON 含非有限数值: {text}")
    return value


def reject_constant(text):
    raise PlanError(f"JSON 不允许非有限常量: {text}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="实验方案六要素、量程、排期、预算与设计表检查（不替代专业审查）")
    parser.add_argument("--input", required=True, help="UTF-8 JSON 方案路径")
    parser.add_argument("--output", help="UTF-8 JSON 报告路径；省略时写入 stdout")
    arguments = parser.parse_args(argv)
    try:
        if arguments.output and Path(arguments.input).resolve() == Path(arguments.output).resolve():
            raise PlanError("--output 不得覆盖输入方案")
        raw = Path(arguments.input).read_text(encoding="utf-8")
        plan = json.loads(raw, object_pairs_hook=unique_object, parse_float=finite_float, parse_constant=reject_constant)
        report = check_plan(plan)
        rendered = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if arguments.output:
            Path(arguments.output).write_text(rendered, encoding="utf-8")
        else:
            sys.stdout.write(rendered)
    except (OSError, UnicodeError, ValueError, RecursionError) as error:
        print(f"plan_check: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
