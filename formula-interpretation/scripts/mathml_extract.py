#!/usr/bin/env python3
"""Extract MathML formulas from publisher XML while preserving structure and IDs.

Usage: mathml_extract.py FILE.xml [FILE2.xml ...]
Output JSON remains a list of per-file records containing formulas with
source_file, source_id, latex_like, structure_counts, and text. Warnings record
nodes that could not be rendered faithfully. The implementation uses only the
Python standard library and does not fetch external entities or resources.
"""

from __future__ import annotations

import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any


GREEK_ENTITIES = {
    "alpha": "α", "Alpha": "Α", "beta": "β", "Beta": "Β",
    "gamma": "γ", "Gamma": "Γ", "delta": "δ", "Delta": "Δ",
    "epsilon": "ε", "Epsilon": "Ε", "varepsilon": "ϵ", "epsiv": "ϵ",
    "zeta": "ζ", "Zeta": "Ζ", "eta": "η", "Eta": "Η",
    "theta": "θ", "Theta": "Θ", "vartheta": "ϑ", "thetasym": "ϑ", "thetav": "ϑ",
    "iota": "ι", "Iota": "Ι", "kappa": "κ", "Kappa": "Κ",
    "varkappa": "ϰ", "kappav": "ϰ", "lambda": "λ", "Lambda": "Λ", "mu": "μ",
    "Mu": "Μ", "nu": "ν", "Nu": "Ν", "xi": "ξ", "Xi": "Ξ",
    "omicron": "ο", "Omicron": "Ο", "pi": "π", "Pi": "Π",
    "varpi": "ϖ", "piv": "ϖ", "rho": "ρ", "Rho": "Ρ", "varrho": "ϱ", "rhov": "ϱ",
    "sigma": "σ", "Sigma": "Σ", "varsigma": "ς", "sigmaf": "ς", "tau": "τ",
    "Tau": "Τ", "upsilon": "υ", "Upsilon": "Υ", "phi": "φ",
    "Phi": "Φ", "varphi": "ϕ", "phiv": "ϕ", "chi": "χ", "Chi": "Χ",
    "psi": "ψ", "Psi": "Ψ", "omega": "ω", "Omega": "Ω",
}

MATH_ENTITIES = {
    "part": "∂", "partial": "∂", "PartialD": "∂", "nabla": "∇", "sum": "∑",
    "prod": "∏", "int": "∫", "infin": "∞", "infty": "∞",
    "approx": "≈", "asymp": "≈", "le": "≤", "leq": "≤",
    "ge": "≥", "geq": "≥", "PlusMinus": "±", "plusmn": "±",
    "CenterDot": "·", "middot": "·", "times": "×",
    "InvisibleTimes": "\u2062", "InvisibleComma": "\u2063",
    "minus": "−", "ne": "≠", "equiv": "≡", "propto": "∝",
    "radic": "√", "rightarrow": "→", "RightArrow": "→",
    "larr": "←", "rarr": "→", "harr": "↔", "hellip": "…",
}

ENTITY_MAP = {**GREEK_ENTITIES, **MATH_ENTITIES}
GREEK_LATEX = {
    "α": r"\alpha", "Α": "A", "β": r"\beta", "Β": "B",
    "γ": r"\gamma", "Γ": r"\Gamma", "δ": r"\delta", "Δ": r"\Delta",
    "ε": r"\epsilon", "Ε": "E", "ϵ": r"\varepsilon",
    "ζ": r"\zeta", "Ζ": "Z", "η": r"\eta", "Η": "H",
    "θ": r"\theta", "Θ": r"\Theta", "ϑ": r"\vartheta",
    "ι": r"\iota", "Ι": "I", "κ": r"\kappa", "Κ": "K",
    "ϰ": r"\varkappa", "λ": r"\lambda", "Λ": r"\Lambda",
    "μ": r"\mu", "Μ": "M", "ν": r"\nu", "Ν": "N",
    "ξ": r"\xi", "Ξ": r"\Xi", "ο": "o", "Ο": "O",
    "π": r"\pi", "Π": r"\Pi", "ϖ": r"\varpi", "ρ": r"\rho",
    "Ρ": "P", "ϱ": r"\varrho", "σ": r"\sigma", "Σ": r"\Sigma",
    "ς": r"\varsigma", "τ": r"\tau", "Τ": "T",
    "υ": r"\upsilon", "Υ": r"\Upsilon", "φ": r"\phi", "Φ": r"\Phi",
    "ϕ": r"\varphi", "χ": r"\chi", "Χ": "X", "ψ": r"\psi",
    "Ψ": r"\Psi", "ω": r"\omega", "Ω": r"\Omega",
}
OPERATOR_LATEX = {
    "∂": r"\partial", "∇": r"\nabla", "∑": r"\sum", "∏": r"\prod",
    "∫": r"\int", "∞": r"\infty", "≈": r"\approx", "≤": r"\leq",
    "≥": r"\geq", "±": r"\pm", "∓": r"\mp", "·": r"\cdot",
    "×": r"\times", "−": "-", "≠": r"\ne", "≡": r"\equiv",
    "∝": r"\propto", "→": r"\to", "←": r"\leftarrow", "↔": r"\leftrightarrow",
    "√": r"\sqrt", "⁡": "", "⁢": r"\,", "⁣": "",
}
TOKEN_REPLACEMENTS = {**GREEK_LATEX, **OPERATOR_LATEX}
LIMIT_OPERATORS = {"∑": r"\sum", "∏": r"\prod", "∫": r"\int", "∮": r"\oint"}


def _local(tag: str) -> str:
    """Return an XML local name regardless of namespace notation."""
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag.rsplit(":", 1)[-1]


def _escape_delimiter(value: str) -> str:
    return {"{": r"\{", "}": r"\}", "|": r"\lvert", "‖": r"\Vert"}.get(value, value)


def _render_token(text: str) -> str:
    return "".join(TOKEN_REPLACEMENTS.get(character, character) for character in text)


def _meaningful_text(text: str | None) -> str:
    if not text or not text.strip():
        return ""
    return re.sub(r"\s+", " ", text.strip())


def _sequence(node: ET.Element, render_child: Any) -> str:
    pieces = [_meaningful_text(node.text)]
    for child in node:
        pieces.append(render_child(child))
        pieces.append(_meaningful_text(child.tail))
    return "".join(pieces)


def _render(node: ET.Element, warnings: list[dict[str, str]] | None = None,
            path: str = "math") -> str:
    """Render a MathML subtree, recording every unsupported or malformed node."""
    if warnings is None:
        warnings = []
    tag = _local(node.tag)
    kids = list(node)
    render_child = lambda child, index: _render(child, warnings, f"{path}/{_local(child.tag)}[{index}]")

    if tag in ("mi", "mn", "mo", "mtext"):
        token = _render_token(_meaningful_text(node.text))
        if kids:
            warnings.append({"tag": tag, "path": path,
                             "message": f"{tag} 含有子节点，已保留子内容供人工核对"})
            token += _sequence(node, lambda child: render_child(child, list(node).index(child) + 1))
        return token
    if tag == "mspace":
        if kids:
            warnings.append({"tag": tag, "path": path,
                             "message": "mspace 含有非预期子节点，已保留子内容供人工核对"})
            return r"\," + _sequence(
                node, lambda child: render_child(child, list(node).index(child) + 1))
        return r"\,"
    if tag == "mfrac" and len(kids) == 2:
        return r"\frac{%s}{%s}" % (render_child(kids[0], 1), render_child(kids[1], 2))
    if tag == "msup" and len(kids) == 2:
        return "{%s}^{%s}" % (render_child(kids[0], 1), render_child(kids[1], 2))
    if tag == "msub" and len(kids) == 2:
        return "{%s}_{%s}" % (render_child(kids[0], 1), render_child(kids[1], 2))
    if tag == "msubsup" and len(kids) == 3:
        return "{%s}_{%s}^{%s}" % tuple(render_child(child, index)
                                         for index, child in enumerate(kids, 1))
    if tag == "msqrt":
        return r"\sqrt{%s}" % _sequence(node, lambda child: render_child(child, list(node).index(child) + 1))
    if tag == "mroot" and len(kids) == 2:
        return r"\sqrt[%s]{%s}" % (render_child(kids[1], 2), render_child(kids[0], 1))
    if tag == "mfenced":
        opening = _escape_delimiter(node.attrib.get("open", "("))
        closing = _escape_delimiter(node.attrib.get("close", ")"))
        separators = node.attrib.get("separators", ",")
        values = [render_child(child, index) for index, child in enumerate(kids, 1)]
        if len(values) > 1 and len(separators) > 1:
            joined = values[0]
            for index, value in enumerate(values[1:]):
                joined += separators[min(index, len(separators) - 1)] + value
        else:
            joined = (separators[0] if separators else ",").join(values)
        return r"\left%s%s\right%s" % (opening, joined, closing)
    if tag in ("munder", "mover", "munderover"):
        expected = {"munder": 2, "mover": 2, "munderover": 3}[tag]
        if len(kids) == expected:
            base = render_child(kids[0], 1)
            operator_text = _meaningful_text(kids[0].text or "") if _local(kids[0].tag) == "mo" else ""
            operator = LIMIT_OPERATORS.get(operator_text)
            if operator:
                if tag == "munder":
                    return "%s_{%s}" % (operator, render_child(kids[1], 2))
                if tag == "mover":
                    return "%s^{%s}" % (operator, render_child(kids[1], 2))
                return "%s_{%s}^{%s}" % (operator, render_child(kids[1], 2),
                                            render_child(kids[2], 3))
            if tag == "munder":
                return r"\underset{%s}{%s}" % (render_child(kids[1], 2), base)
            if tag == "mover":
                return r"\overset{%s}{%s}" % (render_child(kids[1], 2), base)
            return r"\underset{%s}{\overset{%s}{%s}}" % (
                render_child(kids[1], 2), render_child(kids[2], 3), base)
    if tag == "mtable":
        rows = []
        for row_index, row in enumerate(kids, 1):
            if _local(row.tag) not in {"mtr", "mlabeledtr"}:
                warnings.append({"tag": _local(row.tag), "path": f"{path}/{_local(row.tag)}[{row_index}]",
                                 "message": "mtable 中出现非 mtr/mlabeledtr 子节点"})
                rows.append(_render(row, warnings, f"{path}/{_local(row.tag)}[{row_index}]"))
                continue
            cells = []
            for cell_index, cell in enumerate(row, 1):
                if _local(cell.tag) != "mtd":
                    warnings.append({"tag": _local(cell.tag), "path": f"{path}/{_local(cell.tag)}[{cell_index}]",
                                     "message": "表格行中出现非 mtd 子节点"})
                cells.append(render_child(cell, cell_index))
            rows.append(" & ".join(cells))
        return r"\begin{matrix}" + r" \\ ".join(rows) + r"\end{matrix}"
    if tag in {"math", "mrow", "mstyle", "semantics", "mtd", "mtr", "mlabeledtr"}:
        return _sequence(node, lambda child: render_child(child, list(node).index(child) + 1))
    if tag in {"annotation", "annotation-xml"}:
        return ""
    if tag in {"mfrac", "msup", "msub", "msubsup", "mroot", "munder", "mover", "munderover"}:
        message = f"{tag} 子节点数为 {len(kids)}，无法按标准结构渲染"
    else:
        message = f"未识别的 MathML 节点 {tag}，已保留其子内容"
    warnings.append({"tag": tag, "path": path, "message": message})
    content = _sequence(node, lambda child: render_child(child, list(node).index(child) + 1))
    return r"\operatorname{[unknown:%s]}{%s}" % (tag, content)


def _source_id(node: ET.Element) -> str | None:
    attributes = {_local(name): value for name, value in node.attrib.items()}
    return attributes.get("id") or attributes.get("alttext")


def _formula_nodes(node: ET.Element, inherited_id: str | None = None):
    tag = _local(node.tag).lower()
    candidate_id = _source_id(node)
    if tag in {"disp-formula", "inline-formula", "formula", "equation", "math"}:
        inherited_id = candidate_id or inherited_id
    if tag == "math":
        yield node, candidate_id or inherited_id
        return
    for child in node:
        yield from _formula_nodes(child, inherited_id)


def _expand_known_entities(xml_data: bytes) -> bytes:
    """Turn known MathML names into numeric references without loading DTDs."""
    entity_reference = re.compile(rb"&([A-Za-z][A-Za-z0-9]+);")

    def replace(match: re.Match[bytes]) -> bytes:
        name = match.group(1).decode("ascii")
        value = ENTITY_MAP.get(name)
        if value is None:
            return match.group(0)
        return f"&#x{ord(value):X};".encode("ascii")

    return entity_reference.sub(replace, xml_data)


def extract(path: str | Path) -> list[dict[str, Any]]:
    """Return every ``math`` element, including an empty list for no formulas."""
    xml_data = Path(path).read_bytes()
    root = ET.fromstring(_expand_known_entities(xml_data))
    formulas = []
    for node, source_id in _formula_nodes(root):
        counts = Counter(_local(element.tag) for element in node.iter())
        warnings: list[dict[str, str]] = []
        formulas.append({
            "source_file": str(path),
            "source_id": source_id,
            "latex_like": _render(node, warnings),
            "structure_counts": dict(sorted(counts.items())),
            "text": "".join(node.itertext()).strip(),
            "warnings": warnings,
        })
    return formulas


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print("usage: mathml_extract.py FILE.xml [...]", file=sys.stderr)
        return 2
    output = []
    for path in argv:
        try:
            found = extract(path)
        except Exception as error:
            output.append({"source_file": path, "error": str(error), "formulas": []})
            continue
        output.append({"source_file": path, "formula_count": len(found), "formulas": found})
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
