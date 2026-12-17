"""MathML rendering, source metadata, warnings, and empty-file behavior."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from mathml_extract import extract


XML = """<article xmlns:m="http://www.w3.org/1998/Math/MathML"><body>
<m:math id="eq1"><m:mrow><m:mi>E</m:mi><m:mo>=</m:mo>
<m:mfrac><m:msup><m:mi>p</m:mi><m:mn>2</m:mn></m:msup>
<m:mrow><m:mn>2</m:mn><m:mi>m</m:mi></m:mrow></m:mfrac></m:mrow></m:math>
<math id="eq2"><msub><mi>x</mi><mi>i</mi></msub></math>
</body></article>"""

NESTED_XML = """<math id="nested-1">
<mrow><mi>y</mi><mo>=</mo><mfrac>
  <mrow><msubsup><mi>x</mi><mi>i</mi><mn>2</mn></msubsup><mo>+</mo><mfrac><mi>c</mi><mi>d</mi></mfrac></mrow>
  <msqrt><mrow><mi>a</mi><mo>+</mo><mroot><mi>b</mi><mn>3</mn></mroot></mrow></msqrt>
</mfrac></mrow></math>"""

LIMITS_XML = """<math id="limits-1"><mrow>
<munderover><mo>&sum;</mo><mrow><mi>i</mi><mo>=</mo><mn>1</mn></mrow><mi>n</mi></munderover>
<msub><mi>a</mi><mi>i</mi></msub><mo>+</mo>
<munderover><mo>&int;</mo><mn>0</mn><mi>&infin;</mi></munderover><mi>f</mi><mi>x</mi>
</mrow></math>"""

ENTITY_XML = """<math id="entities-1"><mrow>
<mi>&alpha;</mi><mo>+</mo><mi>&varepsilon;</mi><mo>+</mo><mi>&Alpha;</mi><mo>+</mo>
<mi>&Beta;</mi><mo>+</mo><mi>&Gamma;</mi><mo>+</mo><mi>&partial;</mi>
<mo>+</mo><mi>&nabla;</mi><mo>+</mo><mo>&sum;</mo><mo>+</mo><mo>&int;</mo>
<mo>+</mo><mo>&approx;</mo><mo>+</mo><mo>&le;</mo><mo>+</mo><mo>&ge;</mo>
<mo>+</mo><mo>&PlusMinus;</mo><mo>+</mo><mo>&CenterDot;</mo><mo>+</mo><mo>&times;</mo>
</mrow></math>"""

TABLE_XML = """<math id="table-1"><mtable>
<mtr><mtd><mi>a</mi></mtd><mtd><mi>b</mi></mtd></mtr>
<mtr><mtd><mi>c</mi></mtd><mtd><mi>d</mi></mtd></mtr>
</mtable></math>"""

FENCED_XML = """<math id="fenced-1"><mfenced open="[" close="]" separators=";|">
<mi>a</mi><mi>b</mi><mi>c</mi>
</mfenced></math>"""

UNKNOWN_XML = """<math id="unknown-1"><mrow><mi>x</mi><mfoo><mi>z</mi></mfoo></mrow></math>"""
PARENT_ID_XML = """<disp-formula id="eq-parent"><math><mi>x</mi></math></disp-formula>"""
EMPTY = "<article><body><p>no formulas here</p></body></article>"


class TestMathml(unittest.TestCase):
    def _run(self, xml: str):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.xml"
            path.write_text(xml, encoding="utf-8")
            return extract(path)

    def test_extracts_both_and_preserves_source_ids(self) -> None:
        formulas = self._run(XML)
        self.assertEqual(len(formulas), 2)
        self.assertEqual(formulas[0]["source_id"], "eq1")
        self.assertIn(r"\frac", formulas[0]["latex_like"])
        self.assertIn("^{2}", formulas[0]["latex_like"])
        self.assertEqual(formulas[1]["latex_like"], "{x}_{i}")

    def test_inherits_formula_container_source_id(self) -> None:
        self.assertEqual(self._run(PARENT_ID_XML)[0]["source_id"], "eq-parent")

    def test_nested_fraction_subsup_and_roots(self) -> None:
        formula = self._run(NESTED_XML)[0]
        self.assertEqual(formula["source_id"], "nested-1")
        self.assertIn(r"\frac{{x}_{i}^{2}+\frac{c}{d}}{\sqrt{a+\sqrt[3]{b}}}", formula["latex_like"])
        self.assertEqual(formula["structure_counts"]["mfrac"], 2)
        self.assertEqual(formula["structure_counts"]["msubsup"], 1)
        self.assertEqual(formula["structure_counts"]["mroot"], 1)
        self.assertEqual(formula["warnings"], [])

    def test_sum_and_integral_limits(self) -> None:
        formula = self._run(LIMITS_XML)[0]
        self.assertIn(r"\sum_{i=1}^{n}", formula["latex_like"])
        self.assertIn(r"\int_{0}^{\infty}", formula["latex_like"])
        self.assertEqual(formula["structure_counts"]["munderover"], 2)

    def test_named_greek_and_math_entities(self) -> None:
        rendered = self._run(ENTITY_XML)[0]["latex_like"]
        for value in (r"\alpha", r"\varepsilon", "A", "B", r"\Gamma", r"\partial", r"\nabla", r"\sum",
                      r"\int", r"\approx", r"\leq", r"\geq", r"\pm", r"\cdot", r"\times"):
            with self.subTest(value=value):
                self.assertIn(value, rendered)

    def test_mtable_rows_and_cells(self) -> None:
        formula = self._run(TABLE_XML)[0]
        self.assertEqual(formula["latex_like"], r"\begin{matrix}a & b \\ c & d\end{matrix}")
        self.assertEqual(formula["structure_counts"]["mtd"], 4)

    def test_mfenced_delimiters_and_separators(self) -> None:
        formula = self._run(FENCED_XML)[0]
        self.assertEqual(formula["latex_like"], r"\left[a;b|c\right]")
        self.assertEqual(formula["structure_counts"]["mfenced"], 1)

    def test_unknown_node_has_placeholder_and_warning(self) -> None:
        formula = self._run(UNKNOWN_XML)[0]
        self.assertIn(r"\operatorname{[unknown:mfoo]}", formula["latex_like"])
        self.assertIn("z", formula["latex_like"])
        self.assertEqual(formula["structure_counts"]["mfoo"], 1)
        self.assertEqual(formula["warnings"][0]["tag"], "mfoo")
        self.assertIn("path", formula["warnings"][0])

    def test_no_formula_empty(self) -> None:
        self.assertEqual(self._run(EMPTY), [])


if __name__ == "__main__":
    unittest.main()
