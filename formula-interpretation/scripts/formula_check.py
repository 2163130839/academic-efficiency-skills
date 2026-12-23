#!/usr/bin/env python3
"""离线公式辅助检查，使用标准库完成词法、括号、量纲和实数求值。

位置采用从 1 开始的字符索引。量纲由 Fraction 指数的稀疏字典表示。
公式展示文本与用于计算的显式 Python 风格表达式分别传入。
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import re
import sys
from collections.abc import Mapping, Sequence
from fractions import Fraction
from typing import Any


Dimension = dict[str, Fraction]
BASE_DIMENSIONS = ("M", "L", "T", "I", "Theta")
MAX_EXPRESSION_LENGTH = 4096
MAX_AST_NODES = 256
MAX_POWER = 10000

GREEK_NAMES = {
    "alpha", "beta", "gamma", "delta", "epsilon", "varepsilon", "zeta",
    "eta", "theta", "vartheta", "iota", "kappa", "varkappa", "lambda",
    "mu", "nu", "xi", "omicron", "pi", "varpi", "rho", "varrho",
    "sigma", "varsigma", "tau", "upsilon", "phi", "varphi", "chi",
    "psi", "omega", "Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi",
    "Sigma", "Upsilon", "Phi", "Psi", "Omega",
}
UNICODE_GREEK = dict(zip(
    "αβγδεζηθικλμνξοπρστυφχψωΓΔΘΛΞΠΣΥΦΨΩ",
    ("alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta",
     "iota", "kappa", "lambda", "mu", "nu", "xi", "omicron", "pi", "rho",
     "sigma", "tau", "upsilon", "phi", "chi", "psi", "omega", "Gamma",
     "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma", "Upsilon", "Phi",
     "Psi", "Omega"),
))
FUNCTIONS = {
    "exp": math.exp, "log": math.log, "log10": math.log10,
    "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos,
    "tan": math.tan, "abs": abs,
}
CONSTANTS = {"pi": math.pi, "e": math.e}
STRUCTURAL_COMMANDS = {
    "frac", "dfrac", "tfrac", "sqrt", "left", "right", "partial",
    "int", "iint", "iiint", "oint", "sum", "prod", "lim", "limsup",
    "liminf", "exp", "log", "ln", "log10", "sin", "cos", "tan", "abs",
    "min", "max", "det", "Pr", "cdot", "times", "div", "pm", "mp",
    "le", "leq", "ge", "geq", "ne", "neq", "approx", "equiv", "propto",
    "mid", "neg", "not", "forall", "exists",
    "to", "infty", "quad", "qquad", "hat", "bar", "overline", "vec",
    "dot", "ddot", "tilde", "mathrm", "mathbf", "mathit", "mathcal",
    "mathbb", "langle", "rangle", "lvert", "rvert", "vert", "Vert",
    "lbrace", "rbrace", "lceil", "rceil", "lfloor", "rfloor", "limits",
    "displaystyle", "textstyle", "big", "Big", "bigl", "bigr",
}
LABEL_COMMANDS = {"text", "textrm", "textnormal", "operatorname", "begin", "end"}
DIMENSION_TOKEN = re.compile(
    r"(?P<base>Theta|theta|Θ|M|L|T|I)"
    r"(?:\s*\^\s*(?P<power>\([+-]?\d+(?:/\d+)?\)|[+-]?\d+(?:/\d+)?))?"
)
NORMALIZATION_NOTE = (
    r"希腊命令去掉反斜线，Unicode 希腊字母转命令名，"
    r"\psi_0 / x_{max} 归一为 psi_0 / x_max。"
    "连续拉丁字母作为一个标识符，请用空格或 * 显式分隔乘积。"
    "简单下标作为符号的一部分，复杂下标保留花括号，需为计算另设别名。"
    "pi/e 为无量纲常量。提取属于词法辅助，未知命令名保留供消歧。"
)


class FormulaError(ValueError):
    """可供 CLI 展示的输入或计算错误。"""


class UnknownSymbolError(FormulaError):
    """保留全部缺失符号，便于调用者提出针对性问题。"""

    def __init__(self, names: list[str], context: str) -> None:
        self.unknown = names
        super().__init__(f"{context} unknown 符号 " + ", ".join(names))


def _require_text(value: str, label: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise FormulaError(f"{label}必须是非空字符串")


def _brace_end(text: str, start: int) -> int:
    """返回花括号组结束后的索引，未闭合时返回文本末尾。"""
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return index + 1
    return len(text)


def _read_subscript(text: str, start: int) -> tuple[str, int]:
    position = start
    while position < len(text) and text[position].isspace():
        position += 1
    if position >= len(text) or text[position] != "_":
        return "", start
    position += 1
    while position < len(text) and text[position].isspace():
        position += 1
    if position >= len(text):
        return "", start
    if text[position] == "{":
        end = _brace_end(text, position)
        if end == position or text[end - 1] != "}":
            return "", start
        raw = text[position + 1:end - 1]
        normalized = re.sub(r"\\(?:mathrm|text)\{([^{}]+)\}", r"\1", raw)
        normalized = normalized.replace("\\", "").strip()
        if re.fullmatch(r"[A-Za-z0-9]+", normalized):
            return "_" + normalized, end
        return "_{" + raw + "}", end
    match = re.match(r"\\[A-Za-z]+|[A-Za-z0-9]+|[α-ωΑ-Ω]", text[position:])
    if match is None:
        return "", start
    raw = match.group()
    suffix = UNICODE_GREEK.get(raw, raw.lstrip("\\"))
    return "_" + suffix, position + len(raw)


def extract_symbols(formula: str) -> list[str]:
    """按出现顺序去重提取变量，规范希腊命令和简单下标。

    连续拉丁字母视为一个标识符。函数、结构命令、文本标签与 pi/e 忽略。
    未知 LaTeX 命令保留其名称，调用者须结合上下文判断语义。
    """
    _require_text(formula, "公式")
    symbols: list[str] = []
    position = 0
    while position < len(formula):
        character = formula[position]
        if character == "\\":
            match = re.match(r"\\([A-Za-z]+)", formula[position:])
            if match is None:
                position += 2
                continue
            name = match.group(1)
            position += len(match.group())
            if name in LABEL_COMMANDS:
                label_start = position
                while label_start < len(formula) and formula[label_start].isspace():
                    label_start += 1
                if label_start < len(formula) and formula[label_start] == "{":
                    position = _brace_end(formula, label_start)
                continue
            if name in STRUCTURAL_COMMANDS:
                continue
        elif character in UNICODE_GREEK:
            name = UNICODE_GREEK[character]
            position += 1
        elif character.isascii() and character.isalpha():
            match = re.match(r"[A-Za-z][A-Za-z0-9]*", formula[position:])
            assert match is not None
            name = match.group()
            position += len(name)
            if name in FUNCTIONS or name in {"ln", "log", "log10"}:
                continue
        elif character.isdigit() or character == ".":
            match = re.match(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", formula[position:])
            position += len(match.group()) if match else 1
            continue
        else:
            position += 1
            continue
        suffix, position = _read_subscript(formula, position)
        if name in CONSTANTS and not suffix:
            continue
        symbol = name + suffix
        if symbol not in symbols:
            symbols.append(symbol)
    return symbols


DELIMITERS = {
    "(": "(", ")": ")", "[": "[", "]": "]", "{": "{", "}": "}",
    ".": ".", "|": "|", "\\{": "{", "\\}": "}", "\\|": "||",
    "\\langle": "<", "\\rangle": ">", "\\lbrace": "{", "\\rbrace": "}",
    "\\lvert": "|", "\\rvert": "|", "\\vert": "|", "\\Vert": "||",
    "\\lVert": "||", "\\rVert": "||", "\\lfloor": "floor(",
    "\\rfloor": ")floor", "\\lceil": "ceil(", "\\rceil": ")ceil",
}
PAIRS = {"(": ")", "[": "]", "{": "}", "<": ">", "|": "|", "||": "||",
         "floor(": ")floor", "ceil(": ")ceil"}


def check_brackets(formula: str) -> dict[str, Any]:
    """检查普通括号和带定界符的 left/right，报告 1 起始字符位置。"""
    _require_text(formula, "公式")
    stack: list[tuple[str, str, int]] = []
    errors: list[dict[str, Any]] = []

    def close(kind: str, delimiter: str, position: int) -> None:
        if not stack:
            errors.append({"type": "unexpected_closing", "position": position,
                           "message": f"位置 {position} 出现无对应开括号的 {kind} {delimiter}"})
            return
        open_kind, opening, open_position = stack.pop()
        expected = PAIRS.get(opening, opening)
        visible_mismatch = opening != "." and delimiter != "." and delimiter != expected
        if open_kind != kind or visible_mismatch:
            errors.append({"type": "mismatched_closing", "position": position,
                           "message": f"位置 {position} 的 {kind} {delimiter} 与位置 "
                                      f"{open_position} 的 {open_kind} {opening} 不匹配，"
                                      f"预期 {open_kind} {expected}"})

    position = 0
    while position < len(formula):
        character = formula[position]
        if character == "\\":
            command = re.match(r"\\([A-Za-z]+|.)", formula[position:])
            if command is None:
                position += 1
                continue
            name = command.group(1)
            start = position + 1
            position += len(command.group())
            if name in {"left", "right"}:
                while position < len(formula) and formula[position].isspace():
                    position += 1
                delimiter_match = re.match(r"\\(?:[A-Za-z]+|.)|.", formula[position:])
                token = delimiter_match.group() if delimiter_match else ""
                if token not in DELIMITERS:
                    errors.append({"type": "invalid_delimiter", "position": start,
                                   "message": f"位置 {start} 的 \\{name} 缺少有效定界符"})
                    continue
                position += len(token)
                delimiter = DELIMITERS[token]
                if name == "left":
                    stack.append(("left/right", delimiter, start))
                else:
                    close("left/right", delimiter, start)
            elif name in {"{", "}"}:
                if name == "{":
                    stack.append(("普通括号", "{", start))
                else:
                    close("普通括号", "}", start)
            continue
        if character in "([{":
            stack.append(("普通括号", character, position + 1))
        elif character in ")]}":
            close("普通括号", character, position + 1)
        position += 1
    for kind, opening, position in stack:
        errors.append({"type": "unclosed_left" if kind == "left/right" else "unclosed_opening",
                       "position": position,
                       "message": f"位置 {position} 的 {kind} {opening} 未闭合"})
    return {"status": "fail" if errors else "pass", "errors": errors}


def parse_dimension(text: str) -> Dimension:
    """解析 M L T I Theta 的整数/简单分数指数，1/dimensionless 表示无量纲。"""
    _require_text(text, "量纲")
    text = text.strip()
    if text in {"1", "dimensionless"}:
        return {}
    dimension: Dimension = {}
    position = 0
    while position < len(text):
        match = DIMENSION_TOKEN.match(text, position)
        if match is None:
            raise FormulaError(f"量纲串位置 {position + 1} 非法，支持 M/L/T/I/Theta 和简单分数指数")
        base = match.group("base")
        if base in {"theta", "Θ"}:
            base = "Theta"
        power_text = (match.group("power") or "1").strip("()")
        try:
            power = Fraction(power_text)
        except (ValueError, ZeroDivisionError) as error:
            raise FormulaError(f"量纲指数 {power_text} 非法，分母须为非零整数") from error
        dimension[base] = dimension.get(base, Fraction(0)) + power
        position = match.end()
        if position == len(text):
            break
        separator = re.match(r"\s*\*\s*|\s+", text[position:])
        if separator is None:
            raise FormulaError(f"量纲串位置 {position + 1} 需要空格或 * 分隔")
        position += len(separator.group())
        if position == len(text):
            raise FormulaError("量纲串以乘号结尾")
    return {base: power for base, power in dimension.items() if power}


def format_dimension(dimension: Mapping[str, Fraction]) -> str:
    """以固定基量纲顺序输出可再次解析的规范字符串。"""
    terms = []
    for base in BASE_DIMENSIONS:
        power = dimension.get(base, Fraction(0))
        if power:
            terms.append(base if power == 1 else f"{base}^{power}")
    return " ".join(terms) or "dimensionless"


def _combine_dimensions(left: Dimension, right: Dimension, sign: int) -> Dimension:
    combined = left.copy()
    for base, power in right.items():
        combined[base] = combined.get(base, Fraction(0)) + sign * power
    return {base: power for base, power in combined.items() if power}


def _power_dimension(dimension: Dimension, power: Fraction) -> Dimension:
    return {base: exponent * power for base, exponent in dimension.items() if exponent * power}


def _finite_number(value: Any, label: str) -> float:
    if type(value) not in {int, float}:
        raise FormulaError(f"{label}必须是有限实数，布尔值和字符串均非法")
    try:
        number = float(value)
    except OverflowError as error:
        raise FormulaError(f"{label}超出浮点范围") from error
    if not math.isfinite(number):
        raise FormulaError(f"{label}必须是有限实数")
    return number


def _parse_expression(expression: str) -> ast.Expression:
    _require_text(expression, "表达式")
    if len(expression) > MAX_EXPRESSION_LENGTH:
        raise FormulaError(f"表达式长度超过 {MAX_EXPRESSION_LENGTH} 字符限制")
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError) as error:
        position = getattr(error, "offset", None)
        raise FormulaError(f"表达式语法错误，位置 {position or 'unknown'}，请使用显式 * 与 **") from error
    nodes = list(ast.walk(tree))
    if len(nodes) > MAX_AST_NODES:
        raise FormulaError(f"表达式节点超过 {MAX_AST_NODES} 个限制")
    allowed = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name,
               ast.Load, ast.Constant, ast.Add, ast.Sub, ast.Mult, ast.Div,
               ast.Pow, ast.Mod, ast.UAdd, ast.USub)
    for node in nodes:
        if not isinstance(node, allowed):
            raise FormulaError(f"不允许的表达式节点 {type(node).__name__}，位置 {getattr(node, 'col_offset', 0) + 1}")
        if isinstance(node, ast.Constant):
            _finite_number(node.value, "常量")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
                raise FormulaError("不允许的函数调用，仅支持 exp/log/log10/sqrt/sin/cos/tan/abs")
            arities = {1, 2} if node.func.id == "log" else {1}
            if node.keywords or len(node.args) not in arities:
                raise FormulaError(f"函数 {node.func.id} 的参数个数或关键字参数非法")
    return tree


def _check_unknowns(tree: ast.Expression, known: Mapping[str, Any], context: str) -> None:
    function_nodes = {id(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)}
    names = sorted((node for node in ast.walk(tree) if isinstance(node, ast.Name)),
                   key=lambda node: (node.lineno, node.col_offset))
    unknown = list(dict.fromkeys(node.id for node in names
                                if id(node) not in function_nodes
                                and node.id not in CONSTANTS and node.id not in known))
    if unknown:
        raise UnknownSymbolError(unknown, context)


def _constant_fraction(node: ast.AST) -> Fraction:
    """精确读取幂指数中的常量四则运算，避免分数指数的浮点误差。"""
    if isinstance(node, ast.Constant):
        return Fraction(str(node.value))
    if isinstance(node, ast.UnaryOp):
        value = _constant_fraction(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        left = _constant_fraction(node.left)
        right = _constant_fraction(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            if not right:
                raise FormulaError("幂指数中的除零错误")
            return left / right
    raise FormulaError("有量纲底数的幂指数需要数值常量或由 + - * / 构成的简单分数")


def dimension_of_expression(expression: str, symbol_dims: Mapping[str, str]) -> Dimension:
    """按显式符号量纲表推导表达式量纲，未知量和非法加减均抛出 FormulaError。"""
    if not isinstance(symbol_dims, Mapping):
        raise FormulaError("symbol_dims 必须为符号到量纲字符串的映射")
    dimensions: dict[str, Dimension] = {}
    for name, text in symbol_dims.items():
        if not isinstance(name, str) or not name.isidentifier():
            raise FormulaError("量纲表符号须为有效标识符")
        dimensions[name] = parse_dimension(text)
        if name in CONSTANTS and dimensions[name]:
            raise FormulaError(f"常量 {name} 的量纲必须为 dimensionless")
    tree = _parse_expression(expression)
    _check_unknowns(tree, dimensions, "量纲表缺少")

    def visit(node: ast.AST) -> Dimension:
        if isinstance(node, ast.Constant):
            return {}
        if isinstance(node, ast.Name):
            return {} if node.id in CONSTANTS else dimensions[node.id]
        if isinstance(node, ast.UnaryOp):
            return visit(node.operand)
        if isinstance(node, ast.Call):
            arguments = [visit(argument) for argument in node.args]
            name = node.func.id
            if name == "sqrt":
                return _power_dimension(arguments[0], Fraction(1, 2))
            if name == "abs":
                return arguments[0]
            if any(arguments):
                raise FormulaError(f"函数 {name} 的参数须为 dimensionless")
            return {}
        if isinstance(node, ast.BinOp):
            left = visit(node.left)
            right = visit(node.right)
            if isinstance(node.op, ast.Mult):
                return _combine_dimensions(left, right, 1)
            if isinstance(node.op, ast.Div):
                return _combine_dimensions(left, right, -1)
            if isinstance(node.op, ast.Pow):
                if right:
                    raise FormulaError("幂指数须为 dimensionless")
                if not left:
                    return {}
                power = _constant_fraction(node.right)
                if abs(power) > MAX_POWER:
                    raise FormulaError(f"幂指数绝对值超过 {MAX_POWER} 限制")
                return _power_dimension(left, power)
            if left != right:
                operator_name = type(node.op).__name__
                raise FormulaError(f"加减或余数运算 {operator_name} 的量纲不一致，"
                                   f"左侧 {format_dimension(left)}，右侧 {format_dimension(right)}")
            return left
        raise FormulaError(f"无法推导节点 {type(node).__name__} 的量纲")

    return visit(tree.body)


def check_dimensions(lhs_dim: str, rhs_expr: str, symbol_dims: Mapping[str, str]) -> dict[str, str]:
    """比较左侧声明量纲与右侧表达式，返回 pass/fail 及规范化的两侧量纲。"""
    left = parse_dimension(lhs_dim)
    right = dimension_of_expression(rhs_expr, symbol_dims)
    return {"status": "pass" if left == right else "fail",
            "lhs": format_dimension(left), "rhs": format_dimension(right),
            "expression": rhs_expr}


def safe_eval(expression: str, values: Mapping[str, int | float] | None = None) -> float:
    """通过 AST 白名单递归求有限实数值，支持指定算符、常量和数学函数。"""
    if values is None:
        values = {}
    if not isinstance(values, Mapping):
        raise FormulaError("values 必须为变量到有限实数的映射")
    numbers: dict[str, float] = {}
    for name, value in values.items():
        if not isinstance(name, str) or not name.isidentifier():
            raise FormulaError("数值表变量须为有效标识符")
        if name in CONSTANTS or name in FUNCTIONS:
            raise FormulaError(f"{name} 为保留常量或函数名")
        numbers[name] = _finite_number(value, f"变量 {name}")
    tree = _parse_expression(expression)
    _check_unknowns(tree, numbers, "数值表缺少")

    def visit(node: ast.AST) -> float:
        if isinstance(node, ast.Constant):
            return _finite_number(node.value, "常量")
        if isinstance(node, ast.Name):
            return CONSTANTS[node.id] if node.id in CONSTANTS else numbers[node.id]
        if isinstance(node, ast.UnaryOp):
            value = visit(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.Call):
            return _finite_number(FUNCTIONS[node.func.id](*(visit(arg) for arg in node.args)), "函数结果")
        if isinstance(node, ast.BinOp):
            left = visit(node.left)
            right = visit(node.right)
            if isinstance(node.op, ast.Add):
                result = left + right
            elif isinstance(node.op, ast.Sub):
                result = left - right
            elif isinstance(node.op, ast.Mult):
                result = left * right
            elif isinstance(node.op, ast.Div):
                result = left / right
            elif isinstance(node.op, ast.Mod):
                result = left % right
            else:
                if abs(right) > MAX_POWER:
                    raise FormulaError(f"幂指数绝对值超过 {MAX_POWER} 限制")
                result = left ** right
            return _finite_number(result, "计算结果")
        raise FormulaError(f"无法计算节点 {type(node).__name__}")

    try:
        return visit(tree.body)
    except ZeroDivisionError as error:
        raise FormulaError("数值计算除零，请检查分母及零的负指数") from error
    except OverflowError as error:
        raise FormulaError("数值计算溢出，结果超出有限浮点范围") from error
    except ValueError as error:
        if isinstance(error, FormulaError):
            raise
        raise FormulaError(f"数值域错误 {error}") from error


def _json_object(text: str, label: str) -> dict[str, Any]:
    def reject_constant(token: str) -> Any:
        raise FormulaError(f"{label} 的 JSON 非法，{token} 不是有限数值")

    def unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise FormulaError(f"{label} 的 JSON 包含重复键 {key}")
            result[key] = value
        return result

    try:
        result = json.loads(text, parse_constant=reject_constant, object_pairs_hook=unique_keys)
    except json.JSONDecodeError as error:
        raise FormulaError(f"{label} JSON 解析失败，位置 {error.pos + 1}，{error.msg}") from error
    if not isinstance(result, dict):
        raise FormulaError(f"{label} 必须是 JSON 对象")
    return result


def _cli_number(text: str, label: str, nonnegative: bool = False) -> float:
    try:
        value = float(text)
    except ValueError as error:
        raise FormulaError(f"{label}必须是有限实数") from error
    number = _finite_number(value, label)
    if nonnegative and number < 0:
        raise FormulaError(f"{label}不能为负数")
    return number


def _reconcile(reported: float | None, computed: float | None,
               tolerance: float | None, message: str | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "reported": reported, "computed": computed, "abs_error": None,
        "rel_error": None, "verdict": "undetermined", "tolerance": tolerance,
    }
    if message is not None:
        result["message"] = message
        return result
    if computed is None:
        result["message"] = "数值求值失败，无法对账"
        return result
    difference = abs(computed - reported)
    if math.isfinite(difference):
        result["abs_error"] = difference
    else:
        result["message"] = "绝对误差超出有限浮点范围"
        result["verdict"] = "mismatch"
        return result
    if reported == 0:
        result["rel_error_note"] = "reported 为 0，rel_error 未定义"
        result["note"] = result["rel_error_note"]
        result["verdict"] = "match" if difference == 0 else "mismatch"
        return result
    relative_error = difference / abs(reported)
    if math.isfinite(relative_error):
        result["rel_error"] = relative_error
    else:
        result["rel_error_note"] = "rel_error 超出有限浮点范围"
    result["verdict"] = "match" if relative_error <= tolerance else "mismatch"
    return result


def _sensitivity(expression: str, values: dict[str, Any] | None,
                 computed: float | None, names_text: str,
                 evaluation_error: str | None = None) -> dict[str, Any]:
    relative_step = 1e-6
    zero_step = 1e-6
    variables: dict[str, dict[str, Any]] = {}
    for raw_name in names_text.split(","):
        name = raw_name.strip()
        entry: dict[str, Any] = {"status": "error"}
        if not name or not name.isidentifier():
            entry["message"] = f"变量名 {name!r} 不是有效标识符"
        elif values is None:
            entry["message"] = evaluation_error or "数值表不可用"
        elif name not in values:
            entry["message"] = f"变量 {name} 不在 values 中"
        elif computed is None:
            entry["message"] = evaluation_error or "基准表达式求值失败"
        else:
            try:
                value = _finite_number(values[name], f"变量 {name}")
                step = abs(value) * relative_step if value != 0 else zero_step
                if step == 0 or value + step == value or value - step == value:
                    raise FormulaError(f"变量 {name} 的有限差分步长无法表示")
                plus_values = dict(values)
                minus_values = dict(values)
                plus_values[name] = value + step
                minus_values[name] = value - step
                plus_result = safe_eval(expression, plus_values)
                minus_result = safe_eval(expression, minus_values)
                derivative = _finite_number(
                    (plus_result - minus_result) / (2 * step), f"变量 {name} 的偏导近似"
                )
                entry.update({"status": "pass", "step": step, "derivative": derivative})
                if value == 0 or computed == 0:
                    causes = []
                    if value == 0:
                        causes.append("x=0")
                    if computed == 0:
                        causes.append("f=0")
                    entry["elasticity"] = None
                    entry["elasticity_note"] = "elasticity 未定义：" + "、".join(causes)
                else:
                    elasticity = (value / computed) * derivative
                    if math.isfinite(elasticity):
                        entry["elasticity"] = elasticity
                    else:
                        entry["elasticity"] = None
                        entry["elasticity_note"] = "elasticity 超出有限浮点范围"
            except FormulaError as error:
                entry["message"] = str(error)
        variables[name] = entry
    return {
        "method": "central_difference",
        "method_description": "(f(x+h)-f(x-h))/(2h)",
        "step": {"relative": relative_step, "zero_absolute": zero_step},
        "relative_step": relative_step,
        "zero_absolute_step": zero_step,
        "variables": variables,
    }


def _markdown(report: dict[str, Any]) -> str:
    """生成与 JSON 同源的简洁人读报告。"""
    lines = ["# 公式检查", "", "## 符号列表", "",
             json.dumps(report["symbols"], ensure_ascii=False), "", report["normalization"],
             "", "## 括号检查", "", report["brackets"]["status"]]
    for error in report["brackets"].get("errors", []):
        lines.extend(["", f"- {error['type']}，{error['message']}"])
    lines.extend(["", "## 量纲检查", "", report["dimensions"]["status"]])
    dimensions = report["dimensions"]
    if "lhs" in dimensions:
        lines.extend(["", f"左侧 `{dimensions['lhs']}`，右侧 `{dimensions['rhs']}`",
                      "", f"表达式 `{dimensions['expression']}`"])
    lines.extend(["", "## 数值结果", "", report["numeric"]["status"]])
    if "value" in report["numeric"]:
        lines.extend(["", f"`{report['numeric']['expression']}` = `{report['numeric']['value']!r}`"])
    reconciliation = report["numeric"].get("reconciliation")
    if reconciliation is not None:
        lines.extend(["", "对账：" + json.dumps(reconciliation, ensure_ascii=False, allow_nan=False)])
    sensitivity = report.get("sensitivity")
    if sensitivity is not None:
        lines.extend(["", "## 数值敏感度"])
        lines.append(f"方法 `{sensitivity['method']}`（{sensitivity['method_description']}），步长 `{json.dumps(sensitivity['step'], ensure_ascii=False)}`")
        for name, result in sensitivity["variables"].items():
            lines.append(f"- `{name}`：{json.dumps(result, ensure_ascii=False, allow_nan=False)}")
    if report["errors"]:
        lines.extend(["", "## 错误", ""])
        lines.extend(f"- {error}" for error in report["errors"])
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """执行 CLI，失败时保留结构化报告并将可读错误写入 stderr。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--formula", help="LaTeX 或纯文本展示公式，仅做符号和括号检查")
    parser.add_argument("--lhs-dim", help="左侧量纲，例如 'M L^2 T^-2'")
    parser.add_argument("--rhs-expr", help="显式乘法和 ** 幂运算的右侧表达式")
    parser.add_argument("--symbol-dims", help='JSON 量纲表，例如 {"m":"M","c":"L T^-1"}')
    parser.add_argument("--expr", help="待数值求值的安全实数表达式")
    parser.add_argument("--values", help="JSON 数值表，--expr 存在时可省略为空对象")
    parser.add_argument("--reported", help="论文或来源报告的数值，用于与计算值对账")
    parser.add_argument("--tolerance", help="相对容差，默认 0.01；须与 --reported 配合")
    parser.add_argument("--sensitivity", help="逗号分隔的变量名，计算中心差分偏导与弹性")
    parser.add_argument("--format", choices=("markdown", "json", "both"), default="both",
                        help="默认 both，先 Markdown 后 JSON 代码块")
    arguments = parser.parse_args(argv)
    dimension_options = (arguments.lhs_dim, arguments.rhs_expr, arguments.symbol_dims)
    if any(option is not None for option in dimension_options) and not all(
            option is not None for option in dimension_options):
        parser.error("--lhs-dim、--rhs-expr、--symbol-dims 必须同时提供")
    if arguments.values is not None and arguments.expr is None:
        parser.error("--values 需要配合 --expr")
    if (arguments.formula is None and arguments.rhs_expr is None and arguments.expr is None
            and arguments.reported is None and arguments.tolerance is None
            and arguments.sensitivity is None):
        parser.error("至少提供 --formula、完整量纲参数或 --expr 中的一项")
    report: dict[str, Any] = {
        "formula": arguments.formula, "symbols": [], "normalization": NORMALIZATION_NOTE,
        "brackets": {"status": "not_requested", "errors": []},
        "dimensions": {"status": "not_requested"},
        "numeric": {"status": "not_requested"}, "errors": [],
    }
    if arguments.formula is not None:
        try:
            report["symbols"] = extract_symbols(arguments.formula)
            report["brackets"] = check_brackets(arguments.formula)
            report["errors"].extend(error["message"] for error in report["brackets"]["errors"])
        except FormulaError as error:
            report["brackets"]["status"] = "error"
            report["errors"].append(str(error))
    if arguments.rhs_expr is not None:
        try:
            dimensions = _json_object(arguments.symbol_dims, "--symbol-dims")
            report["dimensions"] = check_dimensions(arguments.lhs_dim, arguments.rhs_expr, dimensions)
            if report["dimensions"]["status"] == "fail":
                report["errors"].append("两侧量纲不一致，左侧 " + report["dimensions"]["lhs"]
                                        + "，右侧 " + report["dimensions"]["rhs"])
        except FormulaError as error:
            report["dimensions"] = {"status": "error", "message": str(error)}
            if isinstance(error, UnknownSymbolError):
                report["dimensions"]["unknown"] = error.unknown
            report["errors"].append(str(error))
    if arguments.expr is not None:
        values: dict[str, Any] | None = None
        result: float | None = None
        evaluation_error: str | None = None
        try:
            values = _json_object(arguments.values or "{}", "--values")
            result = safe_eval(arguments.expr, values)
            report["numeric"] = {"status": "pass", "expression": arguments.expr,
                                 "values": values, "value": result}
        except FormulaError as error:
            evaluation_error = str(error)
            report["numeric"] = {"status": "error", "message": str(error)}
            if isinstance(error, UnknownSymbolError):
                report["numeric"]["unknown"] = error.unknown
            report["errors"].append(str(error))
        reported: float | None = None
        tolerance: float | None = 0.01
        reported_error: str | None = None
        tolerance_error: str | None = None
        if arguments.reported is not None:
            try:
                reported = _cli_number(arguments.reported, "--reported")
            except FormulaError as error:
                reported_error = str(error)
                report["errors"].append(reported_error)
        if arguments.tolerance is not None:
            try:
                tolerance = _cli_number(arguments.tolerance, "--tolerance", nonnegative=True)
            except FormulaError as error:
                tolerance = None
                tolerance_error = str(error)
                report["errors"].append(tolerance_error)
        if arguments.tolerance is not None and arguments.reported is None:
            report["errors"].append("--tolerance 需要配合 --reported")
        if arguments.reported is not None:
            if reported_error or tolerance_error:
                report["numeric"]["reconciliation"] = _reconcile(
                    reported, result, tolerance, reported_error or tolerance_error
                )
            else:
                reconciliation = _reconcile(reported, result, tolerance)
                report["numeric"]["reconciliation"] = reconciliation
                if reconciliation["verdict"] == "mismatch":
                    report["errors"].append("报告值与计算值不匹配")
        if arguments.sensitivity is not None:
            report["sensitivity"] = _sensitivity(
                arguments.expr, values, result, arguments.sensitivity, evaluation_error
            )
            for name, sensitivity in report["sensitivity"]["variables"].items():
                if sensitivity["status"] == "error":
                    report["errors"].append(
                        f"敏感度变量 {name!r} 失败：{sensitivity['message']}"
                    )
    elif arguments.reported is not None or arguments.tolerance is not None:
        reported_error = None
        tolerance_error = None
        if arguments.reported is not None:
            try:
                _cli_number(arguments.reported, "--reported")
            except FormulaError as error:
                reported_error = str(error)
                report["errors"].append(reported_error)
        if arguments.tolerance is not None:
            try:
                _cli_number(arguments.tolerance, "--tolerance", nonnegative=True)
            except FormulaError as error:
                tolerance_error = str(error)
                report["errors"].append(tolerance_error)
            if arguments.reported is None:
                report["errors"].append("--tolerance 需要配合 --reported")
        if arguments.reported is not None:
            report["errors"].append("--reported 需要配合 --expr")
    if arguments.sensitivity is not None and arguments.expr is None:
        report["sensitivity"] = {
            "method": "central_difference", "relative_step": 1e-6,
            "zero_absolute_step": 1e-6,
            "method_description": "(f(x+h)-f(x-h))/(2h)",
            "step": {"relative": 1e-6, "zero_absolute": 1e-6},
            "variables": {
                name.strip(): {"status": "error", "message": "--sensitivity 需要配合 --expr 和 --values"}
                for name in arguments.sensitivity.split(",")
            },
        }
        report["errors"].append("--sensitivity 需要配合 --expr")
    if arguments.format in {"markdown", "both"}:
        print(_markdown(report))
    if arguments.format == "both":
        print("\n## JSON\n\n```json")
    if arguments.format in {"json", "both"}:
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    if arguments.format == "both":
        print("```")
    for error in report["errors"]:
        print(f"错误 — {error}", file=sys.stderr)
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
