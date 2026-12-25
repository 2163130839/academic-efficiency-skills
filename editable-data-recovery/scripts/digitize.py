import argparse
import colorsys
import csv
import json
import math
import re
import shutil
import statistics
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass
from pathlib import Path


class DigitizeError(ValueError):
    pass


@dataclass
class Raster:
    width: int
    height: int
    rows: list

    def pixel(self, column, row):
        offset = column * 3
        return tuple(self.rows[row][offset:offset + 3])


def paeth(left, above, upper_left):
    prediction = left + above - upper_left
    distances = [abs(prediction - value) for value in (left, above, upper_left)]
    return (left, above, upper_left)[distances.index(min(distances))]


def read_png(path):
    content = Path(path).read_bytes()
    if content[:8] != b"\x89PNG\r\n\x1a\n":
        raise DigitizeError("不是有效的 PNG 文件。")
    header = None
    palette = None
    transparency = b""
    compressed = bytearray()
    cursor = 8
    ended = False
    while cursor + 12 <= len(content):
        length = struct.unpack_from(">I", content, cursor)[0]
        kind = content[cursor + 4:cursor + 8]
        payload = content[cursor + 8:cursor + 8 + length]
        if cursor + 12 + length > len(content):
            raise DigitizeError("PNG 数据块截断。")
        checksum = struct.unpack_from(">I", content, cursor + 8 + length)[0]
        if zlib.crc32(kind + payload) & 0xFFFFFFFF != checksum:
            raise DigitizeError("PNG 数据块 CRC 校验失败。")
        if kind == b"IHDR":
            if header is not None or len(payload) != 13:
                raise DigitizeError("PNG IHDR 无效。")
            header = struct.unpack(">IIBBBBB", payload)
        elif kind == b"PLTE":
            if not payload or len(payload) % 3 or len(payload) > 768:
                raise DigitizeError("PNG 调色板无效。")
            palette = [tuple(payload[offset:offset + 3])
                       for offset in range(0, len(payload), 3)]
        elif kind == b"tRNS":
            transparency = payload
        elif kind == b"IDAT":
            compressed.extend(payload)
        elif kind == b"IEND":
            ended = True
            break
        cursor += length + 12
    if header is None or not ended or not compressed:
        raise DigitizeError("PNG 缺少 IHDR、IDAT 或 IEND。")
    width, height, depth, color_type, compression, filtering, interlace = header
    if interlace:
        try:
            return read_pillow(path)
        except (OSError, ValueError, ImportError) as error:
            raise DigitizeError("Adam7 交织 PNG 需要可用的 Pillow (PIL)；请安装 Pillow，或关闭交织另存为非交织 PNG。" + str(error)) from error
    channels_by_type = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
    if color_type not in channels_by_type or depth not in (8, 16):
        raise DigitizeError("PNG 仅支持颜色类型 0/2/3/4/6、8/16 位；请转为非交织 RGB PNG。")
    if color_type == 3 and (depth != 8 or palette is None):
        raise DigitizeError("索引 PNG 须为 8 位且带 PLTE；16 位索引色不是合法 PNG。")
    if compression or filtering or not (1 <= width <= 12000 and 1 <= height <= 12000):
        raise DigitizeError("PNG 压缩方式、过滤方式或尺寸不受支持。")
    if width * height > 16000000:
        raise DigitizeError("图像超过 1600 万像素；请先裁剪或缩小后重新标定。")
    channels = channels_by_type[color_type]
    sample_bytes = depth // 8
    bytes_per_pixel = channels * sample_bytes
    stride = width * bytes_per_pixel
    expected_size = height * (stride + 1)
    decoder = zlib.decompressobj()
    decoded = decoder.decompress(bytes(compressed), expected_size + 1)
    if len(decoded) != expected_size or not decoder.eof:
        raise DigitizeError("PNG IDAT 解压长度与 IHDR 不符。")
    previous = bytearray(stride)
    rows = []
    maximum_sample = (1 << depth) - 1
    transparent_samples = None
    if color_type in (0, 2) and len(transparency) == channels * 2:
        transparent_samples = struct.unpack(">" + "H" * channels, transparency)
    for row_index in range(height):
        row_offset = row_index * (stride + 1)
        filter_type = decoded[row_offset]
        scanline = bytearray(decoded[row_offset + 1:row_offset + 1 + stride])
        if filter_type > 4:
            raise DigitizeError("PNG 包含未知的行过滤器。")
        for offset in range(stride):
            left = scanline[offset - bytes_per_pixel] if offset >= bytes_per_pixel else 0
            above = previous[offset]
            upper_left = previous[offset - bytes_per_pixel] if offset >= bytes_per_pixel else 0
            predictors = (0, left, above, (left + above) // 2, paeth(left, above, upper_left))
            scanline[offset] = (scanline[offset] + predictors[filter_type]) & 255
        rgb_row = bytearray()
        for column in range(width):
            offset = column * bytes_per_pixel
            samples = tuple(int.from_bytes(scanline[position:position + sample_bytes], "big")
                            for position in range(offset, offset + bytes_per_pixel, sample_bytes))
            if color_type == 3:
                palette_index = samples[0]
                if palette_index >= len(palette):
                    raise DigitizeError("PNG 像素引用了不存在的调色板项。")
                colors = palette[palette_index]
                alpha = transparency[palette_index] if palette_index < len(transparency) else 255
            else:
                colors = samples[:3] if color_type in (2, 6) else samples[:1] * 3
                colors = tuple(round(value * 255 / maximum_sample) for value in colors)
                alpha = round(samples[-1] * 255 / maximum_sample) if color_type in (4, 6) else 255
                if samples == transparent_samples:
                    alpha = 0
            rgb_row.extend(round((value * alpha + 255 * (255 - alpha)) / 255)
                           for value in colors)
        rows.append(bytes(rgb_row))
        previous = scanline
    return Raster(width, height, rows)


def read_pillow(path):
    try:
        from PIL import Image
    except ImportError as error:
        raise DigitizeError("可选依赖 Pillow (PIL) 不可用。") from error
    with Image.open(path) as source:
        if max(source.size) > 12000 or source.width * source.height > 16000000:
            raise DigitizeError("图像超过 1600 万像素；请先裁剪或缩小后重新标定。")
        converted = Image.alpha_composite(Image.new("RGBA", source.size, "white"), source.convert("RGBA")).convert("RGB")
        packed = converted.tobytes()
        stride = converted.width * 3
        return Raster(converted.width, converted.height,
                      [packed[offset:offset + stride] for offset in range(0, len(packed), stride)])


def convert_jpeg(path, output_directory, pillow_error):
    failures = ["Pillow (PIL): " + str(pillow_error)]
    if output_directory is not None:
        output_directory = Path(output_directory)
        output_directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="digitize-convert-", dir=output_directory) as temporary:
        converted = Path(temporary) / "converted.png"
        for command in ("magick", "convert", "ffmpeg"):
            executable = shutil.which(command)
            if not executable:
                failures.append(command + " 不可用")
                continue
            converted.unlink(missing_ok=True)
            if command == "ffmpeg":
                arguments = [executable, "-v", "error", "-nostdin", "-y", "-i", str(Path(path).resolve()),
                             "-frames:v", "1", "-pix_fmt", "rgb24", str(converted)]
            else:
                arguments = [executable, str(Path(path).resolve()), "-background", "white", "-alpha", "remove",
                             "-alpha", "off", "-depth", "8", "-interlace", "none", str(converted)]
            try:
                subprocess.run(arguments, check=True, capture_output=True, timeout=60)
                return read_png(converted)
            except (OSError, ValueError, subprocess.SubprocessError, zlib.error, struct.error) as error:
                failures.append(command + ": " + str(error))
    raise DigitizeError("JPG/JPEG 解码失败；已尝试 Pillow 与系统转换命令 magick/convert/ffmpeg。"
                        "请提供可用解码器或另存为非交织 RGB PNG。" + "; ".join(failures))


def read_image(path, output_directory=None):
    path = Path(path)
    with path.open("rb") as handle:
        magic = handle.read(8)
    if magic == b"\x89PNG\r\n\x1a\n":
        return read_png(path)
    if magic.startswith(b"\xff\xd8\xff"):
        try:
            return read_pillow(path)
        except (OSError, ValueError, ImportError) as error:
            return convert_jpeg(path, output_directory, error)
    raise DigitizeError("图片文件头不是 PNG/JPEG；不能仅凭扩展名解码，请提供真实 PNG/JPG 文件。")


def number(value, field):
    if isinstance(value, bool):
        raise DigitizeError(field + " 必须是有限数值。")
    try:
        numeric = float(value)
    except (TypeError, ValueError) as error:
        raise DigitizeError(field + " 必须是有限数值。") from error
    if not math.isfinite(numeric):
        raise DigitizeError(field + " 必须是有限数值。")
    return numeric


def unwrap_metadata(meta):
    if not isinstance(meta, dict):
        raise DigitizeError("meta.json 顶层必须是对象。")
    for key in ("chart", "figure", "meta"):
        if isinstance(meta.get(key), dict):
            return {**{field: value for field, value in meta.items() if field != key}, **meta[key]}, key + "."
    return meta, ""


def axis_metadata(meta, direction):
    axes = meta.get("axes", {})
    if not isinstance(axes, dict):
        raise DigitizeError("axes 必须是对象。")
    candidates = [(direction + "_axis", meta.get(direction + "_axis")),
                  ("axes." + direction, axes.get(direction)), (direction, meta.get(direction))]
    for field, raw_axis in candidates:
        if raw_axis is not None:
            if not isinstance(raw_axis, dict):
                raise DigitizeError(field + " 必须是对象。")
            return raw_axis, field
    return {}, direction + "_axis (missing)"


def fit_axis_calibration(points, scale, path):
    if scale == "log10" and any(point["value"] <= 0 for point in points):
        raise DigitizeError(path + " 对数标定点的 value 必须大于 0。")
    values = [math.log10(point["value"]) if scale == "log10" else point["value"] for point in points]
    mean_pixel = statistics.mean(point["pixel"] for point in points)
    mean_value = statistics.mean(values)
    denominator = sum((point["pixel"] - mean_pixel) ** 2 for point in points)
    if denominator == 0:
        raise DigitizeError(path + " 至少需要两个不同像素位置的标定点。")
    slope = sum((point["pixel"] - mean_pixel) * (value - mean_value)
                for point, value in zip(points, values)) / denominator
    intercept = mean_value - slope * mean_pixel
    if slope == 0 or not math.isfinite(slope) or not math.isfinite(intercept):
        raise DigitizeError(path + " 标定点无法确定有效的像素→数值映射。")
    residual = math.sqrt(statistics.mean((slope * point["pixel"] + intercept - value) ** 2
                                         for point, value in zip(points, values)))
    return {"method": "least_squares", "slope": slope, "intercept": intercept,
            "space": "log10" if scale == "log10" else "linear", "residual_rms": residual,
            "metadata_path": path, "points": points}


def calibrated_value(calibration, pixel):
    value = calibration["slope"] * pixel + calibration["intercept"]
    try:
        return number(10 ** value if calibration["space"] == "log10" else value, "pixel calibration")
    except OverflowError as error:
        raise DigitizeError("像素标定结果超出可表示的数值范围。") from error


def parse_axis(meta, direction, warnings, uncertainty, area=None, metadata_prefix=""):
    raw_axis, path = axis_metadata(meta, direction)
    path = metadata_prefix + path
    requested_scale = str(raw_axis.get("type") or raw_axis.get("scale") or "linear").lower()
    aliases = {"linear": "linear", "log": "log10", "log10": "log10",
               "ratio": "height_ratio", "height_ratio": "height_ratio", "fraction": "height_ratio"}
    if requested_scale not in aliases or (direction == "x" and requested_scale != "linear"):
        raise DigitizeError(path + " 的轴类型不支持；x 仅支持 linear，y 支持 linear/log/log10/ratio/height_ratio/fraction。")
    scale = aliases[requested_scale]
    ticks = []
    tick_points = []
    raw_ticks = raw_axis.get("ticks", [])
    if not isinstance(raw_ticks, list):
        raise DigitizeError(path + ".ticks 必须是列表。")
    for tick in raw_ticks:
        value = tick.get("value", tick.get("v")) if isinstance(tick, dict) else tick
        numeric = number(value, path + ".ticks")
        label = tick.get("label", tick.get("text")) if isinstance(tick, dict) else None
        ticks.append({"value": numeric, "label": str(label) if label is not None else format(numeric, ".6g")})
        if isinstance(tick, dict) and ("pixel" in tick or direction in tick):
            tick_points.append({"value": numeric, "pixel": number(tick.get("pixel", tick.get(direction)), path + ".ticks.pixel")})
    raw_points = raw_axis.get("calibration_points", [])
    if not isinstance(raw_points, list):
        raise DigitizeError(path + ".calibration_points 必须是列表。")
    explicit_points = []
    for point in raw_points:
        if not isinstance(point, dict):
            raise DigitizeError(path + ".calibration_points 须为 {value, pixel/x/y} 对象列表。")
        explicit_points.append({"value": number(point.get("value", point.get("v")), path + ".calibration_points.value"),
                                "pixel": number(point.get("pixel", point.get(direction)), path + ".calibration_points.pixel")})
    points = explicit_points if len(explicit_points) >= 2 else tick_points
    calibration = None
    fallback = False
    if len(points) >= 2:
        point_source = path + (".calibration_points" if len(explicit_points) >= 2 else ".ticks")
        if scale == "height_ratio":
            scale = "linear"
            warnings.append(path + "：显式像素标定优先，高度比例改用线性点标定。")
        calibration = fit_axis_calibration(points, scale, point_source)
        if area is None:
            lower, upper = min(point["value"] for point in points), max(point["value"] for point in points)
        else:
            start_pixel, end_pixel = (area["left"], area["right"]) if direction == "x" else (area["bottom"], area["top"])
            lower, upper = calibrated_value(calibration, start_pixel), calibrated_value(calibration, end_pixel)
        range_source = point_source + " (pixel least squares; overrides range)"
        uncertainty.append(point_source + "：采用像素→数值最小二乘标定；残差见 pixel_calibration.residual_rms，不等于测量置信区间。")
    else:
        if explicit_points or tick_points:
            message = path + "：标定点不足两点，改用范围或 0-1 比例。"
            warnings.append(message)
            uncertainty.append(message)
        lower, upper = raw_axis.get("min"), raw_axis.get("max")
        range_source = path + ".min/max"
        if "range" in raw_axis:
            axis_range = raw_axis["range"]
            if isinstance(axis_range, dict):
                range_lower, range_upper = axis_range.get("min"), axis_range.get("max")
            elif isinstance(axis_range, list) and len(axis_range) == 2:
                range_lower, range_upper = axis_range
            else:
                raise DigitizeError(path + ".range 必须是 [lo, hi] 或 {min, max}。")
            lower = lower if lower is not None else range_lower
            upper = upper if upper is not None else range_upper
            range_source = path + ".min/max or range"
        if len({tick["value"] for tick in ticks}) >= 2 and (lower is None or upper is None):
            lower = lower if lower is not None else min(tick["value"] for tick in ticks)
            upper = upper if upper is not None else max(tick["value"] for tick in ticks)
            range_source += " or ticks"
        if scale == "height_ratio":
            if lower is not None and number(lower, path + ".min") != 0:
                warnings.append(path + "：高度比例按框底为 0，忽略非零 min。")
            lower = 0.0
            if upper is None:
                upper = 1.0
                fallback = True
        elif lower is None or upper is None:
            lower, upper = 0.0, 1.0
            scale = "height_ratio" if direction == "y" else "linear"
            ticks = []
            fallback = True
    lower, upper = number(lower, path + ".min"), number(upper, path + ".max")
    if upper <= lower:
        raise DigitizeError(path + " 范围必须满足 max > min。")
    if scale == "log10" and lower <= 0:
        raise DigitizeError(path + " 对数轴范围必须均大于 0。")
    if fallback:
        range_source = "fallback: 0-1 image fraction"
        message = path + "：轴范围不足，使用 0-1 像素比例，不代表原始物理量。"
        warnings.append(message)
        uncertainty.append(message)
    return {"label": str(raw_axis.get("label") or raw_axis.get("name") or raw_axis.get("title") or direction),
            "requested_scale": requested_scale, "scale": scale, "min": lower, "max": upper,
            "ticks": ticks, "metadata_path": path, "range_source": range_source,
            "fallback_unit_interval": fallback, "pixel_calibration": calibration}


def groups(values):
    result = []
    for value in values:
        if not result or value != result[-1][-1] + 1:
            result.append([])
        result[-1].append(value)
    return result


def detect_plot_area(image):
    row_counts = [0] * image.height
    column_counts = [0] * image.width
    for row in range(image.height):
        for column in range(image.width):
            if max(image.pixel(column, row)) < 90:
                row_counts[row] += 1
                column_counts[column] += 1
    horizontal = groups([row for row, count in enumerate(row_counts) if count >= max(12, image.width * 0.3)])
    vertical = groups([column for column, count in enumerate(column_counts) if count >= max(12, image.height * 0.3)])
    if not horizontal or not vertical:
        return None
    left = round(statistics.median(vertical[0]))
    bottom = round(statistics.median(horizontal[-1]))
    row_dark = [column for column in range(image.width) if max(image.pixel(column, bottom)) < 90]
    column_dark = [row for row in range(image.height) if max(image.pixel(left, row)) < 90]
    if not row_dark or not column_dark:
        return None
    right, top = max(row_dark), min(column_dark)
    if right - left < max(10, image.width * 0.25) or bottom - top < max(10, image.height * 0.25):
        return None
    return {"left": left, "right": right, "top": top, "bottom": bottom}


def plot_area(meta, image, warnings, uncertainty):
    area = None
    fields = []
    for key in ("plot_area", "bbox", "axes_box"):
        if key in meta:
            area = meta[key]
            fields = [key]
            break
    if area is None and ("x_pixel_range" in meta or "y_pixel_range" in meta):
        horizontal, vertical = meta.get("x_pixel_range"), meta.get("y_pixel_range")
        if not all(isinstance(value, list) and len(value) == 2 for value in (horizontal, vertical)):
            raise DigitizeError("须同时提供 x_pixel_range 和 y_pixel_range，各为两个像素坐标。")
        horizontal = sorted(number(value, "x_pixel_range") for value in horizontal)
        vertical = sorted(number(value, "y_pixel_range") for value in vertical)
        area = dict(left=horizontal[0], right=horizontal[1], top=vertical[0], bottom=vertical[1])
        fields = ["x_pixel_range", "y_pixel_range"]
    if area is not None:
        if not isinstance(area, dict) or not all(key in area for key in ("left", "right", "top", "bottom")):
            raise DigitizeError("坐标框须含 left/right/top/bottom。")
        area = {key: round(number(area[key], "plot_area." + key)) for key in ("left", "right", "top", "bottom")}
        if not (0 <= area["left"] < area["right"] < image.width and 0 <= area["top"] < area["bottom"] < image.height):
            raise DigitizeError("坐标框顺序无效或超出图片边界；像素原点在左上角。")
        return dict(area, source="meta", metadata_fields=fields)
    detected = detect_plot_area(image)
    if detected:
        uncertainty.append("坐标框由长水平/垂直深色线密度自动检测；粗边框、网格与黑色数据可能造成偏移，需复核。")
        return dict(detected, source="detected", metadata_fields=[])
    message = "未能检测坐标框，回退全图；边距也参与标定，数值仅可作待复核估读。"
    warnings.append(message)
    uncertainty.append(message)
    return dict(left=0, right=image.width - 1, top=0, bottom=image.height - 1,
                source="full_image", metadata_fields=[])


COLORS = {"red": "ff0000", "blue": "0000ff", "green": "008000", "lime": "00ff00",
          "black": "000000", "white": "ffffff", "yellow": "ffff00", "orange": "ffa500",
          "purple": "800080", "cyan": "00ffff", "aqua": "00ffff", "magenta": "ff00ff",
          "fuchsia": "ff00ff", "gray": "808080", "grey": "808080", "pink": "ffc0cb",
          "brown": "a52a2a", "teal": "008080", "navy": "000080", "olive": "808000",
          "maroon": "800000", "silver": "c0c0c0", "红": "ff0000", "红色": "ff0000",
          "蓝": "0000ff", "蓝色": "0000ff", "绿": "008000", "绿色": "008000",
          "黑": "000000", "黑色": "000000", "橙": "ffa500", "橙色": "ffa500",
          "紫": "800080", "紫色": "800080", "灰": "808080", "灰色": "808080"}


def parse_color(value):
    if isinstance(value, list) and len(value) == 3:
        components = [number(component, "series.color") for component in value]
        if any(component != int(component) or not 0 <= component <= 255 for component in components):
            raise DigitizeError("RGB 颜色数组必须为 0-255 整数。")
        return tuple(int(component) for component in components)
    if isinstance(value, str):
        normalized = value.strip().lower()
        rgb_match = re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", normalized)
        if rgb_match:
            return parse_color([int(component) for component in rgb_match.groups()])
        hexadecimal = COLORS.get(normalized, normalized.removeprefix("#"))
        if len(hexadecimal) == 3:
            hexadecimal = "".join(character * 2 for character in hexadecimal)
        if len(hexadecimal) == 6:
            try:
                return tuple(int(hexadecimal[offset:offset + 2], 16) for offset in (0, 2, 4))
            except ValueError:
                pass
    raise DigitizeError("系列颜色无效；请提供 #rrggbb/#rgb/[r,g,b]/rgb(r,g,b) 或常见中英文色名。")


def normalize_chart_type(value):
    aliases = {"line": "line", "line_chart": "line", "bar": "bar", "vertical_bar": "bar",
               "column": "bar", "bar_chart": "bar"}
    chart_type = aliases.get(str(value).strip().lower())
    if chart_type is None:
        raise DigitizeError("chart_type/type 仅支持 line/line_chart 或 bar/vertical_bar/column/bar_chart。")
    return chart_type


def infer_series(image, area):
    histogram = {}
    for row in range(area["top"] + 1, area["bottom"]):
        for column in range(area["left"] + 1, area["right"]):
            pixel = image.pixel(column, row)
            if min(pixel) >= 245 or max(pixel) - min(pixel) < 40:
                continue
            bucket = tuple(component // 32 for component in pixel)
            summary = histogram.setdefault(bucket, [0, 0, 0, 0])
            summary[0] += 1
            for channel in range(3):
                summary[channel + 1] += pixel[channel]
    clusters = []
    for summary in sorted(histogram.values(), key=lambda item: (-item[0], item[1:])):
        color = tuple(summary[channel + 1] / summary[0] for channel in range(3))
        hue = colorsys.rgb_to_hsv(*(component / 255 for component in color))[0]
        candidates = [cluster for cluster in clusters if min(abs(hue - cluster["hue"]), 1 - abs(hue - cluster["hue"])) < 0.035]
        if candidates:
            cluster = min(candidates, key=lambda item: min(abs(hue - item["hue"]), 1 - abs(hue - item["hue"])))
            cluster["count"] += summary[0]
            if summary[0] > cluster["mode_count"]:
                cluster["mode_count"] = summary[0]
                cluster["color"] = [round(value / summary[0]) for value in summary[1:]]
        else:
            clusters.append({"hue": hue, "count": summary[0], "mode_count": summary[0],
                             "color": [round(value / summary[0]) for value in summary[1:]]})
    clusters.sort(key=lambda item: (-item["count"], item["hue"]))
    minimum_count = max(3, round(clusters[0]["count"] * 0.02)) if clusters else 3
    return [{"name": "series_" + str(index + 1), "color": cluster["color"],
             "inferred_pixel_count": cluster["count"]}
            for index, cluster in enumerate([item for item in clusters if item["count"] >= minimum_count][:4])]


def parse_series(meta, warnings, uncertainty, image=None, area=None, metadata_prefix=""):
    raw_series = meta.get("series")
    inferred = raw_series is None or raw_series == []
    if inferred:
        if image is None or area is None:
            raise DigitizeError("自动推断系列需要图片和坐标框。")
        raw_series = infer_series(image, area)
        message = metadata_prefix + "series 缺失或为空：从坐标框内主导非灰非白颜色自动推断 " + str(len(raw_series)) + " 个系列（最多 4 个）；名称、颜色和系列身份需复核。"
        if not raw_series:
            message += "未找到足够的彩色像素，保留空表和 SVG 坐标轴。"
        warnings.append(message)
        uncertainty.append(message)
    if not isinstance(raw_series, list):
        raise DigitizeError("meta.series 必须是列表。")
    result = []
    for index, entry in enumerate(raw_series):
        if not isinstance(entry, dict):
            raise DigitizeError("series 每项必须是对象。")
        name = str(entry.get("name") or entry.get("label") or "series-" + str(index + 1))
        if any(item["name"] == name for item in result):
            raise DigitizeError("系列名称必须唯一：" + name)
        chart_type = normalize_chart_type(entry.get("type") or entry.get("chart_type") or meta.get("chart_type") or meta.get("type") or "line")
        color = parse_color(entry.get("color"))
        if max(color) < 100:
            uncertainty.append(name + "：深色系列可能与黑色坐标轴或网格混淆。")
        if min(color) >= 245:
            warnings.append(name + "：近白色系列会被背景排除规则过滤。")
        result.append({"name": name, "rgb": color, "color": "#" + "".join(format(value, "02x") for value in color),
                       "chart_type": chart_type,
                       "metadata_path": "inferred: plot_area dominant colors" if inferred else metadata_prefix + "series[" + str(index) + "]",
                       "auto_inferred": inferred, "inferred_pixel_count": entry.get("inferred_pixel_count") if inferred else None})
    return result


def matching_columns(image, area, color, tolerance):
    columns = []
    for column in range(area["left"], area["right"] + 1):
        matches = []
        for row in range(area["top"], area["bottom"] + 1):
            pixel = image.pixel(column, row)
            if min(pixel) >= 245:
                continue
            if sum((pixel[channel] - color[channel]) ** 2 for channel in range(3)) <= tolerance ** 2:
                matches.append(row)
        columns.append((column, matches))
    return columns


def extract_line(columns):
    segments = []
    current = []
    previous_center = None
    for column, matches in columns:
        if not matches:
            if current:
                segments.append(current)
                current = []
            continue
        clusters = groups(matches)
        if previous_center is None:
            chosen = max(clusters, key=len)
        else:
            chosen = min(clusters, key=lambda cluster: abs(statistics.median(cluster) - previous_center))
        previous_center = statistics.median(chosen)
        current.append((column, previous_center))
    if current:
        segments.append(current)
    total = sum(len(segment) for segment in segments)
    sampled = []
    for segment_index, segment in enumerate(segments):
        smoothed = [point if index in (0, len(segment) - 1)
                    else (point[0], statistics.median([segment[index - 1][1], point[1], segment[index + 1][1]]))
                    for index, point in enumerate(segment)]
        count = min(len(smoothed), max(2, round(200 * len(smoothed) / total)))
        indices = [round(index * (len(smoothed) - 1) / (count - 1)) for index in range(count)] if count > 1 else [0]
        sampled.extend({"px": smoothed[index][0], "py": smoothed[index][1], "segment": segment_index} for index in indices)
    return sampled


def extract_bars(columns):
    populated = {column: matches for column, matches in columns if matches}
    bars = []
    for run in groups(list(populated)):
        tops = [min(populated[column]) for column in run]
        bars.append({"px": (run[0] + run[-1]) / 2, "py": statistics.median(tops),
                     "pixel_width": run[-1] - run[0] + 1, "segment": len(bars)})
    return bars


def axis_value(axis, fraction):
    if axis["scale"] == "log10":
        return 10 ** (math.log10(axis["min"]) + fraction * (math.log10(axis["max"]) - math.log10(axis["min"])))
    return axis["min"] + fraction * (axis["max"] - axis["min"])


def axis_fraction(axis, value):
    if axis["scale"] == "log10":
        return (math.log10(value) - math.log10(axis["min"])) / (math.log10(axis["max"]) - math.log10(axis["min"]))
    return (value - axis["min"]) / (axis["max"] - axis["min"])


def axis_ticks(axis):
    if axis["ticks"]:
        return [tick for tick in axis["ticks"] if axis["min"] <= tick["value"] <= axis["max"]]
    values = [axis_value(axis, index / 5) for index in range(6)]
    return [{"value": value, "label": format(value, ".6g")} for value in values]


def write_svg(path, meta, area, horizontal, vertical, series):
    root = ET.Element("svg", {"xmlns": "http://www.w3.org/2000/svg", "width": "800", "height": "600", "viewBox": "0 0 800 600"})
    ET.SubElement(root, "rect", {"width": "800", "height": "600", "fill": "white"})
    left, right, top, bottom = 90, 760, 70 + 20 * (max(0, len(series) - 1) // 4), 510

    def text(content, **attributes):
        element = ET.SubElement(root, "text", {"fill": "#222222", "font-family": "sans-serif", "font-size": "13", **attributes})
        element.text = str(content)

    def line(start_x, start_y, end_x, end_y):
        ET.SubElement(root, "line", {"x1": str(start_x), "y1": str(start_y), "x2": str(end_x), "y2": str(end_y), "stroke": "#222222"})

    def mapped(point):
        return (left + axis_fraction(horizontal, point["x"]) * (right - left),
                bottom - axis_fraction(vertical, point["y"]) * (bottom - top))

    if meta.get("title"):
        text(meta["title"], x="400", y="22", **{"text-anchor": "middle"})
    line(left, top, left, bottom)
    line(left, bottom, right, bottom)
    for axis, direction in ((horizontal, "x"), (vertical, "y")):
        for tick in axis_ticks(axis):
            fraction = axis_fraction(axis, tick["value"])
            if direction == "x":
                position = left + fraction * (right - left)
                line(position, bottom, position, bottom + 6)
                text(tick["label"], x=str(position), y=str(bottom + 25), **{"text-anchor": "middle"})
            else:
                position = bottom - fraction * (bottom - top)
                line(left - 6, position, left, position)
                text(tick["label"], x=str(left - 12), y=str(position + 4), **{"text-anchor": "end"})
    text(horizontal["label"], x=str((left + right) / 2), y="575", **{"text-anchor": "middle"})
    text(vertical["label"], x="22", y=str((top + bottom) / 2),
         transform="rotate(-90 22 " + str((top + bottom) / 2) + ")", **{"text-anchor": "middle"})
    for series_index, item in enumerate(series):
        legend_left = 95 + (series_index % 4) * 170
        legend_top = 38 + (series_index // 4) * 20
        ET.SubElement(root, "rect", {"class": "legend-swatch", "x": str(legend_left), "y": str(legend_top),
                                     "width": "14", "height": "10", "fill": item["color"]})
        text(item["name"], x=str(legend_left + 20), y=str(legend_top + 10))
        if item["chart_type"] == "bar":
            for point in item["points"]:
                position_x, position_y = mapped(point)
                width = point["pixel_width"] / (area["right"] - area["left"]) * (right - left)
                ET.SubElement(root, "rect", {"class": "data-bar", "data-series": item["name"],
                                             "x": format(position_x - width / 2, ".6g"), "y": format(position_y, ".6g"),
                                             "width": format(width, ".6g"), "height": format(bottom - position_y, ".6g"), "fill": item["color"]})
        else:
            segment_ids = sorted({point["segment"] for point in item["points"]})
            for segment_id in segment_ids:
                points = [mapped(point) for point in item["points"] if point["segment"] == segment_id]
                ET.SubElement(root, "polyline", {"class": "data-line", "data-series": item["name"], "fill": "none",
                                                "stroke": item["color"], "stroke-width": "2",
                                                "points": " ".join(format(position_x, ".6g") + "," + format(position_y, ".6g") for position_x, position_y in points)})
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def recover_chart(image_path, meta_path, output_directory):
    image = read_image(image_path, output_directory)
    if image.width < 2 or image.height < 2:
        raise DigitizeError("图像宽高至少为 2 像素。")
    meta, metadata_prefix = unwrap_metadata(json.loads(Path(meta_path).read_text(encoding="utf-8-sig")))
    warnings = []
    uncertainty = ["恢复值是图片估读，不是原始测量记录；线宽、抗锯齿、压缩与遮挡会引入像素中心误差。",
                   "三点中位数平滑和最多约 200 点抽样可能削弱窄峰；交叉、重叠或同色曲线可能串扰。"]
    area = plot_area(meta, image, warnings, uncertainty)
    area["metadata_fields"] = [metadata_prefix + field for field in area["metadata_fields"]]
    horizontal = parse_axis(meta, "x", warnings, uncertainty, area, metadata_prefix)
    vertical = parse_axis(meta, "y", warnings, uncertainty, area, metadata_prefix)
    series = parse_series(meta, warnings, uncertainty, image, area, metadata_prefix)
    tolerance = number(meta.get("color_tolerance", 90), "color_tolerance")
    if not 0 < tolerance <= math.sqrt(3 * 255 ** 2):
        raise DigitizeError("color_tolerance 必须在 (0, 441.673] 内。")
    processed = set()
    for item in series:
        if item["name"] in processed:
            continue
        columns = matching_columns(image, area, item["rgb"], tolerance)
        peers = [other for other in series if other["chart_type"] == item["chart_type"] and other["rgb"] == item["rgb"]]
        if item["chart_type"] == "bar":
            recovered = extract_bars(columns)
            if len(peers) > 1:
                message = "同色棒 " + ", ".join(peer["name"] for peer in peers) + "：按从左到右列段循环对应 series 顺序；系列身份仅为显式假设，必须人工复核。"
                warnings.append(message)
                uncertainty.append(message)
            for peer_index, peer in enumerate(peers):
                peer["points"] = recovered[peer_index::len(peers)]
                processed.add(peer["name"])
        else:
            item["points"] = extract_line(columns)
            processed.add(item["name"])
            if len(peers) > 1:
                warnings.append(item["name"] + "：存在相同颜色的折线，不能保证身份分离。")
    for item in series:
        if not item["points"]:
            message = item["name"] + "：坐标框内未找到匹配点；检查颜色、阈值、遮挡与框位置，未编造或补零。"
            warnings.append(message)
            uncertainty.append(message)
        for point in item["points"]:
            point["x"] = axis_value(horizontal, (point["px"] - area["left"]) / (area["right"] - area["left"]))
            point["y"] = axis_value(vertical, (area["bottom"] - point["py"]) / (area["bottom"] - area["top"]))
    calibration = {"image_size": {"width": image.width, "height": image.height}, "plot_area": area,
                   "metadata_root": metadata_prefix.rstrip(".") or "$",
                   "x": horizontal, "y": vertical, "color_tolerance": tolerance,
                   "x_units_per_pixel": (horizontal["max"] - horizontal["min"]) / (area["right"] - area["left"])}
    if vertical["scale"] == "log10":
        calibration["y_log10_units_per_pixel"] = (math.log10(vertical["max"]) - math.log10(vertical["min"])) / (area["bottom"] - area["top"])
    else:
        calibration["y_units_per_pixel"] = (vertical["max"] - vertical["min"]) / (area["bottom"] - area["top"])
    report = {"status": "partial" if warnings else "complete", "calibration": calibration, "plot_area": area,
              "series": [{"name": item["name"], "color": item["color"], "chart_type": item["chart_type"],
                          "metadata_path": item["metadata_path"], "point_count": len(item["points"]),
                          "auto_inferred": item["auto_inferred"], "inferred_pixel_count": item["inferred_pixel_count"],
                          "segment_count": len({point["segment"] for point in item["points"]})} for item in series],
              "warnings": warnings, "uncertainty": uncertainty}
    return write_outputs(output_directory, meta, area, horizontal, vertical, series, report)


def write_outputs(output_directory, meta, area, horizontal, vertical, series, report):
    output_directory = Path(output_directory)
    output_directory.mkdir(parents=True, exist_ok=True)
    with (output_directory / "data.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["series", "x", "y"])
        for item in series:
            for point in item["points"]:
                writer.writerow([item["name"], format(point["x"], ".6g"), format(point["y"], ".6g")])
    write_svg(output_directory / "figure.svg", meta, area, horizontal, vertical, series)
    (output_directory / "digitize-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return report


def digitize(image_path, meta_path, output_directory):
    for field, path in (("图片", image_path), ("meta.json", meta_path)):
        if not Path(path).is_file():
            raise FileNotFoundError(field + " 文件不存在：" + str(path))
    output_directory = Path(output_directory)
    output_directory.mkdir(parents=True, exist_ok=True)
    try:
        return recover_chart(image_path, meta_path, output_directory)
    except (OSError, ValueError, OverflowError, zlib.error, struct.error) as error:
        message = "处理失败，未生成估读点；仅保留空表和 SVG 比例坐标轴：" + str(error)
        warnings, uncertainty = [message], [message]
        horizontal = parse_axis({}, "x", warnings, uncertainty)
        vertical = parse_axis({}, "y", warnings, uncertainty)
        report = {"status": "partial", "error": str(error), "plot_area": None, "series": [],
                  "calibration": {"image_size": None, "plot_area": None, "metadata_root": None,
                                  "x": horizontal, "y": vertical, "color_tolerance": None},
                  "warnings": warnings, "uncertainty": uncertainty}
        return write_outputs(output_directory, {}, None, horizontal, vertical, [], report)


def main(argv=None):
    parser = argparse.ArgumentParser(description="从 PNG/JPG 曲线估读数据，并重绘可编辑 SVG。")
    parser.add_argument("image", help="曲线图片 PNG/JPG")
    parser.add_argument("meta", help="坐标与系列说明 meta.json")
    parser.add_argument("output", help="输出目录")
    arguments = parser.parse_args(argv)
    try:
        report = digitize(arguments.image, arguments.meta, arguments.output)
    except (OSError, ValueError, zlib.error, struct.error) as error:
        print("digitize: " + str(error), file=sys.stderr)
        return 1
    if report.get("error"):
        print("digitize: " + report["error"], file=sys.stderr)
    print(json.dumps({"output": str(arguments.output), "status": report["status"],
                      "point_counts": {item["name"]: item["point_count"] for item in report["series"]},
                      "warnings": report["warnings"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
