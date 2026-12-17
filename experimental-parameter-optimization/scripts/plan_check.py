#!/usr/bin/env python3
"""Check finite-domain candidate plans against constraints and contracts.

The original input fields remain supported. Additional constraint forms are
``sum``/``composition``, ``ratio``, ``mutual_exclusion``, ``minimum_batch``
and ``capacity``/``time_capacity``. See examples/bounded-contracts.json for
an executable reference covering tiered variable prices, fixed fees and a
booking capacity. Time capacities with mismatched declared windows are
indeterminate unless the contract explicitly sets ``prorate: true``.

Resource pricing may use the legacy ``unit_prices`` map, plus ``fixed_fees``
by resource, or a ``pricing`` entry per resource with ``unit_price``,
``fixed_fee`` and ``tiers``. A tier is ``{"up_to": 10, "unit_price": 35}``;
the final tier may use ``"up_to": null``. Every tier schedule must state
``tier_mode`` as ``marginal`` or ``all_units``. Missing or ambiguous contract
data produces an ``indeterminate`` check and never a feasible verdict.

Output keeps the legacy ``feasible``, ``violations``, ``warnings``,
``recomputed_cost``, ``cost_lines`` and ``budget_headroom`` fields, and adds
per-item structured checks with ``pass``, ``violation`` or
``cannot_determine`` status.

Standard library only.
"""
import ast
import json
import math
import re
import sys


PASS = "pass"
VIOLATION = "violation"
UNKNOWN = "cannot_determine"


def _check(checks, subject, status, reason, details=None):
    item = {"subject": subject, "status": status, "reason": str(reason)}
    if details is not None:
        item["details"] = details
    checks.append(item)
    return item


def _finite_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _number(value, label):
    if not _finite_number(value):
        raise ValueError(f"{label} must be a finite number")
    return float(value)


def _close(a, b, tolerance=1e-9):
    return abs(a - b) <= tolerance * max(1.0, abs(a), abs(b))


def _interpret_expression(expr, values):
    """Interpret a restricted arithmetic/boolean expression with the AST."""
    tree = ast.parse(expr, mode="eval")

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float, bool)):
            return node.value
        if isinstance(node, ast.Name):
            if node.id not in values:
                raise KeyError(f"unknown parameter in constraint: {node.id}")
            return _number(values[node.id], f"parameter {node.id}")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub, ast.Not)):
            value = ev(node.operand)
            if isinstance(node.op, ast.UAdd):
                return +value
            if isinstance(node.op, ast.USub):
                return -value
            return not bool(value)
        if isinstance(node, ast.BinOp) and isinstance(
                node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.Pow)):
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                if right == 0:
                    raise ZeroDivisionError("division by zero in constraint")
                return left / right
            if isinstance(node.op, ast.Mod):
                if right == 0:
                    raise ZeroDivisionError("modulo by zero in constraint")
                return left % right
            if abs(right) > 10:
                raise ValueError("constraint exponent magnitude exceeds 10")
            return left ** right
        if isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
            values_list = [bool(ev(value)) for value in node.values]
            return all(values_list) if isinstance(node.op, ast.And) else any(values_list)
        if isinstance(node, ast.Compare):
            left = ev(node.left)
            for op, comparator in zip(node.ops, node.comparators):
                right = ev(comparator)
                if isinstance(op, ast.Lt):
                    matched = left < right
                elif isinstance(op, ast.LtE):
                    matched = left <= right
                elif isinstance(op, ast.Gt):
                    matched = left > right
                elif isinstance(op, ast.GtE):
                    matched = left >= right
                elif isinstance(op, ast.Eq):
                    matched = left == right
                elif isinstance(op, ast.NotEq):
                    matched = left != right
                else:
                    raise ValueError(f"unsupported comparison {type(op).__name__}")
                if not matched:
                    return False
                left = right
            return True
        raise ValueError(f"unsupported expression element: {type(node).__name__}")

    return ev(tree)


def _constraint_names(constraint, keys):
    for key in keys:
        value = constraint.get(key)
        if value is not None:
            if not isinstance(value, list) or not value:
                raise ValueError(f"{key} must be a non-empty list")
            return [str(item) for item in value]
    raise ValueError(f"one of {', '.join(keys)} is required")


def _check_constraint(constraint, values, resources):
    if not isinstance(constraint, dict):
        raise ValueError("constraint must be an object")
    kind = str(constraint.get("type", "expression")).lower()
    label = str(constraint.get("label", constraint.get("name", kind)))

    if kind in ("expression", "linear") or "expression" in constraint:
        expression = constraint.get("expression")
        if not isinstance(expression, str) or not expression.strip():
            raise ValueError("expression must be a non-empty string")
        passed = bool(_interpret_expression(expression, values))
        details = {"expression": expression, "evaluated": passed}
        body = ast.parse(expression, mode="eval").body
        if isinstance(body, ast.Compare) and len(body.ops) == 1:
            left_source = ast.get_source_segment(expression, body.left)
            right_source = ast.get_source_segment(expression, body.comparators[0])
            if left_source is not None and right_source is not None:
                details.update({
                    "left_value": _interpret_expression(left_source, values),
                    "operator": type(body.ops[0]).__name__,
                    "right_value": _interpret_expression(right_source, values),
                })
        return passed, details

    if kind in ("sum", "composition", "proportion"):
        names = _constraint_names(constraint, ("factors", "parameters", "components"))
        missing = [name for name in names if name not in values]
        if missing:
            raise ValueError(f"missing values for components: {missing}")
        total = sum(_number(values[name], name) for name in names)
        sense = str(constraint.get("sense", "=="))
        target = _number(constraint.get("target", constraint.get("rhs", 1.0)), "target")
        tolerance = _number(constraint.get("tolerance", 1e-9), "tolerance")
        if tolerance < 0:
            raise ValueError("tolerance cannot be negative")
        if sense == "==":
            passed = abs(total - target) <= tolerance
        elif sense == "<=":
            passed = total <= target + tolerance
        elif sense == ">=":
            passed = total >= target - tolerance
        else:
            raise ValueError("sum/composition sense must be <=, >= or ==")
        return passed, {"components": names, "sum": total, "sense": sense,
                        "target": target, "tolerance": tolerance}

    if kind in ("ratio", "proportion_of"):
        numerator = str(constraint.get("numerator", ""))
        denominator = str(constraint.get("denominator", ""))
        if numerator not in values or denominator not in values:
            raise ValueError(f"ratio requires values for {numerator!r} and {denominator!r}")
        denominator_value = _number(values[denominator], denominator)
        if denominator_value == 0:
            raise ZeroDivisionError(f"ratio denominator {denominator} is zero")
        ratio = _number(values[numerator], numerator) / denominator_value
        minimum = constraint.get("minimum", constraint.get("min"))
        maximum = constraint.get("maximum", constraint.get("max"))
        if minimum is None and maximum is None:
            raise ValueError("ratio needs minimum/min and/or maximum/max")
        tolerance = _number(constraint.get("tolerance", 1e-9), "tolerance")
        if tolerance < 0:
            raise ValueError("tolerance cannot be negative")
        minimum_value = _number(minimum, "minimum") if minimum is not None else None
        maximum_value = _number(maximum, "maximum") if maximum is not None else None
        if (minimum_value is not None and maximum_value is not None
                and minimum_value > maximum_value):
            raise ValueError("ratio minimum exceeds maximum")
        passed = ((minimum_value is None or ratio >= minimum_value - tolerance)
                  and (maximum_value is None or ratio <= maximum_value + tolerance))
        return passed, {"numerator": numerator, "denominator": denominator,
                        "ratio": ratio, "minimum": minimum, "maximum": maximum}

    if kind in ("mutual_exclusion", "mutually_exclusive", "exclusive"):
        names = _constraint_names(constraint, ("parameters", "factors", "items"))
        threshold = _number(constraint.get("threshold", 0.0), "threshold")
        active_values = constraint.get("active_values", {}) or {}
        if not isinstance(active_values, dict):
            raise ValueError("active_values must map parameter names to value lists")
        active = []
        for name in names:
            if name not in values:
                raise ValueError(f"missing value for mutually exclusive item {name}")
            value = values[name]
            if name in active_values:
                if not isinstance(active_values[name], list):
                    raise ValueError(f"active_values for {name} must be a list")
                is_active = value in active_values[name]
            elif isinstance(value, bool):
                is_active = value
            elif _finite_number(value):
                is_active = abs(float(value)) > threshold
            else:
                is_active = bool(value)
            if is_active:
                active.append(name)
        maximum = int(constraint.get("max_active", 1))
        if maximum < 0:
            raise ValueError("max_active must be non-negative")
        return len(active) <= maximum, {"active_items": active, "max_active": maximum}

    if kind in ("minimum_batch", "min_batch"):
        resource = constraint.get("resource")
        parameter = constraint.get("parameter")
        if (resource is None) == (parameter is None):
            raise ValueError("minimum_batch requires exactly one of resource or parameter")
        name = str(resource if resource is not None else parameter)
        collection = resources if resource is not None else values
        if name not in collection:
            raise ValueError(f"missing {('resource' if resource is not None else 'parameter')} {name}")
        quantity = _number(collection[name], name)
        minimum = _number(constraint.get("minimum", constraint.get("min")), "minimum")
        if minimum < 0:
            raise ValueError("minimum batch cannot be negative")
        return quantity >= minimum, {"name": name, "quantity": quantity, "minimum": minimum}

    if kind in ("capacity", "time_capacity"):
        resource = str(constraint.get("resource", ""))
        if not resource:
            raise ValueError("capacity constraint requires resource")
        if resource not in resources:
            quantity = 0.0
        else:
            quantity = _number(resources[resource], resource)
        limit = _number(constraint.get("maximum", constraint.get("limit")), "maximum")
        if limit < 0:
            raise ValueError("capacity cannot be negative")
        plan_window = constraint.get("window_days")
        capacity_window = constraint.get("capacity_window_days")
        applied_limit = limit
        if plan_window is not None or capacity_window is not None:
            if plan_window is None or capacity_window is None:
                raise ValueError("time capacity needs both window_days and capacity_window_days")
            plan_window = _number(plan_window, "window_days")
            capacity_window = _number(capacity_window, "capacity_window_days")
            if plan_window <= 0 or capacity_window <= 0:
                raise ValueError("time capacity windows must be positive")
            applied_limit = limit * plan_window / capacity_window
        return quantity <= applied_limit + 1e-9, {
            "resource": resource, "quantity": quantity, "limit": limit,
            "applied_limit": applied_limit, "window_days": plan_window,
            "capacity_window_days": capacity_window,
        }

    raise ValueError(f"unsupported constraint type {kind!r}")


def _resource_match(name, candidates):
    def normalize(value):
        return re.sub(r"s$", "", re.sub(r"[^a-z0-9]", "", str(value).lower()))
    target = normalize(name)
    for candidate in candidates:
        if normalize(candidate) == target:
            return candidate
    return None


def _price_for_resource(resource, quantity, contract):
    """Return variable fee, fixed fee, auditable line details."""
    pricing = contract.get("pricing", {})
    prices = contract.get("unit_prices", {})
    fixed_fees = contract.get("fixed_fees", {})
    tiered_prices = contract.get("tiered_prices", {})
    for label, mapping in (("pricing", pricing), ("unit_prices", prices),
                           ("fixed_fees", fixed_fees), ("tiered_prices", tiered_prices)):
        if not isinstance(mapping, dict):
            raise ValueError(f"contract {label} must be an object")
    if resource in pricing:
        entry = pricing[resource]
        if not isinstance(entry, dict):
            raise ValueError(f"pricing entry for {resource} must be an object")
        if resource in prices or resource in tiered_prices or resource in fixed_fees:
            raise ValueError(f"resource {resource} is priced in both pricing and legacy maps")
        unit_price = entry.get("unit_price")
        tiers = entry.get("tiers")
        tier_mode = entry.get("tier_mode")
        fixed_fee = entry.get("fixed_fee", 0)
        if tiers is not None and unit_price is not None:
            raise ValueError(f"{resource} has both unit_price and tiers")
    else:
        unit_price = prices.get(resource)
        tier_schedule = tiered_prices.get(resource)
        if isinstance(tier_schedule, dict):
            tiers = tier_schedule.get("tiers")
            tier_mode = tier_schedule.get("tier_mode", tier_schedule.get("mode"))
        else:
            tiers = tier_schedule
            tier_mode = contract.get("tiered_price_mode")
        fixed_fee = fixed_fees.get(resource, 0)
        if tiers is not None and unit_price is not None:
            raise ValueError(f"{resource} has both unit price and tiered price")

    fixed_fee = _number(fixed_fee, f"fixed fee for {resource}")
    if fixed_fee < 0:
        raise ValueError(f"fixed fee for {resource} cannot be negative")
    if quantity == 0:
        return 0.0, 0.0, {"quantity": quantity, "fixed_fee": 0.0,
                          "variable_cost": 0.0, "tiers": []}

    if tiers is not None:
        if not isinstance(tiers, list) or not tiers:
            raise ValueError(f"tiered price for {resource} must be a non-empty list")
        if tier_mode not in ("marginal", "all_units"):
            raise ValueError(f"tiered price for {resource} needs tier_mode marginal or all_units")
        previous_cap = 0.0
        parsed_tiers = []
        open_ended = False
        for index, tier in enumerate(tiers):
            if not isinstance(tier, dict) or "unit_price" not in tier:
                raise ValueError(f"tier {index + 1} for {resource} needs unit_price")
            if open_ended:
                raise ValueError(f"tier {index + 1} for {resource} follows an open-ended tier")
            cap = tier.get("up_to")
            cap_value = None if cap is None else _number(cap, f"tier {index + 1} up_to")
            price = _number(tier["unit_price"], f"tier {index + 1} unit_price")
            if price < 0 or (cap_value is not None and cap_value <= previous_cap):
                raise ValueError(f"tier {index + 1} for {resource} has invalid bounds or price")
            parsed_tiers.append((cap_value, price))
            if cap_value is None:
                open_ended = True
            else:
                previous_cap = cap_value

        if tier_mode == "all_units":
            selected_price = next(
                (price for cap, price in parsed_tiers
                 if cap is None or quantity <= cap), None)
            if selected_price is None:
                raise ValueError(f"tier schedule for {resource} does not cover {quantity} units")
            variable_cost = quantity * selected_price
            return variable_cost, fixed_fee, {
                "quantity": quantity, "fixed_fee": fixed_fee,
                "variable_cost": round(variable_cost, 6), "tier_mode": tier_mode,
                "tiers": [{"quantity": quantity, "unit_price": selected_price,
                           "line_cost": round(variable_cost, 6),
                           "arithmetic": f"{quantity:g} × {selected_price:g} = {variable_cost:.2f}"}],
            }

        variable_cost = 0.0
        remaining = quantity
        tier_lines = []
        previous_cap = 0.0
        for cap_value, price in parsed_tiers:
            block = remaining if cap_value is None else min(remaining, cap_value - previous_cap)
            if block > 0:
                line = block * price
                variable_cost += line
                remaining -= block
                tier_lines.append({"quantity": block, "unit_price": price,
                                   "line_cost": round(line, 6), "up_to": cap_value,
                                   "arithmetic": f"{block:g} × {price:g} = {line:.2f}"})
            if cap_value is not None:
                previous_cap = cap_value
            if remaining <= 0:
                break
        if remaining > 1e-9:
            raise ValueError(f"tier schedule for {resource} prices only {quantity - remaining} units")
        return variable_cost, fixed_fee, {
            "quantity": quantity, "fixed_fee": fixed_fee,
            "variable_cost": round(variable_cost, 6), "tier_mode": tier_mode,
            "tiers": tier_lines,
        }

    if unit_price is None:
        raise KeyError(f"no unit price or tiered price for resource {resource}")
    unit_price = _number(unit_price, f"unit price for {resource}")
    if unit_price < 0:
        raise ValueError(f"unit price for {resource} cannot be negative")
    variable_cost = quantity * unit_price
    return variable_cost, fixed_fee, {
        "quantity": quantity, "unit_price": unit_price,
        "fixed_fee": fixed_fee, "variable_cost": round(variable_cost, 6),
        "tiers": [{"quantity": quantity, "unit_price": unit_price,
                   "line_cost": round(variable_cost, 6),
                   "arithmetic": f"{quantity:g} × {unit_price:g} = {variable_cost:.2f}"}],
    }


def _check_parameters(plan, parameters, checks):
    values = plan.get("parameters", {})
    if values is None:
        values = {}
    if not isinstance(values, dict):
        _check(checks, "parameters", VIOLATION, "plan parameters must be an object")
        return {}
    for name, spec in parameters.items():
        if name not in values:
            _check(checks, f"parameter:{name}", VIOLATION, f"missing parameter {name}")
            continue
        value = values[name]
        if not isinstance(spec, dict):
            _check(checks, f"parameter:{name}", UNKNOWN, "parameter domain must be an object")
            continue
        domain_errors = []
        allowed = spec.get("allowed_values")
        if allowed is not None:
            if not isinstance(allowed, list) or not allowed:
                _check(checks, f"parameter:{name}", UNKNOWN,
                       "allowed_values must be a non-empty list")
                continue
            if not any(value == option for option in allowed):
                domain_errors.append(f"{value!r} is outside finite domain {allowed!r}")
        minimum = spec.get("min", spec.get("low"))
        maximum = spec.get("max", spec.get("high"))
        if minimum is not None or maximum is not None:
            try:
                minimum_value = (_number(minimum, f"{name} min")
                                 if minimum is not None else None)
                maximum_value = (_number(maximum, f"{name} max")
                                 if maximum is not None else None)
                if (minimum_value is not None and maximum_value is not None
                        and minimum_value > maximum_value):
                    raise ValueError(f"{name} minimum exceeds maximum")
            except ValueError as error:
                _check(checks, f"parameter:{name}", UNKNOWN, error)
                continue
            if not _finite_number(value):
                domain_errors.append(f"{value!r} is not numeric for bounded parameter")
            else:
                if minimum_value is not None and float(value) < minimum_value - 1e-9:
                    domain_errors.append(f"{value} is below minimum {minimum} {spec.get('unit', '')}")
                if maximum_value is not None and float(value) > maximum_value + 1e-9:
                    domain_errors.append(f"{value} is above maximum {maximum} {spec.get('unit', '')}")
        step = spec.get("step")
        if step is not None:
            if not _finite_number(value) or minimum is None:
                _check(checks, f"parameter:{name}:step", UNKNOWN,
                       "step validation requires a numeric value and min/low origin")
            else:
                try:
                    step_value = _number(step, f"{name} step")
                    origin = _number(minimum, f"{name} min")
                    if step_value <= 0:
                        raise ValueError(f"{name} step must be positive")
                    index = (float(value) - origin) / step_value
                    if abs(index - round(index)) > 1e-7:
                        domain_errors.append(
                            f"{value} is off step grid from {origin} by {step_value}")
                except ValueError as error:
                    _check(checks, f"parameter:{name}:step", UNKNOWN, error)
        _check(checks, f"parameter:{name}", VIOLATION if domain_errors else PASS,
               "; ".join(domain_errors) if domain_errors else "value is within the declared domain",
               {"value": value, "domain": spec})
    for name in values:
        if name not in parameters:
            _check(checks, f"parameter:{name}", VIOLATION,
                   "plan contains an undeclared parameter")
    return values


def _check_resources(plan, contract, checks):
    resources = plan.get("resources", {})
    if resources is None:
        resources = {}
    if not isinstance(resources, dict):
        _check(checks, "resources", VIOLATION, "plan resources must be an object")
        return {}, None, {"cost_lines": {}, "budget_headroom": None,
                          "complete": False}
    valid_resources = {}
    complete = True
    for name, quantity in resources.items():
        try:
            number = _number(quantity, f"resource {name} quantity")
            if number < 0:
                raise ValueError(f"resource {name} quantity cannot be negative")
            valid_resources[name] = number
            _check(checks, f"resource:{name}:quantity", PASS,
                   "quantity is finite and non-negative", {"quantity": number})
        except ValueError as error:
            complete = False
            _check(checks, f"resource:{name}:quantity", VIOLATION, error)

    subtotal, cost_lines = 0.0, {}
    for name, quantity in valid_resources.items():
        try:
            variable, fixed, line = _price_for_resource(name, quantity, contract)
            line_total = variable + fixed
            line["total"] = round(line_total, 6)
            line["arithmetic"] = (f"{quantity:g} units: variable {variable:.2f}"
                                  f" + fixed {fixed:.2f} = {line_total:.2f}")
            cost_lines[name] = line
            subtotal += line_total
            _check(checks, f"cost:{name}", PASS, "price recomputed from contract",
                   line)
        except KeyError as error:
            complete = False
            _check(checks, f"cost:{name}", UNKNOWN, error)
        except (TypeError, ValueError, OverflowError) as error:
            complete = False
            _check(checks, f"cost:{name}", UNKNOWN, error)

    # Fixed fees in the alternate pricing shape can be a single mandatory fee.
    if "fixed_fee" in contract:
        try:
            fee = _number(contract["fixed_fee"], "contract fixed_fee")
            if fee < 0:
                raise ValueError("contract fixed_fee cannot be negative")
            subtotal += fee
            cost_lines["contract_fixed_fee"] = {
                "quantity": 1, "unit_price": fee, "fixed_fee": fee,
                "variable_cost": 0.0, "total": fee,
                "arithmetic": f"mandatory fixed fee 1 × {fee:.2f} = {fee:.2f}",
            }
            _check(checks, "cost:contract_fixed_fee", PASS,
                   "mandatory fixed fee added once", {"fee": fee})
        except ValueError as error:
            complete = False
            _check(checks, "cost:contract_fixed_fee", UNKNOWN, error)

    claimed = plan.get("claimed_cost")
    if claimed is not None:
        if not complete:
            _check(checks, "claimed_cost", UNKNOWN,
                   "cannot compare claimed cost while one or more resource prices are unknown")
        else:
            try:
                claimed_value = _number(claimed, "claimed_cost")
                matched = abs(claimed_value - subtotal) <= 0.01
                _check(checks, "claimed_cost", PASS if matched else VIOLATION,
                       (f"claimed {claimed_value:.2f} matches recomputed {subtotal:.2f}"
                        if matched else
                        f"claimed {claimed_value:.2f} differs from recomputed {subtotal:.2f}"),
                       {"claimed": claimed_value, "recomputed": round(subtotal, 2)})
            except ValueError as error:
                _check(checks, "claimed_cost", VIOLATION, error)

    budget = contract.get("budget")
    headroom = None
    if budget is None:
        _check(checks, "budget", UNKNOWN, "contract does not state a budget")
    elif not complete:
        _check(checks, "budget", UNKNOWN,
               "cannot compare total with budget while resource costs are incomplete")
    else:
        try:
            budget_value = _number(budget, "budget")
            headroom = round(budget_value - subtotal, 2)
            passed = subtotal <= budget_value + 1e-9
            _check(checks, "budget", PASS if passed else VIOLATION,
                   (f"total {subtotal:.2f} <= budget {budget_value:.2f}"
                    if passed else f"total {subtotal:.2f} exceeds budget {budget_value:.2f}"),
                   {"subtotal": round(subtotal, 2), "budget": budget_value,
                    "headroom": headroom})
        except ValueError as error:
            _check(checks, "budget", UNKNOWN, error)
    return valid_resources, round(subtotal, 2) if complete else None, {
        "cost_lines": cost_lines, "budget_headroom": headroom, "complete": complete,
    }


def _check_contract_minimum_batches(contract, resources, checks):
    minimums = contract.get("minimum_batch", {})
    if not isinstance(minimums, dict):
        _check(checks, "minimum_batch_contract", UNKNOWN,
               "minimum_batch contract must map resource names to minimum quantities")
        return
    for name, minimum in minimums.items():
        try:
            minimum_value = _number(minimum, f"minimum batch for {name}")
            if minimum_value < 0:
                raise ValueError(f"minimum batch for {name} cannot be negative")
            quantity = resources.get(name, 0.0)
            passed = quantity == 0 or quantity >= minimum_value
            _check(checks, f"minimum_batch:{name}", PASS if passed else VIOLATION,
                   (f"quantity {quantity:g} is zero or >= minimum {minimum_value:g}"
                    if passed else
                    f"quantity {quantity:g} is below minimum batch {minimum_value:g}"),
                   {"quantity": quantity, "minimum": minimum_value})
        except ValueError as error:
            _check(checks, f"minimum_batch:{name}", UNKNOWN, error)


def _resource_quantities(resources, booking):
    capacities = booking.get("capacities", {})
    if capacities is None:
        if "capacities" in booking:
            raise ValueError("booking capacities cannot be null")
        capacities = {}
    if not isinstance(capacities, dict):
        raise ValueError("booking capacities must be an object")
    for name, limit in capacities.items():
        matched = _resource_match(name, resources)
        yield name, matched, limit, None
    for key, limit in booking.items():
        if not str(key).startswith("max_"):
            continue
        name = str(key)[4:]
        matched = _resource_match(name, resources)
        yield name, matched, limit, None


def _check_booking(plan, contract, resources, checks):
    booking = contract.get("booking", {})
    if booking is None:
        if "booking" in contract:
            _check(checks, "booking", UNKNOWN, "booking contract cannot be null")
            return
        booking = {}
    if not isinstance(booking, dict):
        _check(checks, "booking", UNKNOWN, "booking contract must be an object")
        return
    try:
        booking_limits = list(_resource_quantities(resources, booking))
    except (AttributeError, TypeError, ValueError) as error:
        _check(checks, "booking_capacities", UNKNOWN, error)
        booking_limits = []
    for label, resource, limit, _ in booking_limits:
        try:
            limit_value = _number(limit, f"booking capacity {label}")
            if limit_value < 0:
                raise ValueError(f"booking capacity {label} cannot be negative")
            quantity = 0.0 if resource is None else resources[resource]
            passed = quantity <= limit_value + 1e-9
            _check(checks, f"booking:{label}", PASS if passed else VIOLATION,
                   (f"{quantity:g} <= capacity {limit_value:g}"
                    if passed else f"{quantity:g} exceeds capacity {limit_value:g}"),
                   {"resource": resource, "quantity": quantity, "capacity": limit_value,
                    "window_days": booking.get("window_days")})
        except ValueError as error:
            _check(checks, f"booking:{label}", UNKNOWN, error)

    time_capacities = booking.get("time_capacities", {})
    plan_windows = plan.get("resource_windows", {})
    if time_capacities is None:
        if "time_capacities" in booking:
            _check(checks, "time_capacities", UNKNOWN, "time_capacities cannot be null")
            return
        time_capacities = {}
    if plan_windows is None:
        plan_windows = {}
    if not isinstance(time_capacities, dict):
        _check(checks, "time_capacities", UNKNOWN, "time_capacities must be an object")
        return
    if not isinstance(plan_windows, dict):
        _check(checks, "resource_windows", UNKNOWN, "resource_windows must be an object")
        return
    for name, capacity in time_capacities.items():
        try:
            resource = _resource_match(name, resources)
            quantity = 0.0 if resource is None else resources[resource]
            if not isinstance(capacity, dict):
                raise ValueError(f"time capacity for {name} must be an object")
            limit = _number(capacity.get("max_quantity"), f"{name} max_quantity")
            contract_days = _number(capacity.get("window_days"), f"{name} window_days")
            if contract_days <= 0:
                raise ValueError(f"{name} capacity window_days must be positive")
            plan_window = plan_windows.get(resource or name)
            if plan_window is not None:
                if not isinstance(plan_window, dict):
                    raise ValueError(f"resource window for {name} must be an object")
                plan_days = _number(plan_window.get("window_days"), f"{name} plan window_days")
                declared_quantity = _number(plan_window.get("quantity"), f"{name} window quantity")
                if plan_days <= 0:
                    raise ValueError(f"{name} plan window_days must be positive")
                if not _close(declared_quantity, quantity):
                    raise ValueError(
                        f"resource_windows quantity {declared_quantity:g} does not match resources {quantity:g}")
                if _close(plan_days, contract_days):
                    applied_limit = limit
                elif capacity.get("prorate") is True:
                    applied_limit = limit * plan_days / contract_days
                else:
                    raise ValueError(
                        f"{name} capacity covers {contract_days:g} days, but plan declares "
                        f"{plan_days:g} days without an explicit prorating rule")
                window_info = {"plan_window_days": plan_days,
                               "contract_window_days": contract_days,
                               "applied_limit": applied_limit}
            else:
                applied_limit = limit
                window_info = {"plan_window_days": contract_days,
                               "contract_window_days": contract_days,
                               "applied_limit": applied_limit}
            passed = quantity <= applied_limit + 1e-9
            _check(checks, f"time_capacity:{name}", PASS if passed else VIOLATION,
                   (f"{quantity:g} <= capacity {applied_limit:g} for booking window"
                    if passed else
                    f"{quantity:g} exceeds capacity {applied_limit:g} for booking window"),
                   {"resource": resource, "quantity": quantity, "capacity": limit,
                    **window_info})
        except (TypeError, ValueError) as error:
            _check(checks, f"time_capacity:{name}", UNKNOWN, error)


def _candidate_set(spec, plans):
    required = spec.get("required_candidate_count")
    checks = []
    signatures = {}
    safe_plans = [plan if isinstance(plan, dict) else {} for plan in plans]
    for plan in safe_plans:
        signature = json.dumps({"parameters": plan.get("parameters", {}),
                                "resources": plan.get("resources", {})},
                               sort_keys=True, ensure_ascii=False, default=str)
        signatures.setdefault(signature, []).append(plan.get("plan_id"))
    duplicate_groups = [group for group in signatures.values() if len(group) > 1]
    check_rows = []
    if required is not None:
        try:
            if isinstance(required, bool) or not isinstance(required, int):
                raise ValueError("required_candidate_count must be an integer")
            required_count = required
            count_status = PASS if len(plans) == required_count else VIOLATION
            _check(check_rows, "candidate_count", count_status,
                   f"received {len(plans)} candidate plans; required {required_count}")
        except (TypeError, ValueError):
            required_count = None
            _check(check_rows, "candidate_count", UNKNOWN,
                   "required_candidate_count must be an integer")
        metadata_missing = []
        strategies = []
        for index, plan in enumerate(safe_plans):
            for field in ("plan_id", "version", "strategy", "tradeoff_rationale",
                          "suitable_when", "forgoes"):
                if plan.get(field) in (None, ""):
                    metadata_missing.append(f"candidate_plans[{index}].{field}")
            if plan.get("strategy"):
                strategies.append(str(plan["strategy"]))
        _check(check_rows, "candidate_metadata",
               VIOLATION if metadata_missing else PASS,
               ("missing required differentiation/version fields: " + ", ".join(metadata_missing)
                if metadata_missing else "all candidates have version and trade-off metadata"))
        duplicate_strategies = len(strategies) != len(set(strategies))
        if len(plans) == required_count and required_count == 3:
            _check(check_rows, "candidate_strategies",
                   VIOLATION if duplicate_strategies or len(strategies) != 3 else PASS,
                   ("three candidates must use three distinct strategy axes"
                    if duplicate_strategies or len(strategies) != 3 else
                    "three candidates have distinct strategy axes"))
        _check(check_rows, "candidate_designs",
               VIOLATION if duplicate_groups else PASS,
               (f"duplicate parameter/resource signatures: {duplicate_groups}"
                if duplicate_groups else "all candidate parameter/resource signatures differ"))
    return {
        "required_candidate_count": required,
        "candidate_count": len(plans),
        "distinct_design_count": len(signatures),
        "duplicate_groups": duplicate_groups,
        "checks": check_rows,
        "status": (VIOLATION if any(row["status"] == VIOLATION for row in check_rows)
                   else UNKNOWN if any(row["status"] == UNKNOWN for row in check_rows)
                   else PASS if check_rows else "not_requested"),
    }


def check(spec):
    """Validate all candidate plans and return JSON-serializable details."""
    parameter_list = spec.get("parameters", []) or []
    parameters = {}
    parameter_duplicates = []
    for parameter in parameter_list:
        if not isinstance(parameter, dict) or not parameter.get("name"):
            parameter_duplicates.append("parameter entry must be an object with name")
            continue
        name = str(parameter["name"])
        if name in parameters:
            parameter_duplicates.append(f"duplicate parameter declaration {name}")
        parameters[name] = parameter
    constraints = spec.get("constraints", []) or []
    plans = spec.get("candidate_plans", []) or []
    if not isinstance(plans, list):
        plans = []
    raw_contract = spec.get("resource_contract", {})
    contract_error = ("resource_contract must be an object"
                      if not isinstance(raw_contract, dict) else None)
    contract = raw_contract if contract_error is None else {}
    results = []
    for plan in plans:
        if not isinstance(plan, dict):
            plan = {}
        checks = []
        if contract_error:
            _check(checks, "resource_contract", UNKNOWN, contract_error)
        for error in parameter_duplicates:
            _check(checks, "parameter_declarations", UNKNOWN, error)
        values = _check_parameters(plan, parameters, checks)
        resources, recomputed_cost, cost_info = _check_resources(plan, contract, checks)
        _check_contract_minimum_batches(contract, resources, checks)
        for index, constraint in enumerate(constraints):
            label = (constraint.get("label", constraint.get(
                "name", constraint.get("type", f"constraint_{index + 1}")))
                     if isinstance(constraint, dict) else f"constraint_{index + 1}")
            try:
                passed, details = _check_constraint(constraint, values, resources)
                if passed:
                    reason = "constraint satisfied"
                elif "left_value" in details and "right_value" in details:
                    symbols = {"Lt": "<", "LtE": "<=", "Gt": ">",
                               "GtE": ">=", "Eq": "==", "NotEq": "!="}
                    symbol = symbols.get(details["operator"], details["operator"])
                    reason = (f"constraint violated: {details['left_value']} {symbol} "
                              f"{details['right_value']} is false")
                else:
                    reason = "constraint violated"
                _check(checks, f"constraint:{label}", PASS if passed else VIOLATION,
                       reason, details)
            except (ArithmeticError, KeyError, TypeError, ValueError, SyntaxError) as error:
                _check(checks, f"constraint:{label}", UNKNOWN,
                       f"constraint cannot be evaluated: {error}",
                       {"constraint": constraint})
        _check_booking(plan, contract, resources, checks)
        statuses = {row["status"] for row in checks}
        verdict = ("infeasible" if VIOLATION in statuses else
                   "indeterminate" if UNKNOWN in statuses else "feasible")
        violations = [row["reason"] for row in checks if row["status"] == VIOLATION]
        unresolved = [row["reason"] for row in checks if row["status"] == UNKNOWN]
        warnings = []
        results.append({
            "plan_id": plan.get("plan_id"), "version": plan.get("version"),
            "strategy": plan.get("strategy"), "verdict": verdict,
            "feasible": True if verdict == "feasible" else False if verdict == "infeasible" else None,
            "violations": violations, "unresolved": unresolved, "warnings": warnings,
            "checks": checks, "recomputed_cost": recomputed_cost,
            "currency": contract.get("currency"), "cost_lines": cost_info["cost_lines"],
            "budget_headroom": cost_info["budget_headroom"],
        })
    feasible = [row for row in results if row["verdict"] == "feasible"]
    candidate_set = _candidate_set(spec, plans)
    all_feasible = len(feasible) == len(results) and bool(results)
    return {
        "plans": results,
        "feasible_plan_ids": [row["plan_id"] for row in feasible],
        "indeterminate_plan_ids": [row["plan_id"] for row in results
                                   if row["verdict"] == "indeterminate"],
        "all_feasible": all_feasible,
        "candidate_set": candidate_set,
        "all_requirements_satisfied": (all_feasible and
                                       candidate_set["status"] in (PASS, "not_requested")),
    }


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: plan_check.py INPUT.json", file=sys.stderr)
        return 2
    try:
        with open(argv[0], encoding="utf-8") as input_file:
            spec = json.load(input_file)
        if not isinstance(spec, dict):
            raise ValueError("input JSON root must be an object")
        print(json.dumps(check(spec), ensure_ascii=False, indent=2))
        return 0
    except (OSError, json.JSONDecodeError, ValueError) as error:
        print(f"plan_check error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
