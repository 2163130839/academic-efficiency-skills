#!/usr/bin/env python3
"""Validate candidate experiment plans against finite domains and a resource contract.

Input JSON:
{
  "parameters": [{"name": "temperature", "unit": "degC", "min": 20, "max": 120,
                  "step": 5, "allowed_values": [..] (optional, finite domain)}],
  "constraints": [{"expression": "temperature + 2*pressure <= 200", "label": "..."}],
  "resource_contract": {
    "currency": "CNY", "budget": 5000,
    "unit_prices": {"machine_hour": 120, "sample": 35},
    "booking": {"max_machine_hours": 40, "window_days": 14}
  },
  "candidate_plans": [
    {"plan_id": "A", "version": 1,
     "parameters": {"temperature": 80, ...},
     "runs": 12,
     "resources": {"machine_hour": 10, "sample": 12},
     "claimed_cost": 1620}
  ]
}
Output JSON: per-plan violations, recomputed cost, budget headroom, verdict.
All arithmetic is recomputed here; claimed numbers are never trusted.
Standard library only.
"""
import ast
import json
import math
import sys


def _eval_expr(expr, values):
    tree = ast.parse(expr, mode="eval")
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id not in values:
                raise KeyError(f"unknown parameter in constraint: {node.id}")
            return float(values[node.id])
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            v = ev(node.operand)
            return v if isinstance(node.op, ast.UAdd) else -v
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            a, b = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Add): return a + b
            if isinstance(node.op, ast.Sub): return a - b
            if isinstance(node.op, ast.Mult): return a * b
            if b == 0: raise ZeroDivisionError("division by zero in constraint")
            return a / b
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            a, b = ev(node.left), ev(node.comparators[0])
            op = node.ops[0]
            if isinstance(op, ast.Lt): return a < b
            if isinstance(op, ast.LtE): return a <= b
            if isinstance(op, ast.Gt): return a > b
            if isinstance(op, ast.GtE): return a >= b
            if isinstance(op, ast.Eq): return a == b
            if isinstance(op, ast.NotEq): return a != b
        raise ValueError(f"unsupported expression element: {type(node).__name__}")
    return ev(tree)


def check(spec):
    params = {p["name"]: p for p in spec.get("parameters", [])}
    contract = spec.get("resource_contract", {}) or {}
    prices = contract.get("unit_prices", {}) or {}
    budget = contract.get("budget")
    booking = contract.get("booking", {}) or {}
    results = []
    for plan in spec.get("candidate_plans", []):
        violations, warnings = [], []
        values = plan.get("parameters", {}) or {}
        for name, p in params.items():
            if name not in values:
                violations.append(f"missing parameter: {name}")
                continue
            v = values[name]
            if not isinstance(v, (int, float)) or not math.isfinite(v):
                violations.append(f"{name}: non-finite value {v!r}")
                continue
            if "allowed_values" in p and p["allowed_values"] is not None:
                if not any(abs(v - a) < 1e-9 for a in p["allowed_values"]):
                    violations.append(f"{name}={v} not in finite domain {p['allowed_values']}")
            if p.get("min") is not None and v < p["min"] - 1e-9:
                violations.append(f"{name}={v} below min {p['min']} {p.get('unit','')}")
            if p.get("max") is not None and v > p["max"] + 1e-9:
                violations.append(f"{name}={v} above max {p['max']} {p.get('unit','')}")
            step = p.get("step")
            if step and p.get("min") is not None:
                k = (v - p["min"]) / step
                if abs(k - round(k)) > 1e-6:
                    warnings.append(f"{name}={v} off step grid (min {p['min']}, step {step})")
        for name in values:
            if name not in params:
                warnings.append(f"undeclared parameter in plan: {name}")
        for c in spec.get("constraints", []) or []:
            expr = c["expression"] if isinstance(c, dict) else c
            label = c.get("label", expr) if isinstance(c, dict) else expr
            try:
                if not _eval_expr(expr, values):
                    violations.append(f"constraint violated: {label} [{expr}]")
            except Exception as e:
                violations.append(f"constraint not evaluable: {label}: {e}")
        resources = plan.get("resources", {}) or {}
        cost, cost_lines = 0.0, {}
        for item, qty in resources.items():
            if item not in prices:
                warnings.append(f"no unit price in contract for resource: {item} (cost not counted)")
                continue
            line = float(qty) * float(prices[item])
            cost_lines[item] = {"quantity": qty, "unit_price": prices[item], "line_cost": line}
            cost += line
        claimed = plan.get("claimed_cost")
        if claimed is not None and abs(float(claimed) - cost) > 0.01:
            violations.append(f"claimed_cost {claimed} != recomputed {cost:.2f}")
        if budget is not None and cost > float(budget) + 1e-9:
            violations.append(f"cost {cost:.2f} exceeds budget {budget}")
        for key, limit in booking.items():
            if key.startswith("max_"):
                item = key[4:]
                # booking keys like max_machine_hours map to resource machine_hour(s)
                for cand in (item, item.rstrip("s"), item + "s"):
                    if cand in resources and float(resources[cand]) > float(limit):
                        violations.append(f"booking limit exceeded: {cand}={resources[cand]} > {limit}")
        results.append({
            "plan_id": plan.get("plan_id"), "version": plan.get("version"),
            "feasible": not violations, "violations": violations, "warnings": warnings,
            "recomputed_cost": round(cost, 2), "currency": contract.get("currency"),
            "cost_lines": cost_lines,
            "budget_headroom": (round(float(budget) - cost, 2) if budget is not None else None),
        })
    feasible = [r for r in results if r["feasible"]]
    return {"plans": results, "feasible_plan_ids": [r["plan_id"] for r in feasible],
            "all_feasible": len(feasible) == len(results) and bool(results)}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: plan_check.py INPUT.json", file=sys.stderr)
        return 2
    with open(argv[0], encoding="utf-8") as f:
        spec = json.load(f)
    print(json.dumps(check(spec), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
