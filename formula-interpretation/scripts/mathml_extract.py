#!/usr/bin/env python3
"""Extract formulas from publisher XML / MathML files.

Usage: mathml_extract.py FILE.xml [FILE2.xml ...]

The JSON output is an object with a backward-compatible ``files`` list of
per-file records and a top-level ``summary`` containing ``total`` and
``unique`` formula counts. Duplicate formulas have a ``duplicate_of``
locator pointing to the first occurrence. Each formula keeps its source ID,
rendered structure, symbols, and extraction warnings. Namespaced MathML
(``m:math`` or a default namespace) and plain ``<math>`` nodes are supported.
If a file contains no formula nodes, its record has an empty ``formulas``
list; callers must treat that as missing evidence (partial /
insufficient_evidence), never invent one. Standard library only.
"""

import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter


_XML_NAMESPACE = "http://www.w3.org/XML/1998/namespace"
_XML_ID = "{%s}id" % _XML_NAMESPACE

_GREEK_NAMES = (
    "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta",
    "iota", "kappa", "lambda", "mu", "nu", "xi", "omicron", "pi", "rho",
    "sigma", "tau", "upsilon", "phi", "chi", "psi", "omega",
)
_UPPER_GREEK_NAMES = tuple(name.capitalize() for name in _GREEK_NAMES)

_SYMBOL_MAP = {
    name: "\\%s" % name
    for name in _GREEK_NAMES + _UPPER_GREEK_NAMES
}
_SYMBOL_MAP.update({
    "sum": r"\sum",
    "prod": r"\prod",
    "int": r"\int",
    "partial": r"\partial",
    "nabla": r"\nabla",
    "infty": r"\infty",
    "le": r"\le",
    "ge": r"\ge",
    "ne": r"\ne",
    "approx": r"\approx",
    "to": r"\to",
    "rightarrow": r"\rightarrow",
    "leftarrow": r"\leftarrow",
    "leftrightarrow": r"\leftrightarrow",
    "times": r"\times",
    "cdot": r"\cdot",
    "pm": r"\pm",
    "mp": r"\mp",
    "in": r"\in",
    "notin": r"\notin",
    "subset": r"\subset",
    "subseteq": r"\subseteq",
    "supset": r"\supset",
    "supseteq": r"\supseteq",
    "cup": r"\cup",
    "cap": r"\cap",
    "forall": r"\forall",
    "exists": r"\exists",
    "emptyset": r"\emptyset",
    "propto": r"\propto",
    "equiv": r"\equiv",
    "sim": r"\sim",
    "hat": r"\hat",
    "bar": r"\bar",
    "vec": r"\vec",
    "dot": r"\dot",
})

_CHAR_SYMBOL_MAP = {
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta",
    "ε": r"\epsilon", "ϵ": r"\varepsilon", "ζ": r"\zeta", "η": r"\eta",
    "θ": r"\theta", "ϑ": r"\vartheta", "ι": r"\iota", "κ": r"\kappa",
    "ϰ": r"\varkappa", "λ": r"\lambda", "μ": r"\mu", "ν": r"\nu",
    "ξ": r"\xi", "ο": r"\omicron", "π": r"\pi", "ϖ": r"\varpi",
    "ρ": r"\rho", "ϱ": r"\varrho", "σ": r"\sigma", "ς": r"\varsigma",
    "τ": r"\tau", "υ": r"\upsilon", "φ": r"\phi", "ϕ": r"\varphi",
    "χ": r"\chi", "ψ": r"\psi", "ω": r"\omega",
    "Α": r"\Alpha", "Β": r"\Beta", "Γ": r"\Gamma", "Δ": r"\Delta",
    "Ε": r"\Epsilon", "Ζ": r"\Zeta", "Η": r"\Eta", "Θ": r"\Theta",
    "Ι": r"\Iota", "Κ": r"\Kappa", "Λ": r"\Lambda", "Μ": r"\Mu",
    "Ν": r"\Nu", "Ξ": r"\Xi", "Ο": r"\Omicron", "Π": r"\Pi",
    "Ρ": r"\Rho", "Σ": r"\Sigma", "Τ": r"\Tau", "Υ": r"\Upsilon",
    "Φ": r"\Phi", "Χ": r"\Chi", "Ψ": r"\Psi", "Ω": r"\Omega",
    "∑": r"\sum", "∏": r"\prod", "∫": r"\int", "∂": r"\partial",
    "∇": r"\nabla", "∞": r"\infty", "≤": r"\le", "≥": r"\ge",
    "≠": r"\ne", "≈": r"\approx", "→": r"\rightarrow", "←": r"\leftarrow",
    "↔": r"\leftrightarrow", "⇒": r"\Rightarrow", "⇔": r"\Leftrightarrow",
    "↦": r"\mapsto", "×": r"\times", "·": r"\cdot", "⋅": r"\cdot",
    "±": r"\pm", "∓": r"\mp", "∈": r"\in", "∉": r"\notin",
    "⊂": r"\subset", "⊆": r"\subseteq", "⊃": r"\supset", "⊇": r"\supseteq",
    "∪": r"\cup", "∩": r"\cap", "∀": r"\forall", "∃": r"\exists",
    "∅": r"\emptyset", "∝": r"\propto", "≡": r"\equiv", "∼": r"\sim",
    "−": "-",
}
_NAMED_SYMBOL_PATTERN = re.compile(
    r"(?<![A-Za-z\\])(" + "|".join(
        sorted((re.escape(name) for name in _SYMBOL_MAP), key=len, reverse=True)
    ) + r")(?![A-Za-z])"
)

_ACCENT_MAP = {
    "\u0302": r"\hat",
    "^": r"\hat",
    "ˆ": r"\hat",
    "hat": r"\hat",
    r"\hat": r"\hat",
    "\u0304": r"\bar",
    "¯": r"\bar",
    "bar": r"\bar",
    r"\bar": r"\bar",
    "\u20d7": r"\vec",
    "⃗": r"\vec",
    "vec": r"\vec",
    r"\vec": r"\vec",
    "\u0307": r"\dot",
    "˙": r"\dot",
    "dot": r"\dot",
    r"\dot": r"\dot",
}

_SUPPORTED_TAGS = {
    "math", "mrow", "mstyle", "semantics", "annotation", "annotation-xml",
    "mi", "mn", "mo", "mtext", "mfrac", "msup", "msub", "msubsup",
    "msqrt", "mroot", "mover", "munder", "munderover", "mfenced",
    "mtable", "mtr", "mtd", "mspace", "mphantom", "merror", "none",
    "mprescripts",
}


def _local(tag):
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1].rsplit(":", 1)[-1]


def _map_text(value):
    """Map known MathML names and Unicode symbols, preserving unknown text."""
    text = (value or "").strip()
    if not text:
        return ""
    if text in _SYMBOL_MAP:
        return _SYMBOL_MAP[text]
    text = _NAMED_SYMBOL_PATTERN.sub(
        lambda match: _SYMBOL_MAP[match.group(0)], text
    )
    return "".join(_CHAR_SYMBOL_MAP.get(character, character) for character in text)


def _attribute(node, name):
    for attribute_name, attribute_value in node.attrib.items():
        if _local(attribute_name) == name:
            return attribute_value
    return None


def _node_id(node):
    xml_id = node.attrib.get(_XML_ID)
    if xml_id:
        return xml_id
    plain_id = node.attrib.get("id")
    if plain_id:
        return plain_id
    for attribute_name, attribute_value in node.attrib.items():
        if _local(attribute_name) == "id" and attribute_value:
            return attribute_value
    return None


def _render_text_fragment(fragment):
    if fragment and fragment.strip():
        return _map_text(fragment)
    return ""


def _render_children(node, warnings):
    pieces = [_render_text_fragment(node.text)]
    for child in node:
        pieces.append(_render(child, warnings))
        pieces.append(_render_text_fragment(child.tail))
    return "".join(pieces)


def _accent_command(node):
    raw_text = "".join(node.itertext()).strip()
    rendered_text = _map_text(raw_text)
    return _ACCENT_MAP.get(raw_text) or _ACCENT_MAP.get(rendered_text)


def _render(node, warnings):
    """Render a MathML subtree to a LaTeX-like string and collect warnings."""
    tag = _local(node.tag)
    children = list(node)

    if tag in ("mi", "mo", "mtext"):
        return _map_text(node.text or "")
    if tag == "mn":
        return (node.text or "").strip()
    if tag == "mspace":
        return " "
    if tag == "annotation":
        return ""
    if tag in ("none", "mprescripts"):
        return ""
    if tag == "merror":
        warnings.append("merror element encountered")
        return _render_children(node, warnings)
    if tag not in _SUPPORTED_TAGS:
        warnings.append("unrecognized tag: %s" % (tag or "(empty)"))
        return _render_children(node, warnings)

    if tag == "mfrac":
        if len(children) == 2:
            return r"\frac{%s}{%s}" % (
                _render(children[0], warnings), _render(children[1], warnings)
            )
        warnings.append("mfrac expects 2 children")
        return _render_children(node, warnings)
    if tag == "msup":
        if len(children) == 2:
            return "{%s}^{%s}" % (
                _render(children[0], warnings), _render(children[1], warnings)
            )
        warnings.append("msup expects 2 children")
        return _render_children(node, warnings)
    if tag == "msub":
        if len(children) == 2:
            return "{%s}_{%s}" % (
                _render(children[0], warnings), _render(children[1], warnings)
            )
        warnings.append("msub expects 2 children")
        return _render_children(node, warnings)
    if tag == "msubsup":
        if len(children) == 3:
            return "{%s}_{%s}^{%s}" % (
                _render(children[0], warnings),
                _render(children[1], warnings),
                _render(children[2], warnings),
            )
        warnings.append("msubsup expects 3 children")
        return _render_children(node, warnings)
    if tag == "msqrt":
        return r"\sqrt{%s}" % _render_children(node, warnings)
    if tag == "mroot":
        if len(children) == 2:
            return r"\sqrt[%s]{%s}" % (
                _render(children[1], warnings), _render(children[0], warnings)
            )
        warnings.append("mroot expects 2 children")
        return _render_children(node, warnings)
    if tag == "mover":
        if len(children) == 2:
            base = _render(children[0], warnings)
            accent = _accent_command(children[1])
            if accent:
                return "%s{%s}" % (accent, base)
            return r"\overset{%s}{%s}" % (
                _render(children[1], warnings), base
            )
        warnings.append("mover expects 2 children")
        return _render_children(node, warnings)
    if tag == "munder":
        if len(children) == 2:
            return r"\underset{%s}{%s}" % (
                _render(children[1], warnings), _render(children[0], warnings)
            )
        warnings.append("munder expects 2 children")
        return _render_children(node, warnings)
    if tag == "munderover":
        if len(children) == 3:
            base = _render(children[0], warnings)
            accent = _accent_command(children[2])
            if accent:
                base = "%s{%s}" % (accent, base)
            else:
                base = r"\overset{%s}{%s}" % (
                    _render(children[2], warnings), base
                )
            return r"\underset{%s}{%s}" % (
                _render(children[1], warnings), base
            )
        warnings.append("munderover expects 3 children")
        return _render_children(node, warnings)
    if tag == "mfenced":
        opening = _attribute(node, "open")
        closing = _attribute(node, "close")
        separator_text = _attribute(node, "separators")
        opening = "(" if opening is None else opening.strip()
        closing = ")" if closing is None else closing.strip()
        separator_text = "," if separator_text is None else separator_text
        separators = [character for character in separator_text if not character.isspace()]
        rendered_children = [_render(child, warnings) for child in children]
        joined = ""
        for index, rendered_child in enumerate(rendered_children):
            if index and separators:
                joined += separators[min(index - 1, len(separators) - 1)]
            joined += rendered_child
        return "%s%s%s" % (
            _map_text(opening), joined, _map_text(closing)
        )
    if tag == "mtable":
        rows = [child for child in children if _local(child.tag) == "mtr"]
        if rows:
            rendered_rows = [_render(row, warnings) for row in rows]
        else:
            rendered_rows = [_render_children(node, warnings)] if children else []
        return r"\begin{matrix}" + r"\\".join(rendered_rows) + r"\end{matrix}"
    if tag == "mtr":
        cells = [child for child in children if _local(child.tag) == "mtd"]
        if cells:
            return " & ".join(_render(cell, warnings) for cell in cells)
        return _render_children(node, warnings)
    if tag == "mphantom":
        return r"\phantom{%s}" % _render_children(node, warnings)
    if tag in ("math", "mrow", "mstyle", "semantics", "annotation-xml", "mtd"):
        return _render_children(node, warnings)
    return _render_children(node, warnings)


def _parent_map(root):
    return {
        child: parent
        for parent in root.iter()
        for child in list(parent)
    }


def _source_id(node, parents):
    current = node
    while current is not None:
        found_id = _node_id(current)
        if found_id:
            return found_id
        current = parents.get(current)
    return None


def _symbols(node):
    found = []
    seen = set()
    for element in node.iter():
        if _local(element.tag) != "mi":
            continue
        symbol = _map_text(element.text or "")
        if symbol and symbol not in seen:
            seen.add(symbol)
            found.append(symbol)
    return found


def extract(path):
    tree = ET.parse(path)
    root = tree.getroot()
    parents = _parent_map(root)
    formulas = []
    for node in root.iter():
        if _local(node.tag) != "math":
            continue
        warnings = []
        counts = Counter(_local(element.tag) for element in node.iter())
        formulas.append({
            "source_file": path,
            "source_id": _source_id(node, parents),
            "alttext": _attribute(node, "alttext"),
            "display": _attribute(node, "display"),
            "latex_like": _render(node, warnings).strip(),
            "structure_counts": dict(sorted(counts.items())),
            "text": "".join(node.itertext()).strip(),
            "symbols": _symbols(node),
            "warnings": warnings,
        })
    return formulas


def _mark_duplicates(file_records):
    first_occurrences = {}
    total = 0
    unique = 0
    for file_record in file_records:
        for formula_index, formula in enumerate(file_record.get("formulas", [])):
            total += 1
            source_id = formula.get("source_id")
            if source_id is None:
                key = (None, formula.get("latex_like"))
            else:
                key = (source_id, formula.get("latex_like"))
            first = first_occurrences.get(key)
            if first is None:
                first_occurrences[key] = {
                    "source_file": formula.get("source_file"),
                    "source_id": source_id,
                    "formula_index": formula_index,
                }
                unique += 1
            else:
                formula["duplicate_of"] = dict(first)
    return {"total": total, "unique": unique}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print("usage: mathml_extract.py FILE.xml [...FILE.xml]", file=sys.stderr)
        return 2
    file_records = []
    for path in argv:
        try:
            found = extract(path)
        except Exception as error:
            file_records.append({"source_file": path, "error": str(error),
                                 "formula_count": 0, "formulas": []})
            continue
        file_records.append({"source_file": path, "formula_count": len(found),
                             "formulas": found})
    payload = {"files": file_records, "summary": _mark_duplicates(file_records)}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
