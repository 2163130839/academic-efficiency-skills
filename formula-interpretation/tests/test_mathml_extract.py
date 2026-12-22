import contextlib
import io
import json
import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from mathml_extract import extract, main

XML = """<article xmlns:m="http://www.w3.org/1998/Math/MathML"><body>
<m:math id="eq1"><m:mrow><m:mi>E</m:mi><m:mo>=</m:mo>
<m:mfrac><m:msup><m:mi>p</m:mi><m:mn>2</m:mn></m:msup>
<m:mrow><m:mn>2</m:mn><m:mi>m</m:mi></m:mrow></m:mfrac></m:mrow></m:math>
<math id="eq2"><msub><mi>x</mi><mi>i</mi></msub></math>
</body></article>"""
EMPTY = "<article><body><p>no formulas here</p></body></article>"

class TestMathml(unittest.TestCase):
    def _write(self, xml):
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False) as handle:
            handle.write(xml)
            return handle.name

    def _run(self, xml):
        return extract(self._write(xml))
    def test_maps_greek_and_math_symbols(self):
        xml = """<article xmlns:m="http://www.w3.org/1998/Math/MathML">
        <m:math><m:mrow><m:mi>α</m:mi><m:mi>Alpha</m:mi><m:mo>≤</m:mo>
        <m:mo>∑</m:mo><m:mtext>partial</m:mtext><m:mo>→</m:mo>
        <m:mo>×</m:mo><m:mo>⊂</m:mo><m:mi>?</m:mi></m:mrow></m:math>
        </article>"""
        formula = self._run(xml)[0]
        self.assertEqual(
            formula["latex_like"],
            r"\alpha\Alpha\le\sum\partial\rightarrow\times\subset?",
        )
        self.assertEqual(formula["symbols"], [r"\alpha", r"\Alpha", "?"])

    def test_mover_munder_and_munderover(self):
        xml = """<article xmlns:m="http://www.w3.org/1998/Math/MathML">
        <m:math><m:mrow>
          <m:mover><m:mi>x</m:mi><m:mo>&#x0302;</m:mo></m:mover>
          <m:munder><m:mi>x</m:mi><m:mi>i</m:mi></m:munder>
          <m:munderover><m:mi>x</m:mi><m:mi>i</m:mi><m:mo>&#x0307;</m:mo></m:munderover>
        </m:mrow></m:math></article>"""
        self.assertEqual(
            self._run(xml)[0]["latex_like"],
            r"\hat{x}\underset{i}{x}\underset{i}{\dot{x}}",
        )

    def test_mfenced_custom_brackets_and_separators(self):
        xml = """<article xmlns:m="http://www.w3.org/1998/Math/MathML">
        <m:math><m:mfenced open="[" close="]" separators=";|">
          <m:mi>a</m:mi><m:mi>b</m:mi><m:mi>c</m:mi>
        </m:mfenced></m:math></article>"""
        self.assertEqual(self._run(xml)[0]["latex_like"], "[a;b|c]")

    def test_mtable_renders_matrix_environment(self):
        xml = """<article xmlns:m="http://www.w3.org/1998/Math/MathML">
        <m:math><m:mtable><m:mtr><m:mtd><m:mi>a</m:mi></m:mtd>
        <m:mtd><m:mi>b</m:mi></m:mtd></m:mtr><m:mtr>
        <m:mtd><m:mi>c</m:mi></m:mtd><m:mtd><m:mi>d</m:mi></m:mtd>
        </m:mtr></m:mtable></m:math></article>"""
        self.assertEqual(
            self._run(xml)[0]["latex_like"],
            r"\begin{matrix}a & b\\c & d\end{matrix}",
        )

    def test_ancestor_id_and_math_attributes(self):
        xml = """<article xmlns:m="http://www.w3.org/1998/Math/MathML">
        <equation xml:id="eq-wrapper"><m:math alttext="x^2" display="block">
          <m:msup><m:mi>x</m:mi><m:mn>2</m:mn></m:msup>
        </m:math></equation></article>"""
        formula = self._run(xml)[0]
        self.assertEqual(formula["source_id"], "eq-wrapper")
        self.assertEqual(formula["alttext"], "x^2")
        self.assertEqual(formula["display"], "block")

    def test_symbols_are_deduplicated_in_order(self):
        xml = """<article xmlns:m="http://www.w3.org/1998/Math/MathML">
        <m:math><m:mrow><m:mi>α</m:mi><m:mi>x</m:mi><m:mi>α</m:mi>
        <m:mi>x</m:mi><m:mi>α</m:mi></m:mrow></m:math></article>"""
        self.assertEqual(self._run(xml)[0]["symbols"], [r"\alpha", "x"])

    def test_unknown_tag_and_merror_are_warnings(self):
        xml = """<article xmlns:m="http://www.w3.org/1998/Math/MathML">
        <m:math><m:mrow><m:mi>x</m:mi><m:unknown><m:mi>y</m:mi></m:unknown>
        <m:merror><m:mtext>bad</m:mtext></m:merror></m:mrow></m:math></article>"""
        formula = self._run(xml)[0]
        self.assertIn("unrecognized tag: unknown", formula["warnings"])
        self.assertIn("merror element encountered", formula["warnings"])
        self.assertIn("xybad", formula["latex_like"])

    def test_cross_file_duplicate_marking_and_summary(self):
        first_path = self._write(
            '<article><math id="eq"><mi>x</mi><mo>=</mo><mn>1</mn></math></article>'
        )
        second_path = self._write(
            '<article><math id="eq"><mi>x</mi><mo>=</mo><mn>1</mn></math></article>'
        )
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main([first_path, second_path]), 0)
        payload = json.loads(output.getvalue())
        self.assertEqual(payload["summary"], {"total": 2, "unique": 1})
        self.assertNotIn("duplicate_of", payload["files"][0]["formulas"][0])
        self.assertEqual(
            payload["files"][1]["formulas"][0]["duplicate_of"]["source_file"],
            first_path,
        )

    def test_extracts_both(self):
        r = self._run(XML)
        self.assertEqual(len(r), 2)
        self.assertEqual(r[0]["source_id"], "eq1")
        self.assertIn("\\frac", r[0]["latex_like"])
        self.assertIn("^{2}", r[0]["latex_like"])
        self.assertEqual(r[1]["latex_like"], "{x}_{i}")
    def test_no_formula_empty(self):
        self.assertEqual(self._run(EMPTY), [])

if __name__ == "__main__": unittest.main()
