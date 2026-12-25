"""真实离线导出回归；所有成图与动态脚本都位于系统临时目录。"""

import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]


class ExportArtworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="artwork-tests-")
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.work = Path(cls.temporary.name)
        cls.environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                               MPLCONFIGDIR=str(cls.work / "mpl"))
        os.environ.setdefault("MPLCONFIGDIR", cls.environment["MPLCONFIGDIR"])
        spec = importlib.util.spec_from_file_location("tested_exporter", ROOT / "export_artwork.py")
        cls.exporter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.exporter)
        cls.base = {}
        for label in ("a-tiff", "b-pdf", "c-eps-outline"):
            requirement = json.loads((ROOT / "examples" / f"requirement-{label}.json").read_text())
            cls.base[label] = cls.run_export(label, requirement)

    @classmethod
    def run_export(cls, label, requirement, source=None, expect_code=0):
        directory = cls.work / label
        directory.mkdir(parents=True, exist_ok=True)
        requirement_path = directory / "requirements.json"
        requirement_path.write_text(json.dumps(requirement), encoding="utf-8")
        script = ROOT / "examples" / "fig_example.py"
        if source is not None:
            script = directory / "figure.py"
            script.write_text(source, encoding="utf-8")
        completed = subprocess.run(
            [sys.executable, "-X", "utf8", str(ROOT / "export_artwork.py"),
             str(requirement_path), str(script), str(directory / "output")],
            env=cls.environment, capture_output=True, text=True, timeout=120)
        if completed.returncode != expect_code:
            raise AssertionError(f"{label}: exit {completed.returncode}\n{completed.stdout}\n{completed.stderr}")
        report = json.loads((directory / "output" / "preflight.json").read_text(encoding="utf-8"))
        return directory / "output" / requirement["file_name"], report, requirement

    def requirement(self, base="b-pdf", **changes):
        requirement = dict(self.base[base][2])
        requirement.update(changes)
        return requirement

    def assert_all_pass(self, report):
        self.assertTrue(report["all_pass"], json.dumps(report, ensure_ascii=False))
        self.assertTrue(all(check["pass"] for check in report["checks"].values()))

    def test_tiff_rgb_lzw_example_a(self):
        from PIL import Image
        path, report, requirement = self.base["a-tiff"]
        self.assert_all_pass(report)
        with Image.open(path) as image:
            self.assertEqual(image.format, "TIFF")
            self.assertEqual(image.mode, "RGB")
            self.assertEqual(image.tag_v2[259], 5)
            self.assertEqual(image.size[0], round(85 / 25.4 * 600))
            self.assertEqual(float(image.tag_v2[282]), 600)
            self.assertNotIn("A", image.getbands())
            self.assertEqual(getattr(image, "n_frames", 1), 1)

    def test_pdf_embed_example_b(self):
        path, report, requirement = self.base["b-pdf"]
        self.assert_all_pass(report)
        actual = self.exporter.inspect_pdf(path, prefer_fitz=False)
        self.assertTrue(actual["embedded"])
        self.assertTrue(actual["has_text"])
        self.assertFalse(actual["type3"])
        self.assertEqual(actual["pages"], 1)
        self.assertAlmostEqual(actual["width_mm"], 89, places=3)

    def test_eps_outline_example_c(self):
        path, report, requirement = self.base["c-eps-outline"]
        self.assert_all_pass(report)
        actual = self.exporter.inspect_eps(path)
        self.assertEqual(actual["font_count"], 0)
        self.assertFalse(actual["has_text"])
        self.assertGreaterEqual(actual["min_line_width_pt"], 0.5)
        self.assertEqual(actual["transparency"], "none")
        self.assertNotRegex(path.read_text(encoding="latin-1"), r"/FontName\s|\bfindfont\b|\bglyphshow\b")

    def test_tiff_cmyk(self):
        from PIL import Image
        path, report, requirement = self.run_export(
            "cmyk", self.requirement("a-tiff", color_mode="CMYK"))
        self.assert_all_pass(report)
        with Image.open(path) as image:
            self.assertEqual(image.mode, "CMYK")
        self.assertEqual(report["checks"]["color_mode"]["measured"], "CMYK")

    def test_tiff_grayscale(self):
        from PIL import Image
        path, report, requirement = self.run_export(
            "gray", self.requirement("a-tiff", color_mode="Grayscale"))
        self.assert_all_pass(report)
        with Image.open(path) as image:
            self.assertEqual(image.mode, "L")
        self.assertEqual(report["checks"]["color_mode"]["measured"], "Grayscale")

    def test_pdf_outline(self):
        path, report, requirement = self.run_export("pdf-outline", self.requirement(fonts="outline"))
        self.assert_all_pass(report)
        actual = self.exporter.inspect_pdf(path, prefer_fitz=False)
        self.assertEqual(actual["font_count"], 0)
        self.assertFalse(actual["has_text"])
        self.assertNotIn(b"/FontFile", path.read_bytes())

    def test_heatmap_colorbar_pdf_dpi(self):
        source = '''import matplotlib.pyplot as plt
import numpy as np
def make_figure():
    figure, axes = plt.subplots(figsize=(6.8, 4.7))
    image = axes.imshow(np.arange(180).reshape(12, 15), cmap="viridis", alpha=0.45)
    figure.colorbar(image, ax=axes, label="Signal")
    axes.set_xlabel("Position (mm)")
    axes.set_ylabel("Time (s)")
    axes.set_title("Self-created heatmap")
    return figure
'''
        path, report, requirement = self.run_export("heatmap", self.requirement(dpi=600), source)
        self.assert_all_pass(report)
        self.assertIn("dpi", report["checks"])
        actual = self.exporter.inspect_pdf(path, prefer_fitz=False)
        self.assertGreaterEqual(actual["dpi"], 600 * 0.98)
        self.assertEqual(actual["transparency"], "none")
        self.assertTrue(actual["has_text"])

    def test_pdf_no_transparent_extgstate_or_softmask(self):
        path = self.base["b-pdf"][0]
        objects, streams = self.exporter.pdf_objects(path.read_bytes())
        states = [body for body in objects.values() if b"/ExtGState" in body]
        self.assertTrue(states)
        for body in objects.values():
            self.assertNotRegex(body, rb"/SMask\s+(?!/None\b)")
            for value in re.findall(rb"/(?:CA|ca)\s+([\d.]+)", body):
                self.assertGreaterEqual(float(value), 1)

    def test_thin_grid_measured_from_pdf(self):
        path, report, requirement = self.base["b-pdf"]
        actual = self.exporter.inspect_pdf(path, prefer_fitz=False)
        self.assertGreaterEqual(actual["min_line_width_pt"], 0.5)
        self.assertAlmostEqual(actual["min_line_width_pt"], 0.53, places=3)
        objects, streams = self.exporter.pdf_objects(path.read_bytes())
        content = b"\n".join(streams.values())
        self.assertNotRegex(content, rb"(?:^|\s)0\.3\s+w\b")

    def test_preflight_structure_required_keys(self):
        common = {"format", "width_mm", "height_mm", "file_size_mb"}
        for label, (path, report, requirement) in self.base.items():
            expected = common | {"transparency"}
            expected |= {"dpi", "color_mode", "compression"} if label == "a-tiff" else {"fonts", "min_line_width_pt"}
            self.assertTrue(expected <= report["checks"].keys())
            self.assertEqual(report["file"], path.name)
            for check in report["checks"].values():
                self.assertEqual(set(check), {"required", "measured", "pass"})
                self.assertIsInstance(check["pass"], bool)

    def test_all_pass_consistent_and_size_failure_honest(self):
        path, report, requirement = self.run_export(
            "too-small", self.requirement(max_file_size_mb=0.00001))
        self.assertFalse(report["all_pass"])
        self.assertFalse(report["checks"]["file_size_mb"]["pass"])
        self.assertEqual(report["all_pass"], all(check["pass"] for check in report["checks"].values()))
        self.assertAlmostEqual(report["checks"]["file_size_mb"]["measured"], path.stat().st_size / 1048576, places=4)

    def test_preflight_reads_file_not_requested_width(self):
        path, original, requirement = self.base["b-pdf"]
        altered = dict(requirement, width_mm=125, min_line_width_pt=2)
        report = self.exporter.preflight(path, altered)
        self.assertEqual(report["checks"]["width_mm"]["measured"], 89)
        self.assertFalse(report["checks"]["width_mm"]["pass"])
        self.assertFalse(report["checks"]["min_line_width_pt"]["pass"])
        self.assertFalse(report["all_pass"])

    def test_outline_preserves_rotated_mathtext_geometry(self):
        import matplotlib.pyplot as plt
        from matplotlib.transforms import Bbox
        figure, axes = plt.subplots(figsize=(4.5, 3.2))
        self.addCleanup(plt.close, figure)
        axes.set_ylabel(r"Capacity (mAh g$^{-1}$)", rotation=90)
        axes.set_xlabel("Horizontal label")
        axes.text(0.5, 0.5, "Rotated\nmultiline", rotation=37, rotation_mode="anchor",
                  horizontalalignment="right", verticalalignment="center")
        figure.tight_layout()
        records = self.exporter.outline_text(figure)
        renderer = figure.canvas.get_renderer()
        for before, patches in records:
            if not patches:
                continue
            after = Bbox.union([patch.get_window_extent(renderer) for patch in patches])
            self.assertLess(abs(after.x0 + after.width / 2 - before.x0 - before.width / 2), 4)
            self.assertLess(abs(after.y0 + after.height / 2 - before.y0 - before.height / 2), 4)
            self.assertLessEqual(after.width, before.width + 3)
            self.assertLessEqual(after.height, before.height + 3)

    def test_flatten_uses_white_background_formula(self):
        import matplotlib.pyplot as plt
        import numpy as np
        figure, axes = plt.subplots()
        self.addCleanup(plt.close, figure)
        line, = axes.plot([0, 1], [1, 0], color=(0.2, 0.4, 0.6), alpha=0.3)
        filled = axes.fill_between([0, 1], [0, 1], color=(0.2, 0.4, 0.6), alpha=0.3)
        axes.text(0.5, 0.5, "Color", color=(0.2, 0.4, 0.6), alpha=0.3)
        self.exporter.flatten_transparency(figure)
        np.testing.assert_allclose(line.get_color()[:3], [0.76, 0.82, 0.88])
        np.testing.assert_allclose(filled.get_facecolors()[0], [0.76, 0.82, 0.88, 1])
        self.assertIsNone(line.get_alpha())

    def test_eps_embed_true_type(self):
        path, report, requirement = self.run_export(
            "eps-embed", self.requirement(format="EPS", file_name="embedded.eps"))
        self.assert_all_pass(report)
        actual = self.exporter.inspect_eps(path)
        self.assertTrue(actual["embedded"])
        self.assertFalse(actual["type3"])
        self.assertTrue(actual["has_text"])

    def test_complex_strokes_and_rasterized_artist_stay_vector(self):
        source = '''import matplotlib.pyplot as plt
import numpy as np
def make_figure():
    figure, axes = plt.subplots(1, 2, figsize=(7.5, 4.2))
    axes[0].errorbar([1, 2, 3], [1, 2, 1.5], yerr=[0.1, 0.2, 0.3],
                     linewidth=0.1, elinewidth=0.1, capsize=3, capthick=0.1, marker="o", markeredgewidth=0.1)
    axes[0].scatter([1.5, 2.5], [1.2, 1.6], edgecolors="black", linewidths=0.1, rasterized=True)
    axes[0].bar([1, 2], [0.3, 0.4], facecolor="none", edgecolor="black", linewidth=0.1, hatch="/")
    axes[0].grid(linewidth=0.1)
    values = np.arange(25).reshape(5, 5)
    axes[1].contour(values, linewidths=0.1)
    axes[1].set_title("Contours")
    return figure
'''
        path, report, requirement = self.run_export("complex-strokes", self.requirement(min_line_width_pt=0.8), source)
        self.assert_all_pass(report)
        self.assertGreaterEqual(self.exporter.inspect_pdf(path, prefer_fitz=False)["min_line_width_pt"], 0.8)
        self.assertNotRegex(path.read_bytes(), rb"/Subtype\s*/Image\b")

    def test_eps_non_tenth_linewidth(self):
        path, report, requirement = self.run_export(
            "eps-line-rounding", self.requirement("c-eps-outline", min_line_width_pt=0.51))
        self.assert_all_pass(report)
        self.assertGreaterEqual(self.exporter.inspect_eps(path)["min_line_width_pt"], 0.51)

    def test_height_limit_keeps_width_and_text_in_canvas(self):
        import matplotlib.pyplot as plt
        requirement = self.requirement(max_height_mm=40)
        path, report, requirement = self.run_export("height-limit", requirement)
        self.assert_all_pass(report)
        self.assertAlmostEqual(report["checks"]["width_mm"]["measured"], 89, places=2)
        self.assertLessEqual(report["checks"]["height_mm"]["measured"], 40.01)
        with self.exporter.matplotlib.rc_context():
            figure = self.exporter.load_figure(ROOT / "examples" / "fig_example.py", requirement)
            self.addCleanup(plt.close, figure)
            self.exporter.arrange_figure(figure, requirement, [])
            self.assertFalse(self.exporter.text_overflows(figure, figure.canvas.get_renderer()))

    def test_lzw_fallback_when_raw_tiff_exceeds_size(self):
        path, report, requirement = self.run_export(
            "lzw-fallback", self.requirement("a-tiff", compression=None, max_file_size_mb=1))
        self.assert_all_pass(report)
        self.assertEqual(report["checks"]["compression"]["measured"], "LZW")
        self.assertTrue(any("LZW" in note for note in report.get("notes", [])))

    def test_invalid_input_writes_failure_report(self):
        path, report, requirement = self.run_export("invalid-dpi", self.requirement(dpi=72), expect_code=1)
        self.assertFalse(path.exists())
        self.assertFalse(report["all_pass"])
        self.assertFalse(report["checks"]["format"]["pass"])
        self.assertIn("error:", report["checks"]["format"]["measured"])


if __name__ == "__main__":
    unittest.main()
