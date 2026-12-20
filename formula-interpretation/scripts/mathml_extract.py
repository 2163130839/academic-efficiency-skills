#!/usr/bin/env python3
"""Extract formulas from publisher XML / MathML files, preserving structure and source IDs.

Usage: mathml_extract.py FILE.xml [FILE2.xml ...]
Output JSON list: {source_file, source_id, latex_like, structure_counts, text}
Handles namespaced MathML (m:math or default ns) and plain <math> nodes.
If a file contains no formula nodes, reports an empty list for it -- callers must
treat that as missing evidence (partial / insufficient_evidence), never invent one.
Standard library only.
"""
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter


def _local(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag.rsplit(":", 1)[-1]


def _render(node):
    """Render a MathML subtree to a LaTeX-like string, keeping hierarchy."""
    tag = _local(node.tag)
    kids = list(node)
    if tag in ("mi", "mn", "mo", "mtext"):
        return (node.text or "").strip()
    if tag == "mfrac" and len(kids) == 2:
        return "\\frac{%s}{%s}" % (_render(kids[0]), _render(kids[1]))
    if tag == "msup" and len(kids) == 2:
        return "{%s}^{%s}" % (_render(kids[0]), _render(kids[1]))
    if tag == "msub" and len(kids) == 2:
        return "{%s}_{%s}" % (_render(kids[0]), _render(kids[1]))
    if tag == "msubsup" and len(kids) == 3:
        return "{%s}_{%s}^{%s}" % (_render(kids[0]), _render(kids[1]), _render(kids[2]))
    if tag == "msqrt":
        return "\\sqrt{%s}" % "".join(_render(k) for k in kids)
    if tag == "mroot" and len(kids) == 2:
        return "\\sqrt[%s]{%s}" % (_render(kids[1]), _render(kids[0]))
    if tag in ("mrow", "math", "mstyle", "semantics", "annotation-xml"):
        return "".join(_render(k) for k in kids)
    if tag == "annotation":
        return ""
    return "".join(_render(k) for k in kids)


def extract(path):
    tree = ET.parse(path)
    root = tree.getroot()
    formulas = []
    for node in root.iter():
        if _local(node.tag) != "math":
            continue
        counts = Counter(_local(n.tag) for n in node.iter())
        sid = None
        for k, v in node.attrib.items():
            if _local(k) in ("id", "alttext"):
                sid = v
                break
        formulas.append({
            "source_file": path,
            "source_id": sid,
            "latex_like": _render(node),
            "structure_counts": dict(sorted(counts.items())),
            "text": "".join(node.itertext()).strip(),
        })
    return formulas


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print("usage: mathml_extract.py FILE.xml [...]", file=sys.stderr)
        return 2
    out = []
    for path in argv:
        try:
            found = extract(path)
        except Exception as e:
            out.append({"source_file": path, "error": str(e), "formulas": []})
            continue
        out.append({"source_file": path, "formula_count": len(found), "formulas": found})
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
