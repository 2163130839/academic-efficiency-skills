import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from mathml_extract import extract

XML = """<article xmlns:m="http://www.w3.org/1998/Math/MathML"><body>
<m:math id="eq1"><m:mrow><m:mi>E</m:mi><m:mo>=</m:mo>
<m:mfrac><m:msup><m:mi>p</m:mi><m:mn>2</m:mn></m:msup>
<m:mrow><m:mn>2</m:mn><m:mi>m</m:mi></m:mrow></m:mfrac></m:mrow></m:math>
<math id="eq2"><msub><mi>x</mi><mi>i</mi></msub></math>
</body></article>"""
EMPTY = "<article><body><p>no formulas here</p></body></article>"

class TestMathml(unittest.TestCase):
    def _run(self, xml):
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False) as f:
            f.write(xml); path = f.name
        return extract(path)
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
