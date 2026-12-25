#!/usr/bin/env python3
"""Build and inspect editable academic presentations using only the standard library."""

import argparse
import csv
from copy import deepcopy
import hashlib
import json
import math
import posixpath
import re
import sys
import unicodedata
import zipfile
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree as ET


VERSION = "1.0.0"
EMU = 914400
NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
    "cp": "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
    "dc": "http://purl.org/dc/elements/1.1/",
    "dcterms": "http://purl.org/dc/terms/",
    "xsi": "http://www.w3.org/2001/XMLSchema-instance",
    "ep": "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties",
}
for prefix, namespace in NS.items():
    ET.register_namespace(prefix, namespace)

REL_BASE = NS["r"] + "/"
CONTENT_BASE = "application/vnd.openxmlformats-officedocument."
CONTENT_TYPES = {
    "presentation": CONTENT_BASE + "presentationml.presentation.main+xml",
    "slide": CONTENT_BASE + "presentationml.slide+xml",
    "slideMaster": CONTENT_BASE + "presentationml.slideMaster+xml",
    "slideLayout": CONTENT_BASE + "presentationml.slideLayout+xml",
    "notesSlide": CONTENT_BASE + "presentationml.notesSlide+xml",
    "notesMaster": CONTENT_BASE + "presentationml.notesMaster+xml",
    "theme": CONTENT_BASE + "theme+xml",
}
KINDS = {"title", "problem", "method", "results", "discussion", "limitations", "conclusion", "appendix"}
OUTPUT_NAMES = ("presentation.pptx", "evidence_map.json", "evidence_map.csv", "validation.json", "outline.md", "version_manifest.json")
NUMBER_RE = re.compile(r"[+\-−]?\d+(?:[,，]\d{3})*(?:\.\d+)?(?:[eE][+\-−]?\d+)?(?:[%％])?")
FONT_LATIN = "Arial"
FONT_EA = "Noto Sans CJK SC"


def tag(prefix, local):
    return "{" + NS[prefix] + "}" + local


def element(prefix, local, attributes=None, text=None):
    node = ET.Element(tag(prefix, local), attributes or {})
    if text is not None:
        node.text = str(text)
    return node


def child(parent, prefix, local, attributes=None, text=None):
    node = element(prefix, local, attributes, text)
    parent.append(node)
    return node


def xml_bytes(root):
    namespace = {tag("ct", "Types"): NS["ct"], tag("rel", "Relationships"): NS["rel"]}.get(root.tag)
    if namespace is not None:
        root = deepcopy(root)
        qualified_prefix = "{" + namespace + "}"
        for node in root.iter():
            if isinstance(node.tag, str) and node.tag.startswith(qualified_prefix):
                node.tag = node.tag[len(qualified_prefix):]
        root.set("xmlns", namespace)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def report_base():
    return {"pass": False, "errors": [], "warnings": [], "checks": {}, "slides": [], "fonts": []}


def issue(report, level, code, message, slide_no=None, **details):
    item = {"code": code, "message": message}
    if slide_no is not None:
        item["slide_no"] = slide_no
    item.update(details)
    report[level].append(item)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def positive_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def reference_keys(text):
    patterns = {
        "figure": r"(?:\bfig(?:ure)?s?\.?\s*|图\s*)([sS]?\d+[a-zA-Z]?)\b",
        "table": r"(?:\btables?\.?\s*|表\s*)([sS]?\d+[a-zA-Z]?)\b",
    }
    return {(kind, match.group(1).lower()) for kind, pattern in patterns.items() for match in re.finditer(pattern, text, re.I)}


def all_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for nested in value.values():
            yield from all_strings(nested)
    elif isinstance(value, list):
        for nested in value:
            yield from all_strings(nested)


def validate_outline(outline):
    report = report_base()
    if not isinstance(outline, dict):
        issue(report, "errors", "outline_type", "Outline must be a JSON object.")
        return report
    for field in ("title", "subtitle", "authors", "audience", "language"):
        value = outline.get(field)
        if not isinstance(value, str) or (field in {"title", "audience", "language"} and not value.strip()):
            issue(report, "errors", "required_field", "Expected a string: " + field)
    if not positive_number(outline.get("duration_min")):
        issue(report, "errors", "duration", "duration_min must be a positive finite number.")
    limit = outline.get("slide_limit")
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        issue(report, "errors", "slide_limit", "slide_limit must be a positive integer.")
        limit = None
    source = outline.get("source")
    if not isinstance(source, dict):
        issue(report, "errors", "source", "source must contain paper_title, venue and year.")
    else:
        for field in ("paper_title", "venue"):
            if not nonempty(source.get(field)):
                issue(report, "errors", "source", "Missing source." + field + "; use 'unknown' if unavailable.")
        if isinstance(source.get("year"), bool) or not isinstance(source.get("year"), (str, int)) or not str(source["year"]).strip():
            issue(report, "errors", "source", "source.year must be an integer or an explicit 'unknown' string.")
    slides = outline.get("slides")
    if not isinstance(slides, list) or not slides:
        issue(report, "errors", "slides", "slides must be a nonempty array.")
        return report
    if limit and len(slides) > limit:
        issue(report, "errors", "slide_limit_exceeded", "Compress the narrative before building: slide count exceeds slide_limit.", count=len(slides), limit=limit)
    timing_total = 0
    for slide_no, slide in enumerate(slides, 1):
        if not isinstance(slide, dict):
            issue(report, "errors", "slide_type", "Each slide must be an object.", slide_no)
            continue
        if slide.get("kind") not in KINDS:
            issue(report, "errors", "kind", "Unknown or missing slide kind.", slide_no)
        if not nonempty(slide.get("title")):
            issue(report, "errors", "title", "Every slide needs a title.", slide_no)
        if not nonempty(slide.get("claim")) and slide.get("kind") != "title":
            issue(report, "errors", "claim", "Every non-title slide needs one claim.", slide_no)
        elif "claim" in slide and not isinstance(slide["claim"], str):
            issue(report, "errors", "claim", "claim must be a string.", slide_no)
        bullets = slide.get("bullets")
        if not isinstance(bullets, list) or any(not nonempty(bullet) for bullet in bullets):
            issue(report, "errors", "bullets", "bullets must be an array of nonempty strings (possibly empty on the title slide).", slide_no)
        elif len(bullets) > 5:
            issue(report, "warnings", "bullet_density", "Use at most 5 bullets; more than 6 is especially dense. Split or move details to notes.", slide_no, count=len(bullets))
        evidence = slide.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            issue(report, "errors", "missing_evidence", "Every slide needs evidence, including a bibliographic locator on the title slide.", slide_no)
            evidence = []
        for entry in evidence:
            if not isinstance(entry, dict) or not nonempty(entry.get("locator")):
                issue(report, "errors", "evidence_locator", "Each evidence entry needs a nonempty locator.", slide_no)
            if not isinstance(entry, dict) or any(not nonempty(entry.get(field)) for field in ("quote_or_value", "note")):
                issue(report, "errors", "evidence_fields", "Evidence needs nonempty quote_or_value and note strings; use 'unknown' when unavailable.", slide_no)
        keys = set().union(*(reference_keys(entry.get("locator", "")) for entry in evidence if isinstance(entry, dict) and isinstance(entry.get("locator"), str)))
        for field, expected_kind in (("figure_ref", "figure"), ("table_ref", "table")):
            value = slide.get(field)
            if value is not None and not nonempty(value):
                issue(report, "errors", "reference_type", field + " must be null or a nonempty string.", slide_no)
            elif value:
                requested = reference_keys(value)
                if not requested or any(kind != expected_kind for kind, identifier in requested) or not requested.issubset(keys):
                    issue(report, "errors", "ungrounded_reference", field + " must match the numbered reference in this slide's evidence locators.", slide_no, reference=value)
                if field == "figure_ref":
                    issue(report, "warnings", "figure_reference_only", "The script writes a figure citation, not an extracted image or a reconstructed chart. Supply the authorized figure separately if required.", slide_no)
        notes = slide.get("notes")
        if notes is not None and not isinstance(notes, str):
            issue(report, "errors", "notes_type", "notes must be a string.", slide_no)
        elif not nonempty(notes):
            issue(report, "warnings", "notes_placeholder", "Missing notes: an explicit pending-completion placeholder will be generated.", slide_no)
        timing = slide.get("timing_sec")
        if timing is not None and not positive_number(timing):
            issue(report, "errors", "timing", "timing_sec must be a positive finite number.", slide_no)
        elif timing:
            timing_total += timing
    if positive_number(outline.get("duration_min")) and timing_total > outline["duration_min"] * 60:
        issue(report, "warnings", "timing_over_budget", "Slide timings exceed duration_min; shorten narration, not evidence conditions.", seconds=timing_total)
    for text in all_strings(outline):
        if any((ord(character) < 32 and character not in "\t\n\r") or 0xD800 <= ord(character) <= 0xDFFF or ord(character) in {0xFFFE, 0xFFFF} for character in text):
            issue(report, "errors", "xml_character", "Input contains a character forbidden in XML 1.0.")
            break
    report["checks"]["outline_schema"] = not report["errors"]
    report["checks"]["outline_slide_count"] = len(slides)
    report["pass"] = not report["errors"]
    return report


def relationships(items=()):
    root = element("rel", "Relationships")
    for relationship_id, kind, target in items:
        child(root, "rel", "Relationship", {"Id": relationship_id, "Type": REL_BASE + kind, "Target": target})
    return root


def rels_name(part):
    directory, filename = posixpath.split(part)
    return posixpath.join(directory, "_rels", filename + ".rels")


def rels_source(name):
    if name == "_rels/.rels":
        return ""
    directory, filename = posixpath.split(name)
    return posixpath.join(posixpath.dirname(directory), filename[:-5])


def resolve_target(source, target):
    target = unquote(target.split("#", 1)[0])
    return posixpath.normpath(posixpath.join(posixpath.dirname(source), target)) if not target.startswith("/") else posixpath.normpath(target.lstrip("/"))


def relation_nodes(parts, part):
    name = rels_name(part)
    if name not in parts:
        return []
    return list(ET.fromstring(parts[name]))


def related_parts(parts, part, kind):
    return [resolve_target(part, node.get("Target", "")) for node in relation_nodes(parts, part) if node.get("Type", "").endswith("/" + kind) and node.get("TargetMode") != "External"]


def add_relationship(root, kind, target):
    used = {node.get("Id") for node in root}
    number = 1
    while "rId" + str(number) in used:
        number += 1
    relationship_id = "rId" + str(number)
    child(root, "rel", "Relationship", {"Id": relationship_id, "Type": REL_BASE + kind, "Target": target})
    return relationship_id


def group_tree():
    tree = element("p", "spTree")
    properties = child(tree, "p", "nvGrpSpPr")
    child(properties, "p", "cNvPr", {"id": "1", "name": ""})
    child(properties, "p", "cNvGrpSpPr")
    child(properties, "p", "nvPr")
    transform = child(child(tree, "p", "grpSpPr"), "a", "xfrm")
    for local, attributes in (("off", {"x": "0", "y": "0"}), ("ext", {"cx": "0", "cy": "0"}), ("chOff", {"x": "0", "y": "0"}), ("chExt", {"cx": "0", "cy": "0"})):
        child(transform, "a", local, attributes)
    return tree


def color(parent, value, scheme=False):
    return child(parent, "a", "schemeClr" if scheme else "srgbClr", {"val": value})


def solid(parent, value, scheme=False):
    return color(child(parent, "a", "solidFill"), value, scheme)


def text_shape(tree, shape_id, name, box, paragraphs, font_size=18, fill=None, text_color="262B29", scheme=False, bold=False, bullet=False, placeholder=None):
    shape = child(tree, "p", "sp")
    nonvisual = child(shape, "p", "nvSpPr")
    child(nonvisual, "p", "cNvPr", {"id": str(shape_id), "name": name})
    child(nonvisual, "p", "cNvSpPr", {"txBox": "1"})
    application = child(nonvisual, "p", "nvPr")
    if placeholder:
        child(application, "p", "ph", placeholder)
    properties = child(shape, "p", "spPr")
    transform = child(properties, "a", "xfrm")
    child(transform, "a", "off", {"x": str(round(box[0] * EMU)), "y": str(round(box[1] * EMU))})
    child(transform, "a", "ext", {"cx": str(round(box[2] * EMU)), "cy": str(round(box[3] * EMU))})
    child(child(properties, "a", "prstGeom", {"prst": "rect"}), "a", "avLst")
    if fill:
        solid(properties, fill, scheme)
    else:
        child(properties, "a", "noFill")
    child(child(properties, "a", "ln"), "a", "noFill")
    body = child(shape, "p", "txBody")
    body_properties = child(body, "a", "bodyPr", {"wrap": "square", "anchor": "t", "lIns": "73152", "rIns": "73152", "tIns": "36576", "bIns": "36576"})
    child(body_properties, "a", "noAutofit")
    child(body, "a", "lstStyle")
    for paragraph_text in paragraphs or [""]:
        paragraph = child(body, "a", "p")
        paragraph_properties = child(paragraph, "a", "pPr")
        if bullet:
            paragraph_properties.set("marL", "228600")
            paragraph_properties.set("indent", "-171450")
        child(child(paragraph_properties, "a", "lnSpc"), "a", "spcPct", {"val": "115000"})
        child(child(paragraph_properties, "a", "spcAft"), "a", "spcPts", {"val": "700" if bullet else "200"})
        if bullet:
            child(paragraph_properties, "a", "buFont", {"typeface": FONT_LATIN})
            child(paragraph_properties, "a", "buChar", {"char": "•"})
        else:
            child(paragraph_properties, "a", "buNone")
        run = child(paragraph, "a", "r")
        run_properties = child(run, "a", "rPr", {"lang": "zh-CN", "sz": str(round(font_size * 100)), "b": "1" if bold else "0", "dirty": "0"})
        solid(run_properties, text_color, scheme)
        child(run_properties, "a", "latin", {"typeface": "+mn-lt" if scheme else FONT_LATIN})
        child(run_properties, "a", "ea", {"typeface": "+mn-ea" if scheme else FONT_EA})
        child(run, "a", "t", {"{http://www.w3.org/XML/1998/namespace}space": "preserve"}, paragraph_text)
        child(paragraph, "a", "endParaRPr", {"lang": "zh-CN", "sz": str(round(font_size * 100))})
    return shape


def color_map(root):
    child(root, "p", "clrMap", {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2", **{"accent" + str(number): "accent" + str(number) for number in range(1, 7)}, "hlink": "hlink", "folHlink": "folHlink"})


def theme_xml():
    root = element("a", "theme", {"name": "Neutral Academic"})
    elements = child(root, "a", "themeElements")
    scheme = child(elements, "a", "clrScheme", {"name": "Warm neutral and teal"})
    for name, value in (("dk1", "262B29"), ("lt1", "FFFFFF"), ("dk2", "414640"), ("lt2", "F8F7F3"), ("accent1", "247A70"), ("accent2", "A8663E"), ("accent3", "72775C"), ("accent4", "8A6179"), ("accent5", "737373"), ("accent6", "A48743"), ("hlink", "247A70"), ("folHlink", "8A6179")):
        color(child(scheme, "a", name), value)
    fonts = child(elements, "a", "fontScheme", {"name": "Portable academic text"})
    for name in ("majorFont", "minorFont"):
        family = child(fonts, "a", name)
        child(family, "a", "latin", {"typeface": FONT_LATIN})
        child(family, "a", "ea", {"typeface": FONT_EA})
        child(family, "a", "cs", {"typeface": FONT_LATIN})
        child(family, "a", "font", {"script": "Hans", "typeface": FONT_EA})
    formats = child(elements, "a", "fmtScheme", {"name": "Minimal editable"})
    fills = child(formats, "a", "fillStyleLst")
    for number in range(3):
        solid(fills, "phClr", True)
    lines = child(formats, "a", "lnStyleLst")
    for width in (9525, 25400, 38100):
        line = child(lines, "a", "ln", {"w": str(width), "cap": "flat", "cmpd": "sng", "algn": "ctr"})
        solid(line, "phClr", True)
        child(line, "a", "prstDash", {"val": "solid"})
        child(line, "a", "miter", {"lim": "800000"})
    effects = child(formats, "a", "effectStyleLst")
    for number in range(3):
        child(child(effects, "a", "effectStyle"), "a", "effectLst")
    backgrounds = child(formats, "a", "bgFillStyleLst")
    for number in range(3):
        solid(backgrounds, "phClr", True)
    return xml_bytes(root)


def notes_master_xml():
    root = element("p", "notesMaster")
    tree = group_tree()
    child(root, "p", "cSld").append(tree)
    text_shape(tree, 2, "Notes body", (0.6, 3.6, 6.3, 5.5), [""], 12, placeholder={"type": "body", "idx": "1"})
    color_map(root)
    child(root, "p", "notesStyle")
    return xml_bytes(root)


def new_package(aspect):
    width, height = (12192000, 6858000) if aspect == "16:9" else (9144000, 6858000)
    parts = {}
    types = element("ct", "Types")
    child(types, "ct", "Default", {"Extension": "rels", "ContentType": "application/vnd.openxmlformats-package.relationships+xml"})
    child(types, "ct", "Default", {"Extension": "xml", "ContentType": "application/xml"})
    parts["[Content_Types].xml"] = xml_bytes(types)
    root_relations = relationships((("rId1", "officeDocument", "ppt/presentation.xml"),))
    parts["_rels/.rels"] = xml_bytes(root_relations)
    presentation = element("p", "presentation")
    child(child(presentation, "p", "sldMasterIdLst"), "p", "sldMasterId", {"id": "2147483648", tag("r", "id"): "rId1"})
    child(child(presentation, "p", "notesMasterIdLst"), "p", "notesMasterId", {tag("r", "id"): "rId2"})
    child(presentation, "p", "sldIdLst")
    child(presentation, "p", "sldSz", {"cx": str(width), "cy": str(height)})
    child(presentation, "p", "notesSz", {"cx": "6858000", "cy": "9144000"})
    child(presentation, "p", "defaultTextStyle")
    parts["ppt/presentation.xml"] = xml_bytes(presentation)
    parts["ppt/_rels/presentation.xml.rels"] = xml_bytes(relationships((("rId1", "slideMaster", "slideMasters/slideMaster1.xml"), ("rId2", "notesMaster", "notesMasters/notesMaster1.xml"))))
    master = element("p", "sldMaster")
    child(master, "p", "cSld").append(group_tree())
    color_map(master)
    child(child(master, "p", "sldLayoutIdLst"), "p", "sldLayoutId", {"id": "2147483649", tag("r", "id"): "rId1"})
    styles = child(master, "p", "txStyles")
    for name in ("titleStyle", "bodyStyle", "otherStyle"):
        child(styles, "p", name)
    parts["ppt/slideMasters/slideMaster1.xml"] = xml_bytes(master)
    parts["ppt/slideMasters/_rels/slideMaster1.xml.rels"] = xml_bytes(relationships((("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"), ("rId2", "theme", "../theme/theme1.xml"))))
    layout = element("p", "sldLayout", {"type": "blank", "preserve": "1"})
    child(layout, "p", "cSld", {"name": "Blank / 空白"}).append(group_tree())
    child(child(layout, "p", "clrMapOvr"), "a", "masterClrMapping")
    parts["ppt/slideLayouts/slideLayout1.xml"] = xml_bytes(layout)
    parts["ppt/slideLayouts/_rels/slideLayout1.xml.rels"] = xml_bytes(relationships((("rId1", "slideMaster", "../slideMasters/slideMaster1.xml"),)))
    parts["ppt/theme/theme1.xml"] = theme_xml()
    parts["ppt/notesMasters/notesMaster1.xml"] = notes_master_xml()
    parts["ppt/notesMasters/_rels/notesMaster1.xml.rels"] = xml_bytes(relationships((("rId1", "theme", "../theme/theme1.xml"),)))
    return parts, "ppt/slideLayouts/slideLayout1.xml", "ppt/notesMasters/notesMaster1.xml", (width, height)


def read_package(path):
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Duplicate ZIP members")
        if len(names) > 10000 or sum(info.file_size for info in archive.infolist()) > 128 * 1024 * 1024:
            raise ValueError("Package exceeds the 10000-part / 128 MiB safety limit")
        for name in names:
            if name.startswith("/") or ".." in name.split("/") or "\\" in name:
                raise ValueError("Unsafe ZIP member: " + name)
        damaged = archive.testzip()
        if damaged:
            raise ValueError("ZIP CRC error: " + damaged)
        return {name: archive.read(name) for name in names if not name.endswith("/")}


def blank_layout(parts):
    candidates = sorted(name for name in parts if name.startswith("ppt/slideLayouts/") and name.endswith(".xml") and "/_rels/" not in name)
    if not candidates:
        raise ValueError("No slide layouts found")
    for name in candidates:
        root = ET.fromstring(parts[name])
        common = root.find("p:cSld", NS)
        label = "" if common is None else common.get("name", "")
        if root.get("type") == "blank" or "blank" in label.lower() or "空白" in label:
            return name, True
    return candidates[0], False


def load_template(path):
    parts = read_package(path)
    for name, data in parts.items():
        if name.endswith((".xml", ".rels")):
            ET.fromstring(data)
    presentation = ET.fromstring(parts["ppt/presentation.xml"])
    size = presentation.find("p:sldSz", NS)
    if size is None:
        raise ValueError("Template has no slide size")
    dimensions = (int(size.attrib["cx"]), int(size.attrib["cy"]))
    if min(dimensions) <= 0:
        raise ValueError("Template slide dimensions must be positive")
    layout, is_blank = blank_layout(parts)
    masters = related_parts(parts, layout, "slideMaster")
    if not masters or masters[0] not in parts:
        raise ValueError("Selected layout has no valid slide master")
    if not related_parts(parts, masters[0], "theme"):
        raise ValueError("Selected slide master has no theme")
    removed = {name for name in parts if name.startswith(("ppt/slides/", "ppt/notesSlides/"))}
    parts = {name: data for name, data in parts.items() if name not in removed}
    for name in list(parts):
        if name.endswith(".rels"):
            root = ET.fromstring(parts[name])
            for relation in list(root):
                if relation.get("TargetMode") != "External" and resolve_target(rels_source(name), relation.get("Target", "")) in removed:
                    root.remove(relation)
            parts[name] = xml_bytes(root)
    types = ET.fromstring(parts["[Content_Types].xml"])
    for node in list(types):
        if node.get("PartName", "").lstrip("/") in removed:
            types.remove(node)
    parts["[Content_Types].xml"] = xml_bytes(types)
    for node in list(presentation):
        if node.tag in {tag("p", "sldIdLst"), tag("p", "custShowLst")}:
            presentation.remove(node)
        elif node.tag == tag("p", "extLst"):
            for extension in list(node):
                if any(descendant.tag.rsplit("}", 1)[-1] in {"sectionLst", "sldIdLst"} for descendant in extension.iter()):
                    node.remove(extension)
    insertion = next((index for index, node in enumerate(presentation) if node.tag == tag("p", "sldSz")), len(presentation))
    presentation.insert(insertion, element("p", "sldIdLst"))
    notes_masters = related_parts(parts, "ppt/presentation.xml", "notesMaster")
    if notes_masters:
        notes_master = notes_masters[0]
        if notes_master not in parts:
            raise ValueError("Template notes master is missing")
    else:
        notes_master = "ppt/notesMasters/notesMaster-generated.xml"
        parts[notes_master] = notes_master_xml()
        theme = related_parts(parts, masters[0], "theme")[0]
        parts[rels_name(notes_master)] = xml_bytes(relationships((("rId1", "theme", posixpath.relpath(theme, posixpath.dirname(notes_master))),)))
        relations = ET.fromstring(parts["ppt/_rels/presentation.xml.rels"])
        relationship_id = add_relationship(relations, "notesMaster", posixpath.relpath(notes_master, "ppt"))
        parts["ppt/_rels/presentation.xml.rels"] = xml_bytes(relations)
        existing = presentation.find("p:notesMasterIdLst", NS)
        if existing is not None:
            presentation.remove(existing)
        listing = element("p", "notesMasterIdLst")
        child(listing, "p", "notesMasterId", {tag("r", "id"): relationship_id})
        presentation.insert(1, listing)
    parts["ppt/presentation.xml"] = xml_bytes(presentation)
    return parts, layout, notes_master, dimensions, is_blank


def protected_regions(parts, layout, dimensions):
    regions = []
    for part in [layout] + related_parts(parts, layout, "slideMaster"):
        for shape in ET.fromstring(parts[part]).findall(".//p:sp", NS):
            placeholder = shape.find("p:nvSpPr/p:nvPr/p:ph", NS)
            transform = shape.find("p:spPr/a:xfrm", NS)
            if transform is None:
                continue
            offset, extent = transform.find("a:off", NS), transform.find("a:ext", NS)
            if offset is None or extent is None:
                continue
            top = int(offset.get("y", 0))
            bottom = top + int(extent.get("cy", 0))
            footer = placeholder is not None and placeholder.get("type") in {"ftr", "sldNum", "dt"}
            decoration = placeholder is None
            if footer or (decoration and top >= dimensions[1] * 0.80):
                regions.append({"part": part, "edge": "bottom", "y_emu": top})
            elif decoration and top < dimensions[1] * 0.15 and bottom <= dimensions[1] * 0.25:
                regions.append({"part": part, "edge": "top", "y_emu": bottom})
    return regions


def display_units(text):
    return sum(0 if unicodedata.combining(character) else (1.0 if unicodedata.east_asian_width(character) in {"W", "F"} else 0.55) for character in text)


def estimated_lines(text, width, font_size):
    capacity = max(1, width * 72 / max(font_size, 1))
    return sum(max(1, math.ceil(display_units(line) / capacity)) for line in text.split("\n"))


def estimate_height(paragraphs, width, font_size, bullet=False):
    available = max(0.1, width - 0.16 - (0.25 if bullet else 0))
    return sum(estimated_lines(text, available, font_size) * font_size * 1.15 / 72 + (7 if bullet else 2) / 72 for text in paragraphs) + 0.08


def effective_notes(slide):
    if nonempty(slide.get("notes")):
        return slide["notes"]
    return "[待补充 / NOTES PENDING] 过渡：待补充；强调：待补充；答疑补充：回到以下证据定位核对，不据此作新结论。"


def source_short(outline):
    source = outline["source"]
    title = source["paper_title"]
    return title if len(title) <= 42 else title[:39] + "…"


def slide_xml(outline, slide, slide_no, total, dimensions, use_template, regions):
    width, height = (value / EMU for value in dimensions)
    scale = min(max(1, min(width / (40 / 3), height / 7.5)), 1.1) if use_template else min(height / 7.5, 1)
    margin = 0.5 * scale
    usable_width = width - 2 * margin
    top = max([0.35 * scale] + [region["y_emu"] / EMU + 0.1 * scale for region in regions if region["edge"] == "top"])
    bottom = min([height - 0.22 * scale] + [region["y_emu"] / EMU - 0.1 * scale for region in regions if region["edge"] == "bottom"])
    footer_y = bottom - 0.28 * scale
    evidence_y = footer_y - 0.68 * scale
    root = element("p", "sld", {"showMasterSp": "1"})
    common = child(root, "p", "cSld", {"name": slide["title"]})
    if not use_template:
        solid(child(child(common, "p", "bg"), "p", "bgPr"), "FCFBF8")
    tree = group_tree()
    common.append(tree)
    text_color = "tx1" if use_template else "262B29"
    accent = "accent1" if use_template else "247A70"
    is_title = slide["kind"] == "title"
    title_size = (32 if is_title else 30) * scale
    title_height = 1.12 * scale
    if estimate_height([slide["title"]], usable_width, title_size) > title_height:
        title_size = 28 * scale
    text_shape(tree, 2, "Title", (margin, top, usable_width, title_height), [slide["title"]], title_size, text_color=text_color, scheme=use_template, bold=True)
    claim_y = top + 1.25 * scale
    claim_height = 0.92 * scale
    claim = slide.get("claim", "")
    text_shape(tree, 3, "Claim accent", (margin, claim_y, 0.055 * scale, claim_height), [""], 1, fill=accent, scheme=use_template)
    text_shape(tree, 4, "Claim", (margin + 0.12 * scale, claim_y, usable_width - 0.12 * scale, claim_height), [claim], 20 * scale, fill=None if use_template else "EFF4F0", text_color=text_color, scheme=use_template, bold=True)
    body_y = claim_y + claim_height + 0.2 * scale
    body_height = max(0.12, evidence_y - 0.17 * scale - body_y)
    paragraphs = slide["bullets"]
    if is_title:
        paragraphs = [outline[field] for field in ("subtitle", "authors") if outline[field]] + [outline["source"]["paper_title"] + " · " + outline["source"]["venue"] + " · " + str(outline["source"]["year"])] + paragraphs
    font_size = 18 * scale
    while font_size > 14 * scale and estimate_height(paragraphs, usable_width, font_size, not is_title) > body_height:
        font_size = max(14 * scale, font_size - 0.5 * scale)
    text_shape(tree, 5, "Body", (margin, body_y, usable_width, body_height), paragraphs, font_size, text_color=text_color, scheme=use_template, bullet=not is_title)
    locators = " · ".join(entry["locator"] for entry in slide["evidence"])
    text_shape(tree, 6, "Evidence locator", (margin, evidence_y, usable_width, 0.58 * scale), ["Evidence: " + locators], 10.5 * scale, text_color=text_color, scheme=use_template)
    references = " · ".join(value for value in (slide.get("figure_ref"), slide.get("table_ref")) if value)
    footer = str(slide_no) + "/" + str(total) + "  |  " + source_short(outline) + ("  |  " + references if references else "")
    text_shape(tree, 7, "Page and source footer", (margin, footer_y, usable_width, 0.28 * scale), [footer], 10 * scale, text_color=text_color, scheme=use_template)
    child(child(root, "p", "clrMapOvr"), "a", "masterClrMapping")
    return xml_bytes(root)


def notes_xml(slide):
    root = element("p", "notes")
    tree = group_tree()
    child(root, "p", "cSld").append(tree)
    paragraphs = [effective_notes(slide), "Evidence / 证据定位（原文摘录，非新增结论）："]
    for entry in slide["evidence"]:
        paragraphs.append(entry["locator"] + " | " + entry["quote_or_value"] + " | " + entry["note"])
    text_shape(tree, 2, "Speaker notes and evidence", (0.6, 1, 6.3, 8), paragraphs, 12, placeholder={"type": "body", "idx": "1"})
    child(child(root, "p", "clrMapOvr"), "a", "masterClrMapping")
    return xml_bytes(root)


def metadata(parts, outline):
    core = element("cp", "coreProperties")
    child(core, "dc", "title", text=outline["title"])
    child(core, "dc", "creator", text=outline["authors"])
    child(core, "dc", "description", text="Editable academic slides; evidence and notes are included. Generator " + VERSION)
    for local in ("created", "modified"):
        child(core, "dcterms", local, {tag("xsi", "type"): "dcterms:W3CDTF"}, "2000-01-01T00:00:00Z")
    parts["docProps/core.xml"] = xml_bytes(core)
    application = element("ep", "Properties")
    for local, value in (("Application", "Paper to Academic Slides"), ("Slides", len(outline["slides"])), ("Notes", len(outline["slides"])), ("HiddenSlides", 0), ("AppVersion", VERSION)):
        child(application, "ep", local, text=value)
    parts["docProps/app.xml"] = xml_bytes(application)
    root = ET.fromstring(parts["_rels/.rels"])
    for relation in list(root):
        if relation.get("Type", "").endswith(("/core-properties", "/extended-properties")):
            root.remove(relation)
    relationship_id = add_relationship(root, "metadata/core-properties", "docProps/core.xml")
    next(node for node in root if node.get("Id") == relationship_id).set("Type", NS["rel"] + "/metadata/core-properties")
    add_relationship(root, "extended-properties", "docProps/app.xml")
    parts["_rels/.rels"] = xml_bytes(root)


def update_content_types(parts):
    root = ET.fromstring(parts["[Content_Types].xml"])
    required = {
        "docProps/core.xml": "application/vnd.openxmlformats-package.core-properties+xml",
        "docProps/app.xml": CONTENT_BASE + "extended-properties+xml",
        "ppt/presentation.xml": CONTENT_TYPES["presentation"],
    }
    for name, data in parts.items():
        if name.endswith(".xml") and name.startswith("ppt/"):
            local = ET.fromstring(data).tag.rsplit("}", 1)[-1]
            kind = {"sld": "slide", "sldMaster": "slideMaster", "sldLayout": "slideLayout", "notes": "notesSlide", "notesMaster": "notesMaster", "theme": "theme"}.get(local)
            if kind:
                required[name] = CONTENT_TYPES[kind]
    for node in list(root):
        if node.get("PartName", "").lstrip("/") in required:
            root.remove(node)
    for name, content_type in sorted(required.items()):
        child(root, "ct", "Override", {"PartName": "/" + name, "ContentType": content_type})
    parts["[Content_Types].xml"] = xml_bytes(root)


def write_package(path, parts):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(parts.items()):
            info = zipfile.ZipInfo(name, (2000, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)


def extract_text(root):
    return "\n".join("".join(node.itertext()) for node in root.findall(".//a:t", NS))


def compact(text):
    return "".join(text.split())


def shape_risks(root, dimensions, report, slide_no):
    risks = []
    for shape in root.findall(".//p:sp", NS):
        transform = shape.find("p:spPr/a:xfrm", NS)
        body = shape.find("p:txBody", NS)
        if transform is None or body is None:
            continue
        offset, extent = transform.find("a:off", NS), transform.find("a:ext", NS)
        if offset is None or extent is None:
            continue
        name_node = shape.find("p:nvSpPr/p:cNvPr", NS)
        name = "" if name_node is None else name_node.get("name", "")
        left, top = int(offset.get("x", 0)), int(offset.get("y", 0))
        width, height = int(extent.get("cx", 0)), int(extent.get("cy", 0))
        if min(left, top) < 0 or min(width, height) <= 0 or left + width > dimensions[0] + 10 or top + height > dimensions[1] + 10:
            issue(report, "warnings", "shape_out_of_bounds", "Text box extends beyond slide bounds; reposition it.", slide_no, shape=name)
        properties = body.find("a:bodyPr", NS)
        margins = {field: int(properties.get(field, default)) if properties is not None else int(default) for field, default in (("lIns", "91440"), ("rIns", "91440"), ("tIns", "45720"), ("bIns", "45720"))}
        required_height = (margins["tIns"] + margins["bIns"]) / EMU
        max_lines = 0
        for paragraph in body.findall("a:p", NS):
            text = "".join(node.text or "" for node in paragraph.findall(".//a:t", NS))
            if not text:
                continue
            sizes = [float(node.get("sz")) / 100 for node in paragraph.findall(".//a:rPr", NS) if node.get("sz")]
            size = max(sizes, default=18)
            paragraph_properties = paragraph.find("a:pPr", NS)
            indent = int(paragraph_properties.get("marL", 0)) if paragraph_properties is not None else 0
            available = (width - margins["lIns"] - margins["rIns"] - indent) / EMU
            line_count = estimated_lines(text, available, size)
            max_lines = max(max_lines, line_count)
            spacing = paragraph.find("a:pPr/a:lnSpc/a:spcPct", NS)
            multiple = int(spacing.get("val", "115000")) / 100000 if spacing is not None else 1.15
            after = paragraph.find("a:pPr/a:spcAft/a:spcPts", NS)
            required_height += line_count * size * multiple / 72 + (int(after.get("val", "0")) / 7200 if after is not None else 0)
        if required_height > height / EMU + 0.03:
            risk = {"shape": name, "estimated_height_in": round(required_height, 3), "box_height_in": round(height / EMU, 3)}
            risks.append(risk)
            issue(report, "warnings", "overflow_risk", "Estimated text overflow: split the slide or shorten phrases; do not shrink below the font floor.", slide_no, **risk)
        if name == "Body" and max_lines > 2:
            issue(report, "warnings", "long_bullet", "At least one body paragraph exceeds two estimated lines; move detail to notes.", slide_no, lines=max_lines)
    return risks


def validate_pptx(path, outline=None):
    report = report_base()
    try:
        parts = read_package(path)
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as error:
        issue(report, "errors", "zip", str(error))
        return report
    report["checks"]["zip_integrity"] = True
    roots = {}
    for name, data in parts.items():
        if name.endswith((".xml", ".rels")):
            try:
                roots[name] = ET.fromstring(data)
            except ET.ParseError as error:
                issue(report, "errors", "xml_parse", str(error), part=name)
    report["checks"]["xml_parse"] = not any(item["code"] == "xml_parse" for item in report["errors"])
    required = {"[Content_Types].xml", "_rels/.rels", "docProps/core.xml", "docProps/app.xml", "ppt/presentation.xml", "ppt/_rels/presentation.xml.rels"}
    for name in sorted(required - set(parts)):
        issue(report, "errors", "missing_part", "Required OOXML part is missing.", part=name)
    report["checks"]["required_parts"] = required.issubset(parts)
    if report["errors"]:
        return report
    types = roots["[Content_Types].xml"]
    overrides = {node.get("PartName", "").lstrip("/"): node.get("ContentType") for node in types if node.tag == tag("ct", "Override")}
    for name in overrides:
        if name not in parts:
            issue(report, "errors", "content_type_target", "Content type references a missing part.", part=name)
    for name, root in roots.items():
        if name.endswith(".rels"):
            used = set()
            source = rels_source(name)
            if source and source not in parts:
                issue(report, "errors", "orphan_relationships", "Relationship source is absent.", part=name)
            for relation in root:
                relationship_id = relation.get("Id")
                if not relationship_id or relationship_id in used:
                    issue(report, "errors", "duplicate_relationship_id", "Relationship IDs must be present and unique per part.", part=name)
                used.add(relationship_id)
                if relation.get("TargetMode") != "External":
                    target = resolve_target(source, relation.get("Target", ""))
                    if target not in parts:
                        issue(report, "errors", "relationship_target", "Internal relationship target is absent.", part=name, target=target)
        elif name.endswith(".xml"):
            relation_root = roots.get(rels_name(name))
            ids = set() if relation_root is None else {node.get("Id") for node in relation_root}
            for descendant in root.iter():
                for attribute, value in descendant.attrib.items():
                    if attribute.startswith("{" + NS["r"] + "}") and value not in ids:
                        issue(report, "errors", "unresolved_relationship_id", "XML relationship ID has no corresponding relationship.", part=name, relationship_id=value)
    report["checks"]["relationships"] = not any(item["code"] in {"relationship_target", "duplicate_relationship_id", "unresolved_relationship_id", "orphan_relationships"} for item in report["errors"])
    presentation = roots["ppt/presentation.xml"]
    size = presentation.find("p:sldSz", NS)
    try:
        dimensions = (int(size.attrib["cx"]), int(size.attrib["cy"]))
        if min(dimensions) <= 0:
            raise ValueError("Nonpositive slide size")
    except (AttributeError, KeyError, ValueError):
        issue(report, "errors", "slide_size", "Missing or invalid slide dimensions.")
        return report
    report["checks"]["slide_size_emu"] = list(dimensions)
    slide_ids = presentation.findall("p:sldIdLst/p:sldId", NS)
    relations = {node.get("Id"): node for node in roots["ppt/_rels/presentation.xml.rels"]}
    paths = []
    for node in slide_ids:
        relation = relations.get(node.get(tag("r", "id")))
        if relation is None or not relation.get("Type", "").endswith("/slide"):
            issue(report, "errors", "slide_relationship", "Slide ID does not reference a slide relationship.")
        else:
            paths.append(resolve_target("ppt/presentation.xml", relation.get("Target", "")))
    if not paths:
        issue(report, "errors", "empty_deck", "The presentation has no slides.")
    if len(paths) != len(set(paths)):
        issue(report, "errors", "duplicate_slide", "Several slide IDs reference the same part.")
    actual_slides = {name for name, root in roots.items() if root.tag == tag("p", "sld")}
    if actual_slides != set(paths):
        issue(report, "errors", "slide_inventory", "Slide parts and presentation slide order are not aligned.")
    for kind in ("slideMaster", "notesMaster"):
        destinations = related_parts(parts, "ppt/presentation.xml", kind)
        if not destinations or any(destination not in roots for destination in destinations):
            issue(report, "errors", "master_coverage", "Presentation lacks a valid " + kind + ".")
    report["checks"]["slide_count"] = len(paths)
    report["checks"]["fonts_embedded"] = any(name.startswith("ppt/fonts/") for name in parts)
    report["fonts"] = sorted({node.get("typeface") for root in roots.values() for node in root.iter() if node.get("typeface") and node.tag.startswith("{" + NS["a"] + "}")})
    outline_ok = False
    if outline is not None:
        preflight = validate_outline(outline)
        report["errors"].extend(preflight["errors"])
        report["warnings"].extend(preflight["warnings"])
        outline_ok = preflight["pass"]
        if isinstance(outline, dict) and isinstance(outline.get("slides"), list) and len(outline["slides"]) != len(paths):
            issue(report, "errors", "outline_alignment", "Outline slide count does not match deck slide count.")
            outline_ok = False
        report["checks"]["evidence_coverage"] = 1.0 if outline_ok else 0.0
    else:
        report["checks"]["evidence_coverage"] = None
        issue(report, "warnings", "evidence_not_verified", "Pass --outline to check per-slide evidence alignment and numeric fidelity; the paper itself is never verified by this script.")
    note_count = 0
    for slide_no, path_name in enumerate(paths, 1):
        root = roots.get(path_name)
        if root is None:
            continue
        if overrides.get(path_name) != CONTENT_TYPES["slide"]:
            issue(report, "errors", "slide_content_type", "Slide needs its presentationml.slide content type.", slide_no)
        text = extract_text(root)
        notes_paths = related_parts(parts, path_name, "notesSlide")
        notes_text = ""
        if len(notes_paths) != 1 or notes_paths[0] not in roots:
            issue(report, "errors", "notes_missing", "Each slide needs exactly one valid notesSlide.", slide_no)
        else:
            notes_text = extract_text(roots[notes_paths[0]])
            if not notes_text.strip():
                issue(report, "errors", "notes_empty", "Speaker notes are empty.", slide_no)
            elif compact(notes_text) == compact(text):
                issue(report, "errors", "notes_repeat", "Speaker notes must not be identical to slide text.", slide_no)
            else:
                note_count += 1
            if related_parts(parts, notes_paths[0], "slide") != [path_name] or not related_parts(parts, notes_paths[0], "notesMaster"):
                issue(report, "errors", "notes_relationship", "Notes must reference their own slide and a notes master.", slide_no)
        if not text.strip():
            issue(report, "errors", "empty_slide", "Slide has no editable text.", slide_no)
        layouts = related_parts(parts, path_name, "slideLayout")
        if len(layouts) != 1 or layouts[0] not in roots:
            issue(report, "errors", "layout_missing", "Slide must reference one existing slide layout.", slide_no)
        risks = shape_risks(root, dimensions, report, slide_no)
        slide_report = {"slide_no": slide_no, "part": path_name, "text": text, "notes_text": notes_text, "notes_present": bool(notes_text.strip()), "overflow_risks": risks}
        if outline_ok:
            slide = outline["slides"][slide_no - 1]
            for field in ("title", "claim"):
                if slide.get(field) and slide[field] not in text:
                    issue(report, "errors", "text_alignment", "Outline " + field + " is not present verbatim on its slide.", slide_no)
            for bullet in slide["bullets"]:
                if bullet not in text:
                    issue(report, "errors", "text_alignment", "An outline bullet is missing or changed on its slide.", slide_no)
            for entry in slide["evidence"]:
                if entry["locator"] not in text or any(entry[field] and entry[field] not in notes_text for field in ("locator", "quote_or_value", "note")):
                    issue(report, "errors", "evidence_alignment", "Evidence locator or original evidence text is missing/changed on this slide or in its notes.", slide_no, locator=entry["locator"])
            if effective_notes(slide) not in notes_text:
                issue(report, "errors", "notes_alignment", "Original speaker notes are missing or changed.", slide_no)
            originals = [slide.get("claim", "")] + slide["bullets"] + list(all_strings(slide["evidence"]))
            expected = {match.group() for value in originals for match in NUMBER_RE.finditer(value)}
            available = set(NUMBER_RE.findall(text + "\n" + notes_text))
            missing = sorted(expected - available)
            slide_report["numeric_tokens_missing"] = missing
            if missing:
                issue(report, "warnings", "numeric_fidelity", "Numeric tokens missing from corresponding slide and notes; verify original units manually as well.", slide_no, tokens=missing)
        report["slides"].append(slide_report)
    report["checks"]["notes_coverage"] = note_count / len(paths) if paths else 0.0
    report["checks"]["rendered"] = False
    report["checks"]["render_method"] = "heuristic_only; no rendering engine is invoked"
    report["checks"]["paper_references_verified"] = False
    report["pass"] = not report["errors"]
    return report


def write_maps(out_dir, outline):
    records = []
    for slide_no, slide in enumerate(outline["slides"], 1):
        records.append({"slide_no": slide_no, "title": slide["title"], "claim": slide.get("claim", ""), "figure_ref": slide.get("figure_ref"), "table_ref": slide.get("table_ref"), "evidence": slide["evidence"], "notes_present": True, "notes_placeholder": not nonempty(slide.get("notes"))})
    write_json(out_dir / "evidence_map.json", {"schema_version": "1.0", "source": outline["source"], "slide_count": len(records), "slides": records})
    fields = ["slide_no", "title", "claim", "figure_ref", "table_ref", "evidence_locators", "notes_present"]
    with (out_dir / "evidence_map.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for record in records:
            writer.writerow({**{field: record[field] for field in fields if field != "evidence_locators"}, "evidence_locators": " | ".join(entry["locator"] for entry in record["evidence"])})
    lines = ["# " + outline["title"], "", "Audience: " + outline["audience"], "", "Duration: " + str(outline["duration_min"]) + " min", ""]
    for slide_no, slide in enumerate(outline["slides"], 1):
        lines.extend(["## " + str(slide_no) + ". " + slide["title"], "", "Kind: " + slide["kind"], "", "Claim: " + slide.get("claim", ""), ""])
        lines.extend("- " + bullet for bullet in slide["bullets"])
        lines.extend(["", "Evidence:"] + ["- " + entry["locator"] + " | " + entry["quote_or_value"] + " | " + entry["note"] for entry in slide["evidence"]])
        lines.extend(["", "Notes: " + effective_notes(slide), "", "Timing: " + str(slide.get("timing_sec", "unknown")) + " sec", ""])
    (out_dir / "outline.md").write_text("\n".join(lines), encoding="utf-8")


def build(args):
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    deck_path = out_dir / "presentation.pptx"
    inputs = [Path(args.outline)] + ([Path(args.template)] if args.template else [])
    if any(path.resolve() in {(out_dir / name).resolve() for name in OUTPUT_NAMES} for path in inputs):
        raise ValueError("Input paths must not overwrite build output paths; use a separate output directory.")
    for name in OUTPUT_NAMES:
        path = out_dir / name
        if path.is_file():
            path.unlink()
    try:
        outline_data = Path(args.outline).read_bytes()
        outline = json.loads(outline_data.decode("utf-8-sig"))
    except (OSError, UnicodeError, ValueError) as error:
        report = report_base()
        issue(report, "errors", "outline_read", str(error))
        write_json(out_dir / "validation.json", report)
        return report
    preflight = validate_outline(outline)
    if not preflight["pass"]:
        write_json(out_dir / "validation.json", preflight)
        return preflight
    template_info = {"requested": bool(args.template), "used": False, "sha256": None, "selected_layout": None, "fallback": None}
    if args.template:
        try:
            template_info["sha256"] = sha256(Path(args.template).read_bytes())
            parts, layout, notes_master, dimensions, is_blank = load_template(args.template)
            template_info["used"] = True
            if not is_blank:
                issue(preflight, "warnings", "template_no_blank", "No blank layout: using the first layout, retaining its master. Review placeholder/branding overlap manually.")
        except (OSError, ValueError, KeyError, RuntimeError, zipfile.BadZipFile, ET.ParseError) as error:
            template_info["fallback"] = type(error).__name__ + ": " + str(error)
            issue(preflight, "warnings", "template_fallback", "Template could not be reused; a neutral deck was generated instead. This does NOT satisfy a mandatory-template contract.", reason=template_info["fallback"])
    if not template_info["used"]:
        parts, layout, notes_master, dimensions = new_package(args.aspect)
    template_info["selected_layout"] = layout
    template_info["slide_size_emu"] = list(dimensions)
    regions = protected_regions(parts, layout, dimensions) if template_info["used"] else []
    template_info["protected_regions"] = regions
    preserved = {name: sha256(data) for name, data in parts.items() if name.startswith(("ppt/theme/", "ppt/slideMasters/", "ppt/slideLayouts/", "ppt/notesMasters/")) and not name.endswith(".rels")}
    presentation = ET.fromstring(parts["ppt/presentation.xml"])
    slide_list = presentation.find("p:sldIdLst", NS)
    relations = ET.fromstring(parts["ppt/_rels/presentation.xml.rels"])
    for slide_no, slide in enumerate(outline["slides"], 1):
        slide_name = "ppt/slides/slide" + str(slide_no) + ".xml"
        notes_name = "ppt/notesSlides/notesSlide" + str(slide_no) + ".xml"
        parts[slide_name] = slide_xml(outline, slide, slide_no, len(outline["slides"]), dimensions, template_info["used"], regions)
        parts[notes_name] = notes_xml(slide)
        parts[rels_name(slide_name)] = xml_bytes(relationships((("rId1", "slideLayout", posixpath.relpath(layout, "ppt/slides")), ("rId2", "notesSlide", posixpath.relpath(notes_name, "ppt/slides")))))
        parts[rels_name(notes_name)] = xml_bytes(relationships((("rId1", "notesMaster", posixpath.relpath(notes_master, "ppt/notesSlides")), ("rId2", "slide", posixpath.relpath(slide_name, "ppt/notesSlides")))))
        relationship_id = add_relationship(relations, "slide", posixpath.relpath(slide_name, "ppt"))
        child(slide_list, "p", "sldId", {"id": str(255 + slide_no), tag("r", "id"): relationship_id})
    parts["ppt/presentation.xml"] = xml_bytes(presentation)
    parts["ppt/_rels/presentation.xml.rels"] = xml_bytes(relations)
    metadata(parts, outline)
    update_content_types(parts)
    write_package(deck_path, parts)
    report = validate_pptx(deck_path, outline)
    existing = {json.dumps(item, sort_keys=True, ensure_ascii=False) for item in report["warnings"]}
    report["warnings"].extend(item for item in preflight["warnings"] if json.dumps(item, sort_keys=True, ensure_ascii=False) not in existing)
    report["template"] = template_info
    report["template_fallback"] = template_info["fallback"]
    if template_info["fallback"]:
        issue(report, "errors", "template_not_reused", "Requested template was not used; a neutral preview exists but does not meet the template contract.", reason=template_info["fallback"])
        report["pass"] = False
    report["checks"]["template_parts_preserved"] = all(sha256(parts[name]) == digest for name, digest in preserved.items())
    write_maps(out_dir, outline)
    manifest = {
        "schema_version": "1.0", "generator": "paper-to-academic-slides", "version": VERSION,
        "generator_sha256": sha256(Path(__file__).read_bytes()), "python_version": sys.version.split()[0],
        "outline_sha256": sha256(outline_data), "source": outline["source"], "template": template_info,
        "preserved_style_parts_sha256": preserved, "fonts": report["fonts"],
        "font_policy": "Fonts are not embedded or installed. The viewer resolves missing fonts; re-render on the target machine.",
        "render": {"status": "not_rendered", "method": "heuristic_only", "exports": [], "reviewed_pages": []},
        "changes": ["Build from the hashed outline; original claim/bullet/evidence strings retained; deterministic ZIP timestamps."],
        "artifacts_sha256": {name: sha256((out_dir / name).read_bytes()) for name in ("presentation.pptx", "evidence_map.json", "evidence_map.csv", "outline.md")},
    }
    write_json(out_dir / "version_manifest.json", manifest)
    write_json(out_dir / "validation.json", report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    builder = commands.add_parser("build", help="Build editable PPTX, evidence maps and validation/version records.")
    builder.add_argument("--outline", required=True)
    builder.add_argument("--out-dir", required=True)
    builder.add_argument("--template")
    builder.add_argument("--aspect", choices=("16:9", "4:3"), default="16:9")
    validator = commands.add_parser("validate", help="Inspect OOXML, notes, text, references and overflow risk; never render.")
    validator.add_argument("--pptx", required=True)
    validator.add_argument("--outline")
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            report = build(args)
        else:
            outline = json.loads(Path(args.outline).read_text(encoding="utf-8-sig")) if args.outline else None
            report = validate_pptx(args.pptx, outline)
    except (OSError, ValueError, KeyError, TypeError, OverflowError, ET.ParseError, zipfile.BadZipFile) as error:
        report = report_base()
        issue(report, "errors", "operation_failed", type(error).__name__ + ": " + str(error))
        if args.command == "build":
            out_dir = Path(args.out_dir)
            if out_dir.is_dir():
                write_json(out_dir / "validation.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["pass"] else 2


if __name__ == "__main__":
    sys.exit(main())
