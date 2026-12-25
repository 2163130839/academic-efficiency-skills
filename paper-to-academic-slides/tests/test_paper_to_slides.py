import csv
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.dom import minidom
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "paper_to_slides.py"
EXAMPLE = ROOT / "examples" / "outline-example.json"
sys.path.insert(0, str(SCRIPT.parent))
import paper_to_slides  # noqa: E402


class PaperToSlidesTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.outline_path = self.root / "outline.json"
        shutil.copyfile(EXAMPLE, self.outline_path)
        self.outline = json.loads(self.outline_path.read_text(encoding="utf-8"))
        self.out_dir = self.root / "deck"

    def tearDown(self):
        self.temporary.cleanup()

    def write_outline(self, outline=None):
        if outline is not None:
            self.outline = outline
        self.outline_path.write_text(json.dumps(self.outline, ensure_ascii=False, indent=2), encoding="utf-8")

    def build(self, output=None, template=None):
        target = output or self.out_dir
        command = [sys.executable, str(SCRIPT), "build", "--outline", str(self.outline_path), "--out-dir", str(target)]
        if template:
            command.extend(["--template", str(template)])
        return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", check=False), target

    def report(self, completed):
        self.assertTrue(completed.stdout, completed.stderr)
        return json.loads(completed.stdout)

    def assert_opc_default_namespaces(self, parts):
        for name, data in parts.items():
            if name == "[Content_Types].xml" or name.endswith(".rels"):
                with self.subTest(part=name), minidom.parseString(data) as document:
                    namespace = paper_to_slides.NS["ct" if name == "[Content_Types].xml" else "rel"]
                    root = document.documentElement
                    self.assertIsNone(root.prefix)
                    self.assertEqual(root.getAttribute("xmlns"), namespace)
                    for node in [root] + [item for item in root.childNodes if item.nodeType == item.ELEMENT_NODE]:
                        self.assertEqual(node.namespaceURI, namespace)
                        self.assertIsNone(node.prefix)

    def test_opc_parts_have_default_namespaces(self):
        completed, output = self.build()
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assert_opc_default_namespaces(paper_to_slides.read_package(output / "presentation.pptx"))

    def test_opc_serialization_preserves_input_and_namespace_registry(self):
        relationships = paper_to_slides.relationships((("rId1", "hyperlink", "https://example.invalid/?name=ct:Types&value=rel:Relationship"),))
        relationships[0].set("TargetMode", "External")
        types = paper_to_slides.element("ct", "Types")
        paper_to_slides.child(types, "ct", "Default", {"Extension": "xml", "ContentType": "application/xml"})
        presentation = paper_to_slides.element("p", "presentation", {paper_to_slides.tag("r", "id"): "rId1"})
        originals = [ET.tostring(root) for root in (types, relationships, presentation)]
        for unused in range(2):
            serialized = [paper_to_slides.xml_bytes(root) for root in (types, relationships, presentation)]
            self.assert_opc_default_namespaces({"[Content_Types].xml": serialized[0], "_rels/.rels": serialized[1]})
            for root, original, data in zip((types, relationships, presentation), originals, serialized):
                self.assertEqual(ET.tostring(root), original)
                self.assertEqual(ET.tostring(ET.fromstring(data)), original)

    def test_generated_ooxml_structure_is_complete(self):
        completed, output = self.build()
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        parts = paper_to_slides.read_package(output / "presentation.pptx")
        roots = {name: ET.fromstring(data) for name, data in parts.items() if name.endswith((".xml", ".rels"))}
        namespaces = paper_to_slides.NS

        def assert_children(root, prefix, names):
            self.assertEqual([node.tag for node in root], [paper_to_slides.tag(prefix, name) for name in names])

        theme = roots["ppt/theme/theme1.xml"]
        theme_elements = theme.find("a:themeElements", namespaces)
        self.assertIsNotNone(theme_elements)
        assert_children(theme_elements, "a", ["clrScheme", "fontScheme", "fmtScheme"])
        assert_children(theme_elements.find("a:clrScheme", namespaces), "a", ["dk1", "lt1", "dk2", "lt2"] + ["accent" + str(number) for number in range(1, 7)] + ["hlink", "folHlink"])
        fonts = theme_elements.find("a:fontScheme", namespaces)
        assert_children(fonts, "a", ["majorFont", "minorFont"])
        for family in fonts:
            self.assertEqual([node.tag for node in family][:3], [paper_to_slides.tag("a", name) for name in ("latin", "ea", "cs")])
        formats = theme_elements.find("a:fmtScheme", namespaces)
        assert_children(formats, "a", ["fillStyleLst", "lnStyleLst", "effectStyleLst", "bgFillStyleLst"])
        for styles in formats:
            self.assertEqual(len(styles), 3)

        master = roots["ppt/slideMasters/slideMaster1.xml"]
        assert_children(master, "p", ["cSld", "clrMap", "sldLayoutIdLst", "txStyles"])
        assert_children(master.find("p:txStyles", namespaces), "p", ["titleStyle", "bodyStyle", "otherStyle"])
        self.assertEqual(set(master.find("p:clrMap", namespaces).attrib), {"bg1", "tx1", "bg2", "tx2", "hlink", "folHlink"} | {"accent" + str(number) for number in range(1, 7)})
        layout = roots["ppt/slideLayouts/slideLayout1.xml"]
        assert_children(layout, "p", ["cSld", "clrMapOvr"])
        self.assertEqual(layout.get("type"), "blank")
        assert_children(layout.find("p:clrMapOvr", namespaces), "a", ["masterClrMapping"])
        notes_master = roots["ppt/notesMasters/notesMaster1.xml"]
        assert_children(notes_master, "p", ["cSld", "clrMap", "notesStyle"])
        self.assertIsNotNone(notes_master.find(".//p:ph[@type='body']", namespaces))
        presentation = roots["ppt/presentation.xml"]
        assert_children(presentation, "p", ["sldMasterIdLst", "notesMasterIdLst", "sldIdLst", "sldSz", "notesSz", "defaultTextStyle"])
        slide_ids = presentation.findall("p:sldIdLst/p:sldId", namespaces)
        self.assertEqual(len(slide_ids), 8)
        self.assertEqual([int(node.get("id")) for node in slide_ids], list(range(256, 264)))

        expected_relations = {
            "": {"officeDocument", "metadata/core-properties", "extended-properties"},
            "ppt/presentation.xml": {"slideMaster", "notesMaster", "slide"},
            "ppt/slideMasters/slideMaster1.xml": {"slideLayout", "theme"},
            "ppt/slideLayouts/slideLayout1.xml": {"slideMaster"},
            "ppt/notesMasters/notesMaster1.xml": {"theme"},
        }
        for slide_no in range(1, 9):
            slide_name = "ppt/slides/slide" + str(slide_no) + ".xml"
            notes_name = "ppt/notesSlides/notesSlide" + str(slide_no) + ".xml"
            expected_relations[slide_name] = {"slideLayout", "notesSlide"}
            expected_relations[notes_name] = {"notesMaster", "slide"}
            for name in (slide_name, notes_name):
                assert_children(roots[name], "p", ["cSld", "clrMapOvr"])

        for source, kinds in expected_relations.items():
            with self.subTest(part=source):
                actual = {node.get("Type") for node in paper_to_slides.relation_nodes(parts, source)}
                expected = {paper_to_slides.REL_BASE + kind for kind in kinds}
                if not source:
                    expected.remove(paper_to_slides.REL_BASE + "metadata/core-properties")
                    expected.add(namespaces["rel"] + "/metadata/core-properties")
                self.assertEqual(actual, expected)
                for relation in paper_to_slides.relation_nodes(parts, source):
                    self.assertIn(relation.get("TargetMode"), (None, "Internal"))
                    self.assertIn(paper_to_slides.resolve_target(source, relation.get("Target")), parts)

        for name, root in roots.items():
            if root.tag not in {paper_to_slides.tag("p", local) for local in ("sld", "sldMaster", "sldLayout", "notes", "notesMaster")}:
                continue
            with self.subTest(part=name):
                tree = root.find("p:cSld/p:spTree", namespaces)
                self.assertIsNotNone(tree)
                self.assertEqual([node.tag for node in tree][:2], [paper_to_slides.tag("p", local) for local in ("nvGrpSpPr", "grpSpPr")])
                assert_children(tree.find("p:nvGrpSpPr", namespaces), "p", ["cNvPr", "cNvGrpSpPr", "nvPr"])
                assert_children(tree.find("p:grpSpPr/a:xfrm", namespaces), "a", ["off", "ext", "chOff", "chExt"])
                for shape in tree.findall("p:sp", namespaces):
                    assert_children(shape, "p", ["nvSpPr", "spPr", "txBody"])
                    assert_children(shape.find("p:nvSpPr", namespaces), "p", ["cNvPr", "cNvSpPr", "nvPr"])
                    body = shape.find("p:txBody", namespaces)
                    self.assertEqual([node.tag for node in body][:2], [paper_to_slides.tag("a", local) for local in ("bodyPr", "lstStyle")])
                    self.assertTrue(body.findall("a:p", namespaces))

    def test_build_produces_editable_notes_and_aligned_evidence(self):
        completed, output = self.build()
        report = self.report(completed)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertTrue(report["pass"], report)
        self.assertTrue(report["checks"]["relationships"])
        self.assertTrue(report["checks"]["template_parts_preserved"])
        slides = report["slides"]
        self.assertEqual(len(slides), len(self.outline["slides"]))
        self.assertAlmostEqual(report["checks"]["notes_coverage"], 1.0)
        self.assertTrue(all(slide["notes_present"] for slide in slides))
        for slide, source in zip(slides, self.outline["slides"]):
            self.assertIn(source["title"], slide["text"])
            if source["claim"]:
                self.assertIn(source["claim"], slide["text"])
            self.assertNotEqual(paper_to_slides.compact(slide["text"]), paper_to_slides.compact(slide["notes_text"]))
        with zipfile.ZipFile(output / "presentation.pptx") as archive:
            self.assertIsNone(archive.testzip())
            slide_names = sorted((name for name in archive.namelist() if name.startswith("ppt/slides/slide") and name.endswith(".xml") and "/_rels/" not in name))
            note_names = sorted((name for name in archive.namelist() if name.startswith("ppt/notesSlides/notesSlide") and name.endswith(".xml") and "/_rels/" not in name))
            self.assertEqual(len(slide_names), len(self.outline["slides"]))
            self.assertEqual(len(note_names), len(slide_names))
            first_slide = ET.fromstring(archive.read(slide_names[0]))
            self.assertIn(self.outline["slides"][0]["title"], paper_to_slides.extract_text(first_slide))
        evidence = json.loads((output / "evidence_map.json").read_text(encoding="utf-8"))
        self.assertEqual(evidence["slide_count"], len(slides))
        with (output / "evidence_map.csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), len(slides))
        self.assertTrue(all(row["notes_present"] == "True" and row["evidence_locators"] for row in rows))
        self.assertTrue(json.loads((output / "validation.json").read_text(encoding="utf-8"))["pass"])
        self.assertTrue(json.loads((output / "version_manifest.json").read_text(encoding="utf-8"))["artifacts_sha256"]["presentation.pptx"])

    def test_validate_cli_passes_with_outline(self):
        built, output = self.build()
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
        validated = subprocess.run([sys.executable, str(SCRIPT), "validate", "--pptx", str(output / "presentation.pptx"), "--outline", str(self.outline_path)], capture_output=True, text=True, encoding="utf-8", check=False)
        report = self.report(validated)
        self.assertEqual(validated.returncode, 0, validated.stdout + validated.stderr)
        self.assertTrue(report["pass"])
        self.assertEqual(report["checks"]["slide_count"], 8)
        self.assertEqual(report["checks"]["evidence_coverage"], 1.0)

    def test_long_bullet_reports_overflow_warning(self):
        long_text = "研究结果及实验边界保持原始证据和单位一致；" * 38
        self.outline["slides"][3]["bullets"].append(long_text)
        self.write_outline()
        completed, unused = self.build()
        report = self.report(completed)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertTrue(any(item["slide_no"] == 4 and item["code"] == "overflow_risk" for item in report["warnings"]), report)

    def test_missing_evidence_fails_before_build(self):
        self.outline["slides"][3]["evidence"] = []
        self.write_outline()
        completed, output = self.build()
        report = self.report(completed)
        self.assertEqual(completed.returncode, 2, completed.stdout + completed.stderr)
        self.assertFalse(report["pass"])
        self.assertIn("missing_evidence", {item["code"] for item in report["errors"]})
        self.assertFalse((output / "presentation.pptx").exists())

    def test_page_count_above_hard_limit_fails(self):
        self.outline["slide_limit"] = len(self.outline["slides"]) - 1
        self.write_outline()
        completed, unused = self.build()
        report = self.report(completed)
        self.assertEqual(completed.returncode, 2)
        self.assertIn("slide_limit_exceeded", {item["code"] for item in report["errors"]})

    def test_template_reuse_preserves_master_theme_and_layout(self):
        base, base_dir = self.build(self.root / "template-source")
        self.assertEqual(base.returncode, 0, base.stdout + base.stderr)
        template = base_dir / "presentation.pptx"
        template_parts = paper_to_slides.read_package(template)
        preserved_names = [name for name in template_parts if name.startswith(("ppt/theme/", "ppt/slideMasters/", "ppt/slideLayouts/", "ppt/notesMasters/")) and not name.endswith(".rels")]
        rebuilt, rebuilt_dir = self.build(self.root / "template-reuse", template)
        report = self.report(rebuilt)
        self.assertEqual(rebuilt.returncode, 0, rebuilt.stdout + rebuilt.stderr)
        self.assertTrue(report["template"]["used"])
        self.assertIsNone(report["template"]["fallback"])
        actual = paper_to_slides.read_package(rebuilt_dir / "presentation.pptx")
        self.assert_opc_default_namespaces(actual)
        self.assertEqual(report["checks"]["slide_count"], 8)
        self.assertTrue(report["checks"]["template_parts_preserved"])
        for part in preserved_names:
            self.assertEqual(actual[part], template_parts[part], part)
        self.assertIn("虚构研究示例", "\n".join(slide["text"] for slide in report["slides"]))

    def test_template_reuse_normalizes_prefixed_opc_parts(self):
        base, base_dir = self.build(self.root / "template-source")
        self.assertEqual(base.returncode, 0, base.stdout + base.stderr)
        parts = paper_to_slides.read_package(base_dir / "presentation.pptx")
        for name, data in list(parts.items()):
            if name == "[Content_Types].xml" or name.endswith(".rels"):
                parts[name] = ET.tostring(ET.fromstring(data), encoding="utf-8", xml_declaration=True)
        template = self.root / "prefixed-template.pptx"
        paper_to_slides.write_package(template, parts)
        with minidom.parseString(parts["[Content_Types].xml"]) as document:
            self.assertEqual(document.documentElement.prefix, "ct")
        completed, output = self.build(self.root / "template-reuse", template)
        report = self.report(completed)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertTrue(report["template"]["used"])
        self.assertTrue(report["checks"]["template_parts_preserved"])
        self.assert_opc_default_namespaces(paper_to_slides.read_package(output / "presentation.pptx"))

    def test_unreadable_template_fallback_is_not_reported_as_success(self):
        invalid_template = self.root / "broken-template.pptx"
        invalid_template.write_text("not a powerpoint package", encoding="utf-8")
        completed, output = self.build(self.root / "template-fallback", invalid_template)
        report = self.report(completed)
        self.assertEqual(completed.returncode, 2)
        self.assertFalse(report["pass"])
        self.assertFalse(report["template"]["used"])
        self.assertIsNotNone(report["template_fallback"])
        self.assertTrue((output / "presentation.pptx").is_file())
        self.assertIn("template_not_reused", {item["code"] for item in report["errors"]})

    def test_chinese_xml_escaping_and_special_characters(self):
        self.outline["slides"][0]["title"] = "虚构 & <电芯> \"测试\""
        self.outline["slides"][3]["bullets"].append("Unicode：Δ容量 ± 示例值 ≤ 0 & <safe>")
        self.write_outline()
        completed, output = self.build()
        report = self.report(completed)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn("虚构 & <电芯> \"测试\"", report["slides"][0]["text"])
        self.assertIn("Δ容量 ± 示例值 ≤ 0 & <safe>", report["slides"][3]["text"])
        with zipfile.ZipFile(output / "presentation.pptx") as archive:
            for name in archive.namelist():
                if name.endswith((".xml", ".rels")):
                    ET.fromstring(archive.read(name))


if __name__ == "__main__":
    unittest.main()
