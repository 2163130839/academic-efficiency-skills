#!/usr/bin/env python3
"""离线投稿图导出与文件实测；根目录实现与 scripts/ 副本须保持一致。"""

import argparse
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import uuid
import warnings
import zlib

sys.dont_write_bytecode = True

import matplotlib

matplotlib.use("Agg", force=True)
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import Collection
from matplotlib.colors import to_rgba
from matplotlib.figure import Figure
from matplotlib.image import AxesImage, FigureImage
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, PathPatch
from matplotlib.path import Path as MplPath
from matplotlib.text import Annotation, Text
from matplotlib.textpath import TextPath, TextToPath
from matplotlib.transforms import Affine2D
from PIL import Image


FIELDS = (
    "journal", "file_name", "format", "width_mm", "max_height_mm", "dpi",
    "color_mode", "compression", "transparency_allowed", "fonts",
    "min_line_width_pt", "max_file_size_mb",
)
NUMBER = rb"[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[Ee][-+]?\d+)?"
PDF_TOKENS = re.compile(
    rb"\((?:\\[\s\S]|[^\\()])*\)|<[^<>]*>|/[^\s<>\[\](){}/%]+|"
    + NUMBER + rb"|[A-Za-z][A-Za-z0-9*]*|[\[\]]"
)


def finite_number(value, name, positive=True):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} 必须是数值")
    if not math.isfinite(value) or (positive and value <= 0):
        raise ValueError(f"{name} 必须是有限正数")
    return float(value)


def validate_requirements(requirements):
    if not isinstance(requirements, dict):
        raise ValueError("要求 JSON 顶层必须是对象")
    missing = set(FIELDS) - requirements.keys()
    if missing:
        raise ValueError("缺少字段: " + ", ".join(sorted(missing)))
    name = requirements["file_name"]
    if (not isinstance(name, str) or not name.strip() or name in (".", "..", "preflight.json")
            or "/" in name or "\\" in name or "\x00" in name):
        raise ValueError("file_name 必须是输出目录内的单一文件名，不能覆盖 preflight.json")
    if not isinstance(requirements["journal"], str):
        raise ValueError("journal 必须是字符串")
    if requirements["format"] not in ("TIFF", "PDF", "EPS"):
        raise ValueError("format 仅支持 TIFF/PDF/EPS")
    for key in ("width_mm", "max_height_mm", "max_file_size_mb"):
        finite_number(requirements[key], key)
    dpi = finite_number(requirements["dpi"], "dpi")
    if not 300 <= dpi <= 1200 or dpi != int(dpi):
        raise ValueError("dpi 必须是 300 至 1200 的整数")
    if not isinstance(requirements["transparency_allowed"], bool):
        raise ValueError("transparency_allowed 必须是布尔值")
    if requirements["format"] == "TIFF":
        if requirements["color_mode"] not in ("RGB", "CMYK", "Grayscale"):
            raise ValueError("TIFF color_mode 仅支持 RGB/CMYK/Grayscale")
        if requirements["compression"] not in (None, "LZW"):
            raise ValueError("TIFF compression 仅支持 LZW/null")
        if requirements["fonts"] is not None or requirements["min_line_width_pt"] is not None:
            raise ValueError("TIFF 不适用 fonts/min_line_width_pt，必须为 null")
    else:
        if requirements["color_mode"] not in (None, "RGB", "CMYK", "Grayscale"):
            raise ValueError("非 TIFF color_mode 只能为 null 或 RGB/CMYK/Grayscale 记录值")
        if requirements["compression"] is not None:
            raise ValueError("PDF/EPS 不适用 compression，必须为 null")
        if requirements["fonts"] not in (None, "embed", "outline"):
            raise ValueError("fonts 仅支持 embed/outline/null")
        if requirements["min_line_width_pt"] is not None:
            finite_number(requirements["min_line_width_pt"], "min_line_width_pt")
    return requirements


def force_rcparams(requirements):
    minimum = requirements.get("min_line_width_pt") or 0
    lower = float(minimum) * 1.06 if requirements["format"] != "TIFF" else 0
    if requirements["format"] == "EPS" and minimum:
        lower = max(lower, math.ceil(minimum * 10) / 10)
    matplotlib.rcParams.update({
        "savefig.bbox": None, "savefig.transparent": False,
        "savefig.facecolor": "white", "figure.facecolor": "white",
        "axes.facecolor": "white", "pdf.fonttype": 42, "ps.fonttype": 42,
        "svg.fonttype": "none", "pdf.use14corefonts": False,
        "ps.useafm": False, "text.usetex": False,
        "image.composite_image": False,
    })
    for key in ("axes.linewidth", "grid.linewidth", "lines.linewidth",
                "patch.linewidth", "hatch.linewidth", "xtick.major.width",
                "xtick.minor.width", "ytick.major.width", "ytick.minor.width"):
        matplotlib.rcParams[key] = max(float(matplotlib.rcParams[key]), lower)
    return lower


def load_figure(script_path, requirements):
    module_name = "_artwork_" + uuid.uuid4().hex
    spec = importlib.util.spec_from_file_location(module_name, script_path)
    if spec is None or spec.loader is None:
        raise ValueError("无法导入作图脚本")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    original_path = list(sys.path)
    original_rc = matplotlib.rcParams.copy()
    sys.path.insert(0, str(Path(script_path).resolve().parent))
    try:
        spec.loader.exec_module(module)
        force_rcparams(requirements)
        if not callable(getattr(module, "make_figure", None)):
            raise ValueError("作图脚本须提供 make_figure()")
        figure = module.make_figure()
        force_rcparams(requirements)
        if not isinstance(figure, Figure):
            raise ValueError("make_figure() 必须返回 matplotlib.figure.Figure")
        return figure
    finally:
        sys.path[:] = original_path
        sys.modules.pop(module_name, None)
        matplotlib.rcParams.update(original_rc)


def all_artists(figure):
    artists = list(figure.findobj())
    artists.extend(text.get_bbox_patch() for text in figure.findobj(Text)
                   if text.get_bbox_patch() is not None)
    return artists


def visible_texts(figure):
    return [text for text in figure.findobj(Text)
            if text.get_visible() and text.get_text().strip()
            and (text.axes is None or text.axes.get_visible())]


def text_overflows(figure, renderer, tolerance=2):
    bounds = figure.bbox
    overflow = []
    for text in visible_texts(figure):
        extent = text.get_window_extent(renderer)
        if not np.all(np.isfinite(extent.extents)):
            continue
        if (extent.x0 < -tolerance or extent.y0 < -tolerance
                or extent.x1 > bounds.width + tolerance
                or extent.y1 > bounds.height + tolerance):
            overflow.append((text, extent))
    return overflow


def arrange_figure(figure, requirements, notes):
    original_width, original_height = figure.get_size_inches()
    width = requirements["width_mm"] / 25.4
    height = min(width * original_height / original_width,
                 requirements["max_height_mm"] / 25.4)
    figure.set_size_inches(width, height, forward=True)
    figure.set_facecolor("white")
    for axes in figure.axes:
        axes.set_facecolor("white")
        axes.set_rasterization_zorder(None)
    factor = min(1.05, max(0.72, width / original_width))
    figure.canvas.draw()
    for text in figure.findobj(Text):
        text.set_fontsize(text.get_fontsize() * factor)
        text.set_usetex(False)
    constrained = figure.get_constrained_layout()
    for attempt in range(7):
        with warnings.catch_warnings(record=True):
            warnings.simplefilter("always")
            if constrained:
                figure.set_constrained_layout(True)
            else:
                figure.tight_layout(pad=0.6)
            figure.canvas.draw()
        renderer = figure.canvas.get_renderer()
        if not text_overflows(figure, renderer):
            break
        if attempt < 6:
            for text in figure.findobj(Text):
                text.set_fontsize(text.get_fontsize() * 0.92)
    # Locator 可能把边界刻度放在 xlim/y­lim 外，tight_layout 不总会计入这类刻度。
    # 给所有 axes 留出真实的像素边距，而不改变数据、曲线或刻度内容。
    for _ in range(12):
        figure.canvas.draw()
        if not text_overflows(figure, figure.canvas.get_renderer()):
            break
        for axes in figure.axes:
            position = axes.get_position()
            margin_x = min(0.025, position.width * 0.12)
            margin_y = min(0.025, position.height * 0.12)
            axes.set_position([position.x0 + margin_x, position.y0 + margin_y,
                               max(position.width - 2 * margin_x, 0.01),
                               max(position.height - 2 * margin_y, 0.01)])
    if hasattr(figure, "set_layout_engine"):
        figure.set_layout_engine(None)
    else:
        figure.set_constrained_layout(False)
        figure.set_tight_layout(False)
    for legend in figure.findobj(matplotlib.legend.Legend):
        frame = legend.get_window_extent(figure.canvas.get_renderer())
        shift_x = max(2 - frame.x0, 0) - max(frame.x1 - figure.bbox.width + 2, 0)
        shift_y = max(2 - frame.y0, 0) - max(frame.y1 - figure.bbox.height + 2, 0)
        if shift_x or shift_y:
            anchor = legend.get_bbox_to_anchor().translated(shift_x, shift_y)
            legend.set_bbox_to_anchor(anchor.transformed(figure.transFigure.inverted()),
                                      transform=figure.transFigure)
    figure.canvas.draw()
    for text, extent in text_overflows(figure, figure.canvas.get_renderer()):
        shift_x = max(2 - extent.x0, 0) - max(extent.x1 - figure.bbox.width + 2, 0)
        shift_y = max(2 - extent.y0, 0) - max(extent.y1 - figure.bbox.height + 2, 0)
        position = text.get_transform().transform(text.get_position())
        new_position = text.get_transform().inverted().transform(
            position + np.array([shift_x, shift_y]))
        text.set_position(new_position)
    figure.canvas.draw()
    remaining = text_overflows(figure, figure.canvas.get_renderer())
    if remaining:
        notes.append("布局仍有超出画幅的文字: " + "; ".join(
            text.get_text() for text, extent in remaining))
    return width, height


def opaque_color(color, alpha=None):
    if isinstance(color, str) and color.lower() == "none":
        return "none"
    rgba = np.asarray(to_rgba(color), dtype=float)
    opacity = rgba[3] if alpha is None else float(alpha)
    return tuple(rgba[:3] * opacity + (1 - opacity)) + (1.0,)


def opaque_colors(colors):
    colors = np.array(colors, dtype=float, copy=True)
    if colors.size == 0:
        return colors
    colors[:, :3] = colors[:, :3] * colors[:, 3:4] + 1 - colors[:, 3:4]
    colors[:, 3] = 1
    return colors


def flatten_transparency(figure):
    for artist in all_artists(figure):
        alpha = artist.get_alpha()
        if isinstance(artist, (AxesImage, FigureImage)):
            data = artist.get_array()
            rgba = artist.to_rgba(data, bytes=False, norm=True)
            opacity = rgba[..., 3:4].copy()
            if alpha is not None:
                opacity *= np.asarray(alpha)[..., np.newaxis] if np.ndim(alpha) else alpha
            rgb = rgba[..., :3] * opacity + 1 - opacity
            artist.set_alpha(None)
            artist.set_data(np.uint8(np.clip(rgb * 255 + 0.5, 0, 255)))
        elif isinstance(artist, Line2D):
            colors = (artist.get_color(), artist.get_markerfacecolor(),
                      artist.get_markeredgecolor(), artist.get_markerfacecoloralt())
            artist.set_alpha(None)
            for setter, color in zip((artist.set_color, artist.set_markerfacecolor,
                                      artist.set_markeredgecolor, artist.set_markerfacecoloralt),
                                     colors):
                if color is not None:
                    setter(opaque_color(color, alpha))
        elif isinstance(artist, Collection):
            faces, edges = artist.get_facecolors().copy(), artist.get_edgecolors().copy()
            artist.set_alpha(None)
            artist.set_facecolors(opaque_colors(faces))
            artist.set_edgecolors(opaque_colors(edges))
            if hasattr(artist, "_hatch_color"):
                artist._hatch_color = opaque_color(artist._hatch_color, alpha)
        elif isinstance(artist, Patch):
            face, edge = artist.get_facecolor(), artist.get_edgecolor()
            artist.set_alpha(None)
            artist.set_facecolor(opaque_color(face, alpha) if face[3] else "none")
            artist.set_edgecolor(opaque_color(edge, alpha) if edge[3] else "none")
            if hasattr(artist, "_hatch_color"):
                artist._hatch_color = opaque_color(artist._hatch_color, alpha)
        elif isinstance(artist, Text):
            color = artist.get_color()
            artist.set_alpha(None)
            artist.set_color(opaque_color(color, alpha))
        elif alpha is not None and np.ndim(alpha) == 0 and alpha < 1:
            artist.set_alpha(1)
    figure.set_facecolor("white")


def normalize_linewidths(figure, lower):
    for artist in all_artists(figure):
        if artist.get_rasterized():
            artist.set_rasterized(False)
        if not lower:
            continue
        if isinstance(artist, Line2D):
            if artist.get_linewidth() > 0:
                artist.set_linewidth(max(lower, artist.get_linewidth()))
            marker = artist.get_marker()
            if marker not in (None, "None", "none", "", " ") and artist.get_markeredgewidth() > 0:
                artist.set_markeredgewidth(max(lower, artist.get_markeredgewidth()))
        elif isinstance(artist, Patch):
            if artist.get_linewidth() <= 0:
                artist.set_edgecolor("none")
            elif artist.get_edgecolor()[3] > 0:
                artist.set_linewidth(max(lower, artist.get_linewidth()))
        elif isinstance(artist, Collection):
            widths = np.asarray(artist.get_linewidths(), dtype=float)
            if artist.get_edgecolors().size:
                artist.set_linewidths(np.maximum(widths, lower) if widths.size else [lower])


def prepare_images(figure, dpi, notes):
    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    for image in figure.findobj(AxesImage):
        if not image.get_visible():
            continue
        bbox = image.get_window_extent(renderer)
        data = image.get_array()
        target_width = max(data.shape[1], math.ceil(abs(bbox.width) / figure.dpi * dpi) + 2)
        target_height = max(data.shape[0], math.ceil(abs(bbox.height) / figure.dpi * dpi) + 2)
        capped = max(target_width, target_height) > 6000
        target_width, target_height = min(target_width, 6000), min(target_height, 6000)
        if (target_height, target_width) != data.shape[:2]:
            rows = np.minimum((np.arange(target_height) * data.shape[0] / target_height).astype(int),
                              data.shape[0] - 1)
            columns = np.minimum((np.arange(target_width) * data.shape[1] / target_width).astype(int),
                                 data.shape[1] - 1)
            extent = image.get_extent()
            image.set_data(data[rows[:, None], columns[None, :]])
            image.set_extent(extent)
            notes.append("显示图像按最近邻重采样以满足嵌入像素密度；不代表恢复原始细节")
        image.set_interpolation("none" if capped else "nearest")
        image.set_resample(True)
        if capped:
            notes.append("位图单边封顶 6000 像素；最终有效 dpi 以文件实测为准")


def outline_text(figure):
    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    display_to_figure = figure.transFigure.inverted().frozen()
    records = []
    for text in visible_texts(figure):
        original_extent = text.get_window_extent(renderer).frozen()
        position = text.get_transform().transform((text.convert_xunits(text._x),
                                                   text.convert_yunits(text._y)))
        if not np.all(np.isfinite(position)):
            continue
        layout = text._get_layout(renderer)[1]
        patches = []
        for line, dimensions, offset_x, offset_y in layout:
            if not line.strip():
                continue
            try:
                path = TextPath((0, 0), line, prop=text.get_fontproperties(),
                                size=text.get_fontsize(), usetex=False)
            except (ValueError, RuntimeError):
                clean, ismath = text._preprocess_math(line)
                converter = TextToPath()
                vertices, codes = converter.get_text_path(text.get_fontproperties(), clean, ismath)
                path = MplPath(vertices, codes).transformed(
                    Affine2D().scale(text.get_fontsize() / converter.FONT_SCALE))
            # _get_layout 返回已经完成对齐、行距、旋转的基线偏移，不拉伸文字外框。
            transform = (Affine2D().scale(figure.dpi / 72).rotate_deg(text.get_rotation())
                         .translate(position[0] + offset_x, position[1] + offset_y)
                         + display_to_figure + figure.transFigure)
            patch = PathPatch(path, transform=transform, facecolor=text.get_color(),
                              edgecolor="none", linewidth=0, alpha=text.get_alpha(),
                              clip_on=False, zorder=100 + text.get_zorder())
            figure.add_artist(patch)
            patches.append(patch)
        decorations = [text.get_bbox_patch()]
        if isinstance(text, Annotation):
            decorations.append(text.arrow_patch)
        for decoration in decorations:
            if decoration is not None and decoration.get_visible():
                path = decoration.get_path().transformed(decoration.get_transform())
                figure.add_artist(PathPatch(
                    path, transform=display_to_figure + figure.transFigure,
                    facecolor=decoration.get_facecolor(), edgecolor=decoration.get_edgecolor(),
                    linewidth=decoration.get_linewidth(), clip_on=False,
                    zorder=99 + text.get_zorder()))
        text.set_visible(False)
        records.append((original_extent, patches))
    return records


def save_artwork(figure, requirements, output_path, notes):
    dpi = requirements["dpi"]
    options = dict(dpi=dpi, bbox_inches=None, pad_inches=0,
                   facecolor="white", transparent=False)
    if requirements["format"] == "TIFF":
        width, height = figure.get_size_inches()
        pixels = (round(width * dpi), round(height * dpi))
        figure.set_size_inches((pixels[0] + 0.001) / dpi, (pixels[1] + 0.001) / dpi)
        buffer = io.BytesIO()
        figure.savefig(buffer, format="png", **options)
        buffer.seek(0)
        with Image.open(buffer) as rendered:
            rgb = Image.new("RGB", rendered.size, "white")
            if "A" in rendered.getbands():
                rgb.paste(rendered.convert("RGB"), mask=rendered.getchannel("A"))
            else:
                rgb.paste(rendered.convert("RGB"))
        mode = {"RGB": "RGB", "CMYK": "CMYK", "Grayscale": "L"}[requirements["color_mode"]]
        converted = rgb.convert(mode)
        compression = "tiff_lzw" if requirements["compression"] == "LZW" else "raw"
        converted.save(output_path, format="TIFF", dpi=(dpi, dpi), compression=compression)
        if output_path.stat().st_size > requirements["max_file_size_mb"] * 1048576 and compression == "raw":
            converted.save(output_path, format="TIFF", dpi=(dpi, dpi), compression="tiff_lzw")
            notes.append("未压缩 TIFF 超大小上限，已改用无损 LZW；compression 实测如实报告")
    else:
        figure.savefig(output_path, format=requirements["format"].lower(), **options)
        if not requirements["transparency_allowed"]:
            sanitize_pdf_alpha(output_path)


def sanitize_pdf_alpha(path):
    """将 Matplotlib 为 edgecolor='none' 产生的零 alpha 状态改为不透明状态。"""
    data = Path(path).read_bytes()
    cleaned = re.sub(rb"(/(?:CA|ca)\s+)0(?:\.0*)?(?=\s|/|>)", rb"\g<1>1", data)
    if cleaned != data:
        Path(path).write_bytes(cleaned)


def pdf_objects(data):
    objects = {}
    streams = {}
    for match in re.finditer(rb"(?m)(\d+)\s+\d+\s+obj\b(.*?)endobj", data, re.S):
        number = int(match.group(1))
        body = match.group(2).strip()
        stream_match = re.search(rb"\bstream\r?\n", body)
        if stream_match:
            header = body[:stream_match.start()]
            content = body[stream_match.end():]
            length = re.search(rb"/Length\s+(\d+)(?!\s+\d+\s+R)\b", header)
            if length:
                content = content[:int(length.group(1))]
            else:
                content = content.rsplit(b"endstream", 1)[0].rstrip(b"\r\n")
            if b"/FlateDecode" in header:
                try:
                    content = zlib.decompress(content)
                except zlib.error as error:
                    raise ValueError(f"PDF 内容流 {number} 解压失败") from error
            streams[number] = content
            body = header
        objects[number] = body
    return objects, streams


def pdf_matrix(values):
    first, second, third, fourth, fifth, sixth = values
    return np.array([[first, third, fifth], [second, fourth, sixth], [0, 0, 1]], dtype=float)


def inspect_pdf_fallback(path):
    data = Path(path).read_bytes()
    objects, streams = pdf_objects(data)
    pages = [body for body in objects.values() if re.search(rb"/Type\s*/Page\b", body)]
    media = re.search(rb"/MediaBox\s*\[([^]]+)\]", pages[0] if pages else data)
    if media is None:
        media = re.search(rb"/MediaBox\s*\[([^]]+)\]", data)
    if media is None:
        raise ValueError("PDF 缺少可读 MediaBox")
    box = [float(item) for item in re.findall(NUMBER, media.group(1))]
    image_objects = [body for body in objects.values()
                     if re.search(rb"/Subtype\s*/Image\b", body)]
    fonts = {number: body for number, body in objects.items()
             if re.search(rb"/Type\s*/Font\b", body)}

    def embedded(number, seen=None):
        seen = set() if seen is None else seen
        if number in seen:
            return False
        seen.add(number)
        body = objects.get(number, b"")
        if re.search(rb"/FontFile(?:2|3)?\s+\d+\s+\d+\s+R", body):
            return True
        return any(embedded(int(reference), seen) for reference in
                   re.findall(rb"(\d+)\s+\d+\s+R", body))

    types = {match.group(1).decode("ascii") for body in fonts.values()
             for match in re.finditer(rb"/Subtype\s*/([^\s/<>]+)", body)}
    types.discard("Type0")
    if "CIDFontType2" in types:
        types.remove("CIDFontType2")
        types.add("TrueType")
    all_embedded = bool(fonts) and all(embedded(number) for number in fonts)
    type3 = any(re.search(rb"/Subtype\s*/Type3\b", body) for body in fonts.values())
    has_text = any(re.search(rb"BT\b(?:(?!ET\b).)*\b(?:Tj|TJ)\b", stream, re.S)
                   for stream in streams.values())
    transparent = False
    for body in objects.values():
        if re.search(rb"/SMask\s+(?!/None\b)", body):
            transparent = True
        if any(float(value) < 1 - 1e-8 for value in
               re.findall(rb"/(?:CA|ca)\s+(" + NUMBER + rb")", body)):
            transparent = True
    resources = {name: int(reference) for body in objects.values()
                 for name, reference in re.findall(rb"/([^\s<>/]+)\s+(\d+)\s+\d+\s+R", body)}
    widths, image_dpis = [], []

    def scan(stream_number, ctm=None, linewidth=1.0, active=None):
        active = set() if active is None else active
        if stream_number in active:
            return
        active = active | {stream_number}
        ctm = np.eye(3) if ctm is None else ctm.copy()
        content = re.sub(rb"BT\b.*?\bET", b"", streams.get(stream_number, b""), flags=re.S)
        content = re.sub(rb"%[^\r\n]*", b"", content)
        operands, stack = [], []
        for token in PDF_TOKENS.findall(content):
            if re.fullmatch(NUMBER, token):
                operands.append(float(token))
                continue
            if token.startswith(b"/"):
                operands.append(token[1:])
                continue
            if token == b"q":
                stack.append((ctm.copy(), linewidth))
            elif token == b"Q" and stack:
                ctm, linewidth = stack.pop()
            elif token == b"cm" and len(operands) >= 6:
                ctm = ctm @ pdf_matrix(operands[-6:])
            elif token == b"w" and operands:
                linewidth = operands[-1]
            elif token in (b"S", b"s", b"B", b"B*", b"b", b"b*"):
                widths.append(linewidth * float(np.linalg.svd(ctm[:2, :2], compute_uv=False).min()))
            elif token == b"Do" and operands:
                target = resources.get(operands[-1])
                body = objects.get(target, b"")
                if re.search(rb"/Subtype\s*/Image\b", body):
                    pixel_width = re.search(rb"/Width\s+(\d+)", body)
                    pixel_height = re.search(rb"/Height\s+(\d+)", body)
                    # Matplotlib 的图像 Do 作用于单位方形；累计 cm 含父 Form 变换。
                    # 此回退按两条像素轴长度估算有效 dpi；剪切/非标准 PDF 用 fitz 精测。
                    lengths = np.linalg.norm(ctm[:2, :2], axis=0)
                    if pixel_width and pixel_height and np.all(lengths > 0):
                        image_dpis.append(min(int(pixel_width.group(1)) * 72 / lengths[0],
                                              int(pixel_height.group(1)) * 72 / lengths[1]))
                elif re.search(rb"/Subtype\s*/Form\b", body):
                    matrix = re.search(rb"/Matrix\s*\[([^]]+)\]", body)
                    child = ctm
                    if matrix:
                        child = ctm @ pdf_matrix([float(value) for value in
                                                  re.findall(NUMBER, matrix.group(1))])
                    scan(target, child, linewidth, active)
            operands = []

    for page in pages:
        contents = re.search(rb"/Contents\s*(\[[^]]+\]|\d+\s+\d+\s+R)", page)
        if contents:
            for reference in re.findall(rb"(\d+)\s+\d+\s+R", contents.group(1)):
                scan(int(reference))
    pattern_widths = [float(value) for number, body in objects.items()
                      if re.search(rb"/PatternType\s+1\b", body)
                      for value in re.findall(rb"(" + NUMBER + rb")\s+w\b", streams.get(number, b""))]
    widths.extend(pattern_widths)
    label = ", ".join(sorted(types)) or ("unknown" if fonts else "none")
    if fonts:
        label += " (embedded)" if all_embedded else " (not fully embedded)"
    return dict(format="PDF" if data.startswith(b"%PDF-") else "unknown", pages=len(pages),
                width_mm=(box[2] - box[0]) / 72 * 25.4,
                height_mm=(box[3] - box[1]) / 72 * 25.4,
                fonts=label, font_count=len(fonts), embedded=all_embedded,
                type3=bool(type3), has_text=bool(has_text),
                min_line_width_pt=min(widths) if widths else None,
                dpi=min(image_dpis) if image_dpis else None, image_count=len(image_objects),
                transparency="present" if transparent else "none", parser="stdlib-pdf")


def inspect_pdf(path, prefer_fitz=True):
    if prefer_fitz:
        try:
            import fitz
        except ImportError:
            pass
        else:
            try:
                return inspect_pdf_fitz(path, fitz)
            except Exception as error:
                fallback = inspect_pdf_fallback(path)
                fallback["parser_note"] = "fitz 实测失败，使用标准库回退: " + str(error)
                return fallback
    return inspect_pdf_fallback(path)


def inspect_pdf_fitz(path, fitz):
    """fitz 路径量测页面、字体、描边与位图；失败由调用方切换标准库。"""
    with fitz.open(str(path)) as document:
        page = document[0]
        result = dict(format="PDF", pages=len(document), width_mm=page.rect.width / 72 * 25.4,
                      height_mm=page.rect.height / 72 * 25.4,
                      fonts="none", font_count=0, embedded=False, type3=False,
                      has_text=bool(page.get_text().strip()), min_line_width_pt=None,
                      dpi=None, image_count=0, transparency="none", parser="fitz")
        fonts = page.get_fonts(full=True)
        embedded_flags, font_types = [], set()
        for font in fonts:
            reference, _extension, kind = font[:3]
            font_types.add(kind)
            embedded = False
            if reference:
                try:
                    extracted = document.extract_font(reference)
                    embedded = bool(len(extracted) > 3 and extracted[3])
                except Exception:
                    embedded = False
            embedded_flags.append(embedded)
        result.update(font_count=len(fonts), embedded=bool(fonts) and all(embedded_flags),
                      type3=any("Type3" in kind for kind in font_types))
        if fonts:
            result["fonts"] = ", ".join(sorted(font_types)) + (
                " (embedded)" if result["embedded"] else " (not fully embedded)")
        widths = [item["width"] for item in page.get_drawings()
                  if "s" in item.get("type", "") and item.get("width") is not None]
        if widths:
            result["min_line_width_pt"] = min(widths)
        dpis = []
        image_infos = page.get_image_info(xrefs=True)
        result["image_count"] = len(image_infos)
        for image in image_infos:
            transform = image.get("transform")
            if transform:
                first, second, third, fourth = transform[:4]
                lengths = math.hypot(first, second), math.hypot(third, fourth)
            else:
                bbox = image["bbox"]
                lengths = bbox[2] - bbox[0], bbox[3] - bbox[1]
            if min(lengths) > 0:
                dpis.append(min(image["width"] * 72 / lengths[0],
                                image["height"] * 72 / lengths[1]))
        if dpis:
            result["dpi"] = min(dpis)
        for reference in range(1, document.xref_length()):
            body = document.xref_object(reference, compressed=False).encode("utf-8")
            if (re.search(rb"/SMask\s+(?!/None\b)", body)
                    or any(float(value) < 1 - 1e-8 for value in re.findall(
                        rb"/(?:CA|ca)\s+(" + NUMBER + rb")", body))):
                result["transparency"] = "present"
        return result


def inspect_eps(path):
    data = Path(path).read_text(encoding="latin-1")
    numeric = NUMBER.decode("ascii")
    bbox = re.search(r"^%%HiResBoundingBox:\s*([^\r\n]+)", data, re.M)
    if bbox is None:
        bbox = re.search(r"^%%BoundingBox:\s*([^\r\n]+)", data, re.M)
    if bbox is None:
        raise ValueError("EPS 缺少 BoundingBox")
    box = [float(value) for value in re.findall(numeric, bbox.group(1))]
    fonts = set(re.findall(r"/FontName\s*/([^\s/]+)", data))
    fonts.update(re.findall(r"/([^\s/]+)\s+(?:findfont|selectfont)\b", data))
    for names in re.findall(r"^%%DocumentFonts:\s*([^\r\n]+)", data, re.M):
        fonts.update(name for name in names.split() if name not in ("(none)", "(atend)"))
    embedded = bool(fonts) and bool(re.search(r"/FontType\s+42\s+def", data)
                                           and "/sfnts" in data or "eexec" in data or "/CharStrings" in data)
    # ps backend 的 TrueType 兼容代码本身含有 FontType 3；只有不存在实际
    # FontType 42 程序时才把它视为所用字体类型 3。
    type3 = bool(re.search(r"/FontType\s+3\s+def", data)) and not bool(
        re.search(r"/FontType\s+42\s+def", data))
    widths = [float(value) for value in re.findall(r"(" + numeric + r")\s+setlinewidth\b", data)]
    dpis = []
    image_pattern = (r"\[([^]]+)\]\s+concat\s+(" + numeric + r")\s+(" + numeric
                     + r")\s+scale\s+/DataString\s+\d+\s+string\s+def\s+(\d+)\s+(\d+)\s+8\s+\[")
    for matrix, scale_x, scale_y, pixel_width, pixel_height in re.findall(image_pattern, data):
        values = [float(value) for value in re.findall(numeric, matrix)]
        length_x = math.hypot(values[0], values[1]) * float(scale_x)
        length_y = math.hypot(values[2], values[3]) * float(scale_y)
        if min(length_x, length_y) > 0:
            dpis.append(min(int(pixel_width) * 72 / length_x, int(pixel_height) * 72 / length_y))
    pages = re.search(r"^%%Pages:\s*(\d+)", data, re.M)
    image_count = len(re.findall(r"\b(?:colorimage|image)\b", data))
    return dict(format="EPS" if data.startswith("%!PS-Adobe") and "EPSF" in data[:80] else "unknown",
                pages=int(pages.group(1)) if pages else len(re.findall(r"^showpage\s*$", data, re.M)),
                width_mm=(box[2] - box[0]) / 72 * 25.4,
                height_mm=(box[3] - box[1]) / 72 * 25.4,
                fonts=(", ".join(sorted(fonts)) + (" (embedded)" if embedded else " (embedding unconfirmed)")) if fonts else "none",
                font_count=len(fonts), embedded=embedded, type3=type3,
                has_text=bool(re.search(r"\b(?:glyphshow|show)\b", data)),
                min_line_width_pt=min(widths) if widths else None,
                dpi=min(dpis) if dpis else None, image_count=image_count,
                transparency="none", parser="stdlib-eps")


def inspect_tiff(path):
    with Image.open(path) as image:
        xresolution = image.tag_v2.get(282)
        yresolution = image.tag_v2.get(283)
        unit = image.tag_v2.get(296, 2)
        conversion = 2.54 if unit == 3 else 1
        dpi_x = float(xresolution) * conversion if xresolution is not None and unit in (2, 3) else None
        dpi_y = float(yresolution) * conversion if yresolution is not None and unit in (2, 3) else None
        compression = image.tag_v2.get(259)
        alpha = "A" in image.getbands() or bool(image.tag_v2.get(338))
        return dict(format=image.format, pages=getattr(image, "n_frames", 1),
                    width_mm=image.width / dpi_x * 25.4 if dpi_x else None,
                    height_mm=image.height / dpi_y * 25.4 if dpi_y else None,
                    dpi=dpi_x, dpi_y=dpi_y, pixels=(image.width, image.height),
                    color_mode={"RGB": "RGB", "CMYK": "CMYK", "L": "Grayscale"}.get(image.mode, image.mode),
                    compression={5: "LZW", 1: "none"}.get(compression, str(compression)),
                    transparency="present" if alpha else "none", parser="Pillow-TIFF-tags")


def preflight(path, requirements, notes=None):
    data = Path(path).read_bytes()[:16]
    if data.startswith((b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")):
        actual = inspect_tiff(path)
    elif data.startswith(b"%PDF-"):
        actual = inspect_pdf(path)
    elif data.startswith(b"%!PS-Adobe"):
        actual = inspect_eps(path)
    else:
        actual = dict(format="unknown", pages=None, width_mm=None, height_mm=None, parser="magic-bytes")
    checks = {}

    def add(key, required, measured, passed, digits=None):
        if isinstance(measured, (float, np.floating)):
            measured = round(float(measured), digits if digits is not None else 4) if math.isfinite(measured) else None
        checks[key] = dict(required=required, measured=measured, **{"pass": bool(passed)})

    add("format", requirements["format"], actual["format"], actual["format"] == requirements["format"])
    add("pages", 1, actual["pages"], actual["pages"] == 1)
    width, height = actual.get("width_mm"), actual.get("height_mm")
    add("width_mm", requirements["width_mm"], width,
        width is not None and abs(width - requirements["width_mm"]) <= 0.5, 2)
    add("height_mm", f"<= {requirements['max_height_mm']:g}", height,
        height is not None and height <= requirements["max_height_mm"] + 0.5, 2)
    size = Path(path).stat().st_size / 1048576
    add("file_size_mb", f"<= {requirements['max_file_size_mb']:g}", size,
        size <= requirements["max_file_size_mb"], 4)
    if requirements["format"] == "TIFF":
        dpi, dpi_y = actual.get("dpi"), actual.get("dpi_y")
        pixels = actual.get("pixels", (0, 0))
        enough_pixels = pixels[0] >= round(requirements["width_mm"] / 25.4 * requirements["dpi"]) - 2
        add("dpi", requirements["dpi"], dpi, dpi is not None and dpi_y is not None
            and abs(dpi - requirements["dpi"]) <= 1 and abs(dpi_y - requirements["dpi"]) <= 1 and enough_pixels, 1)
        add("color_mode", requirements["color_mode"], actual.get("color_mode"),
            actual.get("color_mode") == requirements["color_mode"])
        add("compression", requirements["compression"], actual.get("compression"),
            requirements["compression"] is None or actual.get("compression") == "LZW")
    else:
        fonts = requirements["fonts"]
        font_pass = True
        if fonts == "embed":
            font_pass = actual.get("embedded", False) and not actual.get("type3", True) and actual.get("has_text", False)
        elif fonts == "outline":
            font_pass = actual.get("font_count") == 0 and not actual.get("has_text", True)
        add("fonts", fonts, actual.get("fonts"), font_pass)
        minimum, measured = requirements["min_line_width_pt"], actual.get("min_line_width_pt")
        add("min_line_width_pt", f">= {minimum:g}" if minimum is not None else None, measured,
            minimum is None or measured is not None and measured >= minimum - 0.01, 3)
        if actual.get("dpi") is not None or actual.get("image_count", 0):
            measured_dpi = actual.get("dpi")
            add("dpi", requirements["dpi"], measured_dpi,
                measured_dpi is not None and measured_dpi >= requirements["dpi"] * 0.98, 1)
    if not requirements["transparency_allowed"]:
        add("transparency", "none", actual.get("transparency"), actual.get("transparency") == "none")
    report = dict(file=Path(path).name, checks=checks,
                  all_pass=all(check["pass"] for check in checks.values()), measurement_backend=actual["parser"])
    if notes:
        report["notes"] = list(dict.fromkeys(notes))
    if actual.get("parser_note"):
        report.setdefault("notes", []).append(actual["parser_note"])
    return report


def write_report(output_dir, report):
    destination = Path(output_dir) / "preflight.json"
    temporary = destination.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(destination)


def export_artwork(requirement_path, script_path, output_dir):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    requirements, figure = {}, None
    try:
        requirements = json.loads(Path(requirement_path).read_text(encoding="utf-8-sig"))
        validate_requirements(requirements)
        output_path = output_dir / requirements["file_name"]
        if output_path.resolve() in (Path(requirement_path).resolve(), Path(script_path).resolve()):
            raise ValueError("输出路径不能覆盖输入文件")
        notes = []
        with matplotlib.rc_context():
            force_rcparams(requirements)
            figure = load_figure(script_path, requirements)
            lower = force_rcparams(requirements)
            arrange_figure(figure, requirements, notes)
            if not requirements["transparency_allowed"] or requirements["format"] in ("TIFF", "EPS"):
                flatten_transparency(figure)
                if requirements["format"] == "EPS" and requirements["transparency_allowed"]:
                    notes.append("EPS 不支持半透明，按白底等效拼合")
            normalize_linewidths(figure, lower)
            if requirements["format"] != "TIFF":
                prepare_images(figure, requirements["dpi"], notes)
                normalize_linewidths(figure, lower)
                if requirements["fonts"] == "outline":
                    outline_text(figure)
            save_artwork(figure, requirements, output_path, notes)
        report = preflight(output_path, requirements, notes)
        write_report(output_dir, report)
        return report
    except Exception as error:
        if not isinstance(requirements, dict):
            requirements = {}
        report = dict(file=requirements.get("file_name"), checks={
            "format": dict(required=requirements.get("format"), measured=f"error: {type(error).__name__}: {error}",
                           **{"pass": False})}, all_pass=False)
        write_report(output_dir, report)
        raise
    finally:
        if figure is not None:
            plt.close(figure)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("requirements", help="12 字段要求 JSON")
    parser.add_argument("figure_script", help="提供 make_figure() 的 Python 文件")
    parser.add_argument("output_dir", help="成图与 preflight.json 输出目录")
    arguments = parser.parse_args(argv)
    try:
        report = export_artwork(arguments.requirements, arguments.figure_script, arguments.output_dir)
    except Exception as error:
        print(f"导出失败: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"file": report["file"], "all_pass": report["all_pass"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="artwork-mpl-") as config:
        os.environ.setdefault("MPLCONFIGDIR", config)
        raise SystemExit(main())
