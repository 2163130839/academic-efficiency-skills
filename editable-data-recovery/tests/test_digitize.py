import contextlib
import csv
import importlib.util
import io
import json
import math
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "digitize.py"
ROOT_SCRIPT = SCRIPT.parents[1] / "digitize.py"
SPEC = importlib.util.spec_from_file_location("editable_digitize", SCRIPT)
digitizer = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = digitizer
SPEC.loader.exec_module(digitizer)


def png_chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)


def predictor(left, above, upper_left):
    estimate = left + above - upper_left
    distances = [abs(estimate - item) for item in (left, above, upper_left)]
    return (left, above, upper_left)[distances.index(min(distances))]


def write_png(path, rows, color_type=2, depth=8, filter_type=0, palette=None, transparency=None, interlace=0):
    height, width = len(rows), len(rows[0])
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color_type]
    byte_width = channels * (depth // 8)
    previous = bytes(width * byte_width)
    encoded = bytearray()
    for row in rows:
        raw = b"".join(int(component).to_bytes(depth // 8, "big") for pixel in row for component in pixel)
        filtered = bytearray()
        for offset, component in enumerate(raw):
            left = raw[offset - byte_width] if offset >= byte_width else 0
            above = previous[offset]
            upper_left = previous[offset - byte_width] if offset >= byte_width else 0
            predicted = (0, left, above, (left + above) // 2, predictor(left, above, upper_left))[filter_type]
            filtered.append((component - predicted) & 255)
        encoded.append(filter_type)
        encoded.extend(filtered)
        previous = raw
    content = b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, depth, color_type, 0, 0, interlace))
    if palette is not None:
        content += png_chunk(b"PLTE", bytes(component for color in palette for component in color))
    if transparency is not None:
        content += png_chunk(b"tRNS", transparency)
    midpoint = len(encoded) // 2
    compressor = zlib.compressobj()
    compressed = compressor.compress(bytes(encoded[:midpoint])) + compressor.compress(bytes(encoded[midpoint:])) + compressor.flush()
    content += png_chunk(b"IDAT", compressed[:len(compressed) // 2])
    content += png_chunk(b"IDAT", compressed[len(compressed) // 2:])
    path.write_bytes(content + png_chunk(b"IEND", b""))


AREA = {"left": 40, "right": 340, "top": 20, "bottom": 260}


def fill_rectangle(canvas, left, top, right, bottom, color):
    for row in range(max(0, top), min(len(canvas), bottom + 1)):
        for column in range(max(0, left), min(len(canvas[0]), right + 1)):
            canvas[row][column] = color


def synthetic_canvas(frame=True, closed=True):
    canvas = [[(255, 255, 255) for column in range(360)] for row in range(280)]
    if frame:
        fill_rectangle(canvas, 40, 20, 40, 260, (0, 0, 0))
        fill_rectangle(canvas, 40, 260, 340, 260, (0, 0, 0))
        if closed:
            fill_rectangle(canvas, 40, 20, 340, 20, (0, 0, 0))
            fill_rectangle(canvas, 340, 20, 340, 260, (0, 0, 0))
    return canvas


def synthetic_line(frame=True, closed=True, color=(255, 0, 0)):
    canvas = synthetic_canvas(frame=frame, closed=closed)
    for column in range(40, 341):
        row = round(260 - (column - 40) * 240 / 300)
        fill_rectangle(canvas, column, max(20, row - 1), column, min(260, row + 1), color)
    fill_rectangle(canvas, 80, 5, 120, 10, color)
    return canvas


def synthetic_bars():
    canvas = synthetic_canvas()
    fill_rectangle(canvas, 90, 140, 110, 260, (0, 0, 255))
    fill_rectangle(canvas, 240, 68, 260, 260, (0, 0, 255))
    return canvas


def line_meta():
    return {"x_axis": {"range": [0, 10], "label": "time <s> & index"},
            "y_axis": {"min": 0, "max": 20, "label": "response"},
            "plot_area": dict(AREA), "series": [{"name": "red-line", "color": "red", "type": "line"}]}


class DigitizeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.image = self.directory / "synthetic.png"
        self.meta = self.directory / "meta.json"
        self.output = self.directory / "out"

    def recover(self, canvas, meta):
        write_png(self.image, canvas)
        self.meta.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        report = digitizer.digitize(self.image, self.meta, self.output)
        with (self.output / "data.csv").open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            self.assertEqual(reader.fieldnames, ["series", "x", "y"])
            records = [{"series": row["series"], "x": float(row["x"]), "y": float(row["y"])} for row in reader]
        svg = (self.output / "figure.svg").read_text(encoding="utf-8")
        self.assertIn("<text", svg)
        self.assertNotIn("<image", svg)
        self.assertNotIn("base64", svg)
        root = ET.fromstring(svg)
        self.assertEqual(root.attrib["viewBox"], "0 0 800 600")
        self.assertEqual(json.loads((self.output / "digitize-report.json").read_text(encoding="utf-8")), report)
        return records, svg, report

    def test_linear_accuracy_and_editable_svg(self):
        meta = line_meta()
        meta["series"][0]["name"] = 'response <A> & "trial"'
        records, svg, report = self.recover(synthetic_line(), meta)
        self.assertGreaterEqual(len(records), 150)
        self.assertLessEqual(len(records), 250)
        self.assertLess(max(abs(row["y"] - 2 * row["x"]) for row in records), 1.0)
        self.assertEqual(report["series"][0]["point_count"], len(records))
        self.assertEqual(report["plot_area"]["source"], "meta")
        self.assertIn("<polyline", svg)
        self.assertIn('stroke="#ff0000"', svg)
        self.assertIn("time &lt;s&gt; &amp; index", svg)
        texts = [element.text for element in ET.fromstring(svg).iter() if element.tag.endswith("}text")]
        self.assertIn(meta["series"][0]["name"], texts)

    def test_logarithmic_axis_from_ticks(self):
        meta = {"axes": {"x": {"min": 0, "max": 10, "title": "time"},
                         "y": {"scale": "log", "name": "log response", "ticks": [{"value": 1, "label": "one"}, 10, 100]}},
                "bbox": dict(AREA), "series": [{"label": "log-line", "color": "#f00", "chart_type": "line"}]}
        records, svg, report = self.recover(synthetic_line(), meta)
        self.assertLess(max(abs(math.log10(row["y"]) - row["x"] / 5) for row in records), 0.02)
        self.assertEqual(report["calibration"]["y"]["scale"], "log10")
        self.assertAlmostEqual(report["calibration"]["y_log10_units_per_pixel"], 2 / 240)
        self.assertIn(">one</text>", svg)

    def test_pixel_ticks_override_ranges(self):
        meta = line_meta()
        meta["x_axis"].update(range=[100, 900], ticks=[{"value": 2, "pixel": 100}, {"value": 8, "x": 280}])
        meta["y_axis"].update(min=-100, max=-20, ticks=[{"value": 5, "y": 200}, {"value": 15, "pixel": 80}])
        records, svg, report = self.recover(synthetic_line(), meta)
        self.assertLess(max(abs(row["y"] - 2 * row["x"]) for row in records), 1)
        for direction, expected_maximum in (("x", 10), ("y", 20)):
            axis = report["calibration"][direction]
            self.assertAlmostEqual(axis["min"], 0)
            self.assertAlmostEqual(axis["max"], expected_maximum)
            self.assertIn(".ticks (pixel least squares", axis["range_source"])
            self.assertIsNotNone(axis["pixel_calibration"])
            self.assertFalse(axis["fallback_unit_interval"])

    def test_calibration_points_use_least_squares_and_override_ticks(self):
        meta = line_meta()
        meta["x_axis"] = {"range": {"min": 500, "max": 900}, "ticks": [500, 900],
                          "calibration_points": [{"value": 0, "pixel": 40}, {"value": 5.2, "x": 190}, {"value": 10, "pixel": 340}]}
        records, svg, report = self.recover(synthetic_line(), meta)
        axis = report["calibration"]["x"]
        calibration = axis["pixel_calibration"]
        self.assertEqual(calibration["method"], "least_squares")
        self.assertEqual(len(calibration["points"]), 3)
        self.assertAlmostEqual(calibration["slope"], 1 / 30)
        self.assertAlmostEqual(calibration["intercept"], -19 / 15)
        self.assertAlmostEqual(calibration["residual_rms"], math.sqrt(2) / 15)
        self.assertAlmostEqual(axis["min"], 1 / 15)
        self.assertAlmostEqual(axis["max"], 10 + 1 / 15)
        self.assertLess(max(abs(row["y"] - 2 * (row["x"] - 1 / 15)) for row in records), 1)

    def test_logarithmic_pixel_calibration_fits_log10_values(self):
        meta = line_meta()
        meta["y_axis"] = {"scale": "log10", "range": {"min": -20, "max": 0},
                          "calibration_points": [{"value": 10, "pixel": 200}, {"value": 100, "y": 140}, {"value": 1000, "pixel": 80}]}
        records, svg, report = self.recover(synthetic_line(), meta)
        axis = report["calibration"]["y"]
        self.assertEqual(axis["pixel_calibration"]["space"], "log10")
        self.assertAlmostEqual(axis["pixel_calibration"]["slope"], -1 / 60)
        self.assertAlmostEqual(axis["min"], 1)
        self.assertAlmostEqual(axis["max"], 10000)
        self.assertAlmostEqual(report["calibration"]["y_log10_units_per_pixel"], 1 / 60)
        self.assertLess(max(abs(math.log10(row["y"]) - 0.4 * row["x"]) for row in records), 0.03)

    def test_calibration_points_need_no_axis_ranges(self):
        meta = {"x": {"calibration_points": [{"value": 0, "x": 40}, {"value": 10, "x": 340}]},
                "y": {"ticks": [{"value": 0, "y": 260}, {"value": 20, "y": 20}]}}
        for direction, expected_maximum in (("x", 10), ("y", 20)):
            axis = digitizer.parse_axis(meta, direction, [], [], AREA)
            self.assertFalse(axis["fallback_unit_interval"])
            self.assertAlmostEqual(axis["min"], 0)
            self.assertAlmostEqual(axis["max"], expected_maximum)

    def test_axis_range_objects_and_explicit_bound_priority(self):
        for direction in ("x", "y"):
            axis = digitizer.parse_axis({direction: {"range": {"min": 2, "max": 10}, "min": 3}}, direction, [], [])
            self.assertEqual((axis["min"], axis["max"]), (3, 10))
            self.assertFalse(axis["fallback_unit_interval"])

    def test_invalid_pixel_calibration_is_rejected(self):
        candidates = [{"calibration_points": [{"value": 0, "pixel": 20}, {"value": 10, "pixel": 20}]},
                      {"scale": "log10", "ticks": [{"value": 0, "pixel": 260}, {"value": 10, "pixel": 20}]}]
        for axis in candidates:
            with self.subTest(axis=axis), self.assertRaises(digitizer.DigitizeError):
                digitizer.parse_axis({"y": axis}, "y", [], [], AREA)

    def test_single_calibration_point_falls_back_to_fraction(self):
        warnings, uncertainty = [], []
        axis = digitizer.parse_axis({"x": {"ticks": [{"value": 7, "pixel": 80}]}}, "x", warnings, uncertainty, AREA)
        self.assertTrue(axis["fallback_unit_interval"])
        self.assertEqual((axis["min"], axis["max"]), (0, 1))
        self.assertTrue(any("不足两点" in message for message in warnings))

    def test_height_ratio_with_explicit_maximum(self):
        meta = line_meta()
        meta["y_axis"] = {"type": "height_ratio", "max": 4, "label": "height"}
        records, svg, report = self.recover(synthetic_line(), meta)
        self.assertLess(max(abs(row["y"] - 0.4 * row["x"]) for row in records), 0.2)
        self.assertFalse(report["calibration"]["y"]["fallback_unit_interval"])
        self.assertIn("<polyline", svg)

    def test_missing_ranges_are_reported_as_proportions(self):
        meta = {"plot_area": dict(AREA), "series": [{"name": "fraction", "color": "red"}]}
        records, svg, report = self.recover(synthetic_line(), meta)
        self.assertLess(max(abs(row["y"] - row["x"]) for row in records), 0.05)
        for direction in ("x", "y"):
            self.assertTrue(report["calibration"][direction]["fallback_unit_interval"])
        self.assertTrue(any("0-1" in warning for warning in report["uncertainty"]))

    def test_missing_log_range_uses_fraction_not_invented_log_bounds(self):
        meta = line_meta()
        meta["y_axis"] = {"scale": "log10"}
        records, svg, report = self.recover(synthetic_line(), meta)
        self.assertEqual(report["calibration"]["y"]["scale"], "height_ratio")
        self.assertTrue(report["calibration"]["y"]["fallback_unit_interval"])
        self.assertLess(max(abs(row["y"] - row["x"] / 10) for row in records), 0.05)
        self.assertEqual(report["status"], "partial")

    def test_rgb_string_color_is_extracted_and_normalized(self):
        meta = line_meta()
        meta["series"][0]["color"] = "RGB( 255, 0 , 0 )"
        records, svg, report = self.recover(synthetic_line(), meta)
        self.assertGreater(len(records), 150)
        self.assertEqual(report["series"][0]["color"], "#ff0000")
        self.assertIn('stroke="#ff0000"', svg)

    def test_chinese_color_names(self):
        expected_colors = {"红": (255, 0, 0), "蓝": (0, 0, 255), "绿": (0, 128, 0), "黑": (0, 0, 0),
                           "橙": (255, 165, 0), "紫": (128, 0, 128), "灰": (128, 128, 128)}
        for name, color in expected_colors.items():
            for suffix in ("", "色"):
                self.assertEqual(digitizer.parse_color(name + suffix), color)

    def test_invalid_rgb_strings_are_rejected(self):
        for color in ("rgb(256,0,0)", "rgb(-1,0,0)", "rgb(0.5,0,0)", "rgb(0,0)"):
            with self.subTest(color=color), self.assertRaises(digitizer.DigitizeError):
                digitizer.parse_color(color)

    def test_chart_type_aliases_at_top_level_and_series_level(self):
        aliases = {"vertical_bar": "bar", "column": "bar", "bar_chart": "bar", "line_chart": "line"}
        for alias, expected in aliases.items():
            for field in ("chart_type", "type"):
                for level in ("top", "series"):
                    with self.subTest(alias=alias, field=field, level=level):
                        meta = {"series": [{"color": "红"}]}
                        target = meta if level == "top" else meta["series"][0]
                        target[field] = alias
                        series = digitizer.parse_series(meta, [], [])
                        self.assertEqual(series[0]["chart_type"], expected)
        meta = line_meta()
        meta["type"] = "column"
        meta["series"] = [{"name": "columns", "color": "蓝"}]
        records, svg, report = self.recover(synthetic_bars(), meta)
        self.assertEqual(len(records), 2)
        self.assertEqual(svg.count('class="data-bar"'), 2)

    def test_nested_metadata_wrappers_preserve_source_paths(self):
        for key in ("chart", "figure", "meta"):
            with self.subTest(key=key):
                records, svg, report = self.recover(synthetic_line(), {"title": "outer title", key: line_meta()})
                self.assertGreater(len(records), 150)
                self.assertIn(">outer title</text>", svg)
                self.assertEqual(report["calibration"]["metadata_root"], key)
                self.assertEqual(report["calibration"]["x"]["metadata_path"], key + ".x_axis")
                self.assertEqual(report["series"][0]["metadata_path"], key + ".series[0]")
                self.assertEqual(report["plot_area"]["metadata_fields"], [key + ".plot_area"])

    def test_missing_series_auto_clusters_only_inside_plot_area(self):
        canvas = synthetic_line()
        fill_rectangle(canvas, 60, 139, 320, 141, (0, 0, 255))
        fill_rectangle(canvas, 41, 110, 339, 110, (170, 170, 170))
        fill_rectangle(canvas, 140, 5, 190, 10, (0, 255, 0))
        meta = line_meta()
        del meta["series"]
        records, svg, report = self.recover(canvas, meta)
        self.assertEqual({item["color"] for item in report["series"]}, {"#ff0000", "#0000ff"})
        self.assertEqual([item["name"] for item in report["series"]], ["series_1", "series_2"])
        for item in report["series"]:
            self.assertTrue(item["auto_inferred"])
            self.assertGreater(item["inferred_pixel_count"], 300)
            rows = [row for row in records if row["series"] == item["name"]]
            self.assertGreater(len(rows), 150)
            errors = [abs(row["y"] - (2 * row["x"] if item["color"] == "#ff0000" else 10)) for row in rows]
            self.assertLess(max(errors), 1)
        self.assertTrue(any("自动推断" in message for message in report["uncertainty"]))
        self.assertEqual(report["status"], "partial")

    def test_auto_clustering_caps_four_and_merges_antialias_colors(self):
        canvas = synthetic_canvas()
        colors = [(255, 0, 0), (0, 0, 255), (0, 128, 0), (255, 165, 0), (128, 0, 128)]
        for index, color in enumerate(colors):
            fill_rectangle(canvas, 45, 50 + 40 * index, 335 - index * 20, 50 + 40 * index, color)
        fill_rectangle(canvas, 45, 51, 335, 51, (255, 150, 150))
        fill_rectangle(canvas, 45, 60, 335, 60, (200, 200, 200))
        canvas[70][80] = (0, 255, 255)
        meta = line_meta()
        del meta["series"]
        records, svg, report = self.recover(canvas, meta)
        self.assertEqual(len(report["series"]), 4)
        self.assertNotIn("#800080", {item["color"] for item in report["series"]})
        self.assertTrue(all(item["point_count"] > 0 for item in report["series"]))

    def test_empty_series_list_also_uses_automatic_clustering(self):
        meta = line_meta()
        meta["series"] = []
        records, svg, report = self.recover(synthetic_line(), meta)
        self.assertEqual({row["series"] for row in records}, {"series_1"})
        self.assertTrue(report["series"][0]["auto_inferred"])

    def test_no_color_clusters_still_writes_empty_table_and_axes(self):
        meta = line_meta()
        del meta["series"]
        records, svg, report = self.recover(synthetic_canvas(), meta)
        self.assertEqual(records, [])
        self.assertEqual(report["series"], [])
        self.assertTrue(report["warnings"])
        self.assertIn("<line", svg)
        self.assertNotIn('class="data-line"', svg)
        self.assertEqual(report["status"], "partial")

    def test_two_bars_and_editable_rectangles(self):
        meta = line_meta()
        meta["chart_type"] = "bar"
        meta["y_axis"]["max"] = 10
        meta["series"] = [{"name": "bars", "color": [0, 0, 255]}]
        records, svg, report = self.recover(synthetic_bars(), meta)
        self.assertEqual(len(records), 2)
        for row, expected_x, expected_y in zip(records, (2, 7), (5, 8)):
            self.assertAlmostEqual(row["x"], expected_x, places=5)
            self.assertLess(abs(row["y"] - expected_y), 0.5)
        self.assertEqual(svg.count('class="data-bar"'), 2)
        self.assertIn('fill="#0000ff"', svg)
        self.assertNotIn("<polyline", svg)
        self.assertEqual(report["series"][0]["point_count"], 2)

    def test_plot_frame_is_automatically_detected(self):
        meta = line_meta()
        del meta["plot_area"]
        records, svg, report = self.recover(synthetic_line(), meta)
        self.assertEqual(report["plot_area"]["source"], "detected")
        for key, expected in AREA.items():
            self.assertLessEqual(abs(report["plot_area"][key] - expected), 2)
        self.assertLess(max(abs(row["y"] - 2 * row["x"]) for row in records), 1.0)

    def test_open_l_shaped_axes_are_detected(self):
        meta = line_meta()
        del meta["plot_area"]
        records, svg, report = self.recover(synthetic_line(closed=False), meta)
        self.assertEqual(report["plot_area"]["source"], "detected")
        self.assertEqual({key: report["plot_area"][key] for key in AREA}, AREA)
        self.assertGreater(len(records), 150)

    def test_failed_detection_uses_full_image_with_warning(self):
        meta = line_meta()
        del meta["plot_area"]
        records, svg, report = self.recover(synthetic_line(frame=False), meta)
        self.assertEqual(report["plot_area"]["source"], "full_image")
        self.assertTrue(any("回退全图" in item for item in report["uncertainty"]))
        self.assertTrue(report["warnings"])

    def test_same_color_bars_are_not_duplicated(self):
        meta = line_meta()
        meta["y_axis"]["max"] = 10
        meta["series"] = [{"name": name, "color": "blue", "type": "bar"} for name in ("first", "second")]
        records, svg, report = self.recover(synthetic_bars(), meta)
        self.assertEqual([row["series"] for row in records], ["first", "second"])
        self.assertEqual(len(records), 2)
        self.assertEqual([item["point_count"] for item in report["series"]], [1, 1])
        self.assertTrue(any("显式假设" in item for item in report["uncertainty"]))

    def test_continuity_tracking_ignores_distant_color_clusters(self):
        canvas = synthetic_line()
        fill_rectangle(canvas, 80, 40, 120, 50, (255, 0, 0))
        records, svg, report = self.recover(canvas, line_meta())
        self.assertLess(max(abs(row["y"] - 2 * row["x"]) for row in records), 1.0)

    def test_missing_columns_remain_separate_vector_segments(self):
        canvas = synthetic_line()
        fill_rectangle(canvas, 180, 21, 190, 259, (255, 255, 255))
        records, svg, report = self.recover(canvas, line_meta())
        self.assertEqual(report["series"][0]["segment_count"], 2)
        self.assertEqual(svg.count("<polyline"), 2)
        self.assertTrue(all(not 140 / 30 <= row["x"] <= 150 / 30 for row in records))

    def test_color_tolerance_override(self):
        meta = line_meta()
        meta["color_tolerance"] = 70
        records, svg, report = self.recover(synthetic_line(color=(220, 30, 30)), meta)
        self.assertGreater(len(records), 150)
        self.assertEqual(report["calibration"]["color_tolerance"], 70)

    def test_near_white_pixels_are_always_excluded(self):
        image = digitizer.Raster(3, 2, [bytes([250] * 9), bytes([255] * 9)])
        area = {"left": 0, "right": 2, "top": 0, "bottom": 1}
        columns = digitizer.matching_columns(image, area, (255, 255, 255), 400)
        self.assertTrue(all(not matches for column, matches in columns))

    def test_metadata_aliases_and_tick_ranges(self):
        for key in ("x_axis", "axes", "x"):
            with self.subTest(key=key):
                raw_axis = {"ticks": [{"v": 2}, 8], "title": "axis title"}
                meta = {key: {"x": raw_axis} if key == "axes" else raw_axis}
                axis = digitizer.parse_axis(meta, "x", [], [])
                self.assertEqual((axis["min"], axis["max"], axis["label"]), (2, 8, "axis title"))
        for alias in ("ratio", "height_ratio", "fraction"):
            with self.subTest(alias=alias):
                axis = digitizer.parse_axis({"y": {"scale": alias}}, "y", [], [])
                self.assertEqual(axis["scale"], "height_ratio")
                self.assertEqual((axis["min"], axis["max"]), (0, 1))

    def test_plot_box_aliases_and_reversed_pixel_ranges(self):
        image = digitizer.Raster(360, 280, [])
        candidates = [{key: dict(AREA)} for key in ("plot_area", "bbox", "axes_box")]
        candidates.append({"x_pixel_range": [340, 40], "y_pixel_range": [260, 20]})
        for meta in candidates:
            with self.subTest(meta=meta):
                area = digitizer.plot_area(meta, image, [], [])
                self.assertEqual({key: area[key] for key in AREA}, AREA)
                self.assertEqual(area["source"], "meta")

    def test_invalid_axis_and_outside_box_are_rejected(self):
        for raw_axis in ({"scale": "log10", "min": 0, "max": 100}, {"min": 4, "max": 2}, {"min": "NaN", "max": 8}):
            with self.subTest(raw_axis=raw_axis):
                with self.assertRaises(digitizer.DigitizeError):
                    digitizer.parse_axis({"y_axis": raw_axis}, "y", [], [])
        with self.assertRaisesRegex(digitizer.DigitizeError, "超出"):
            digitizer.plot_area({"bbox": dict(AREA, right=900)}, digitizer.Raster(360, 280, []), [], [])

    def test_no_matching_data_writes_honest_partial_outputs_and_exits_zero(self):
        meta = line_meta()
        meta["color_tolerance"] = 5
        write_png(self.image, synthetic_line(color=(220, 30, 30)))
        self.meta.write_text(json.dumps(meta), encoding="utf-8")
        stderr, stdout = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(stdout):
            status = digitizer.main([str(self.image), str(self.meta), str(self.output)])
        self.assertEqual(status, 0)
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual(json.loads(stdout.getvalue())["point_counts"], {"red-line": 0})
        with (self.output / "data.csv").open(encoding="utf-8", newline="") as handle:
            self.assertEqual(list(csv.reader(handle)), [["series", "x", "y"]])
        report = json.loads((self.output / "digitize-report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["series"][0]["point_count"], 0)
        self.assertTrue(report["warnings"])
        self.assertTrue(report["uncertainty"])
        self.assertEqual(report["status"], "partial")
        svg = (self.output / "figure.svg").read_text(encoding="utf-8")
        self.assertIn("<line", svg)
        self.assertNotIn("<polyline", svg)

    def test_cli_success(self):
        write_png(self.image, synthetic_line())
        self.meta.write_text(json.dumps(line_meta()), encoding="utf-8")
        completed = subprocess.run([sys.executable, str(SCRIPT), str(self.image), str(self.meta), str(self.output)],
                                   capture_output=True, text=True, timeout=30)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout)["point_counts"]["red-line"], 200)
        self.assertEqual({path.name for path in self.output.iterdir()}, {"data.csv", "figure.svg", "digitize-report.json"})

    def test_root_entry_runs_from_package_directory(self):
        write_png(self.image, synthetic_line())
        self.meta.write_text(json.dumps(line_meta()), encoding="utf-8")
        completed = subprocess.run([sys.executable, "-B", "digitize.py", str(self.image), str(self.meta), str(self.output)],
                                   cwd=ROOT_SCRIPT.parent, capture_output=True, text=True, timeout=30)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout)["point_counts"], {"red-line": 200})
        self.assertTrue((self.output / "figure.svg").is_file())

    def test_root_cli_with_empty_metadata_writes_fraction_data(self):
        write_png(self.image, synthetic_line())
        self.meta.write_text("{}", encoding="utf-8")
        completed = subprocess.run([sys.executable, "-B", str(ROOT_SCRIPT), str(self.image), str(self.meta), str(self.output)],
                                   cwd=self.directory, capture_output=True, text=True, timeout=30)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertGreater(json.loads(completed.stdout)["point_counts"]["series_1"], 150)
        with (self.output / "data.csv").open(encoding="utf-8", newline="") as handle:
            records = list(csv.DictReader(handle))
        self.assertTrue(all(0 <= float(row[direction]) <= 1 for row in records for direction in ("x", "y")))
        self.assertLess(max(abs(float(row["y"]) - float(row["x"])) for row in records), 0.05)
        report = json.loads((self.output / "digitize-report.json").read_text(encoding="utf-8"))
        self.assertTrue(all(report["calibration"][direction]["fallback_unit_interval"] for direction in ("x", "y")))
        self.assertTrue(report["warnings"])
        self.assertTrue((self.output / "figure.svg").is_file())

    def test_content_errors_preserve_partial_artifacts_and_zero_exit(self):
        candidates = [("invalid JSON", "{", True), ("invalid meta root", "[]", True),
                      ("invalid color", json.dumps({"series": [{"color": "unknown-color"}]}), True),
                      ("invalid image", "{}", False)]
        for name, metadata, valid_image in candidates:
            with self.subTest(name=name):
                if valid_image:
                    write_png(self.image, synthetic_line())
                else:
                    self.image.write_bytes(b"not an image")
                self.meta.write_text(metadata, encoding="utf-8")
                stderr, stdout = io.StringIO(), io.StringIO()
                with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(stdout):
                    status = digitizer.main([str(self.image), str(self.meta), str(self.output)])
                self.assertEqual(status, 0)
                self.assertTrue(stderr.getvalue().strip())
                self.assertEqual(json.loads(stdout.getvalue())["status"], "partial")
                with (self.output / "data.csv").open(encoding="utf-8", newline="") as handle:
                    self.assertEqual(list(csv.reader(handle)), [["series", "x", "y"]])
                self.assertIsNotNone(ET.parse(self.output / "figure.svg").getroot())
                report = json.loads((self.output / "digitize-report.json").read_text(encoding="utf-8"))
                self.assertTrue(report["warnings"])
                self.assertTrue(report["error"])
                self.assertIsNone(report["calibration"]["image_size"])

    def test_failed_run_replaces_stale_points_with_empty_artifacts(self):
        self.recover(synthetic_line(), line_meta())
        self.meta.write_text("{", encoding="utf-8")
        report = digitizer.digitize(self.image, self.meta, self.output)
        self.assertTrue(report["error"])
        self.assertEqual((self.output / "data.csv").read_text(encoding="utf-8").splitlines(), ["series,x,y"])
        self.assertNotIn("<polyline", (self.output / "figure.svg").read_text(encoding="utf-8"))

    def test_cli_missing_arguments_and_files(self):
        for script in (SCRIPT, ROOT_SCRIPT):
            for arguments in ([], [str(self.image), str(self.meta), str(self.output)]):
                with self.subTest(script=script, arguments=arguments):
                    completed = subprocess.run([sys.executable, "-B", str(script), *arguments], capture_output=True, text=True, timeout=30)
                    self.assertNotEqual(completed.returncode, 0)
                    self.assertTrue(completed.stderr.strip())
        write_png(self.image, synthetic_line())
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            status = digitizer.main([str(self.image), str(self.meta), str(self.output)])
        self.assertEqual(status, 1)
        self.assertIn("meta.json", stderr.getvalue())

    def test_png_all_color_types_and_legal_depths(self):
        for color_type in (0, 2, 3, 4, 6):
            for depth in ((8,) if color_type == 3 else (8, 16)):
                with self.subTest(color_type=color_type, depth=depth):
                    multiplier = 257 if depth == 16 else 1
                    base = {0: [(20,), (230,)], 2: [(255, 0, 0), (0, 0, 255)],
                            3: [(0,), (1,)], 4: [(20, 255), (230, 255)],
                            6: [(255, 0, 0, 255), (0, 0, 255, 255)]}[color_type]
                    row = [tuple(component * multiplier for component in pixel) for pixel in base]
                    write_png(self.image, [row, list(reversed(row))], color_type=color_type, depth=depth,
                              palette=[(255, 0, 0), (0, 0, 255)] if color_type == 3 else None)
                    decoded = digitizer.read_png(self.image)
                    expected = ((20, 20, 20), (230, 230, 230)) if color_type in (0, 4) else ((255, 0, 0), (0, 0, 255))
                    self.assertEqual((decoded.width, decoded.height), (2, 2))
                    self.assertEqual(decoded.pixel(0, 0), expected[0])
                    self.assertEqual(decoded.pixel(0, 1), expected[1])

    def test_png_five_filters_including_16_bit_samples(self):
        for filter_type in range(5):
            for depth in (8, 16):
                with self.subTest(filter_type=filter_type, depth=depth):
                    multiplier = 257 if depth == 16 else 1
                    rows = [[tuple(value * multiplier for value in (column * 70, row * 60, (column + row) * 30))
                             for column in range(4)] for row in range(4)]
                    write_png(self.image, rows, depth=depth, filter_type=filter_type)
                    decoded = digitizer.read_png(self.image)
                    for row in range(4):
                        for column in range(4):
                            self.assertEqual(decoded.pixel(column, row), tuple(component // multiplier for component in rows[row][column]))

    def test_png_transparency_is_composited_on_white(self):
        cases = [(6, 8, [(255, 0, 0, 0), (255, 0, 0, 128)], None, None),
                 (4, 16, [(0, 0), (0, 65535)], None, None),
                 (3, 8, [(0,), (1,)], [(255, 0, 0), (0, 0, 255)], bytes([0, 255])),
                 (0, 8, [(20,), (30,)], None, struct.pack(">H", 20)),
                 (2, 16, [(65535, 0, 0), (0, 0, 65535)], None, struct.pack(">HHH", 65535, 0, 0))]
        for color_type, depth, row, palette, transparency in cases:
            with self.subTest(color_type=color_type, depth=depth):
                write_png(self.image, [row], color_type=color_type, depth=depth, palette=palette, transparency=transparency)
                decoded = digitizer.read_png(self.image)
                self.assertEqual(decoded.pixel(0, 0), (255, 255, 255))
                if color_type == 6:
                    self.assertEqual(decoded.pixel(1, 0), (255, 127, 127))

    def test_interlaced_png_has_conversion_guidance(self):
        write_png(self.image, [[(255, 0, 0)]], interlace=1)
        with mock.patch.object(digitizer, "read_pillow", side_effect=digitizer.DigitizeError("PIL unavailable")), self.assertRaisesRegex(digitizer.DigitizeError, "交织.*另存"):
            digitizer.read_png(self.image)

    def test_interlaced_png_uses_optional_pillow(self):
        write_png(self.image, [[(255, 0, 0)]], interlace=1)
        expected = digitizer.Raster(1, 1, [bytes([255, 0, 0])])
        with mock.patch.object(digitizer, "read_pillow", return_value=expected) as decoder:
            self.assertIs(digitizer.read_image(self.image), expected)
        decoder.assert_called_once_with(self.image)

    def test_corrupt_png_is_rejected(self):
        write_png(self.image, [[(255, 0, 0)]])
        content = bytearray(self.image.read_bytes())
        content[29] ^= 1
        self.image.write_bytes(content)
        with self.assertRaisesRegex(digitizer.DigitizeError, "CRC"):
            digitizer.read_png(self.image)
        self.image.write_bytes(b"not a PNG")
        with self.assertRaises(digitizer.DigitizeError):
            digitizer.read_png(self.image)

    def test_jpg_without_pillow_explains_how_to_convert(self):
        image = self.directory / "synthetic.jpg"
        image.write_bytes(b"\xff\xd8\xff\xd9")
        original_import = __import__

        def without_pillow(name, *arguments, **keywords):
            if name == "PIL":
                raise ImportError("Pillow deliberately unavailable in this test")
            return original_import(name, *arguments, **keywords)

        with mock.patch("builtins.__import__", side_effect=without_pillow), mock.patch.object(digitizer.shutil, "which", return_value=None):
            with self.assertRaisesRegex(digitizer.DigitizeError, "JPG.*Pillow.*magick/convert/ffmpeg.*非交织.*PNG"):
                digitizer.read_image(image, self.output)

    def test_png_magic_overrides_jpeg_extension(self):
        image = self.directory / "actually-png.JPEG"
        write_png(image, [[(255, 0, 0), (0, 0, 255)]])
        with mock.patch.object(digitizer, "read_pillow") as decoder:
            decoded = digitizer.read_image(image)
        decoder.assert_not_called()
        self.assertEqual(decoded.pixel(0, 0), (255, 0, 0))

    def test_jpeg_magic_overrides_png_extension_and_prefers_pillow(self):
        self.image.write_bytes(b"\xff\xd8\xff\xd9")
        expected = digitizer.Raster(1, 1, [bytes([255, 0, 0])])
        with mock.patch.object(digitizer, "read_pillow", return_value=expected) as decoder, mock.patch.object(digitizer.subprocess, "run") as converter:
            self.assertIs(digitizer.read_image(self.image, self.output), expected)
        decoder.assert_called_once_with(self.image)
        converter.assert_not_called()

    def test_jpeg_conversion_tries_all_commands_inside_output_directory(self):
        self.image.write_bytes(b"\xff\xd8\xff\xd9")

        def convert(arguments, **keywords):
            converted = Path(arguments[-1])
            self.assertTrue(converted.is_relative_to(self.output))
            self.assertTrue(keywords["check"])
            self.assertEqual(keywords["timeout"], 60)
            self.assertNotIn("shell", keywords)
            if Path(arguments[0]).name != "ffmpeg":
                raise subprocess.CalledProcessError(1, arguments)
            write_png(converted, [[(255, 0, 0), (0, 0, 255)]])
            return subprocess.CompletedProcess(arguments, 0)

        with mock.patch.object(digitizer, "read_pillow", side_effect=digitizer.DigitizeError("PIL decode failed")), \
                mock.patch.object(digitizer.shutil, "which", side_effect=lambda name: "/tools/" + name), \
                mock.patch.object(digitizer.subprocess, "run", side_effect=convert) as converter:
            decoded = digitizer.read_image(self.image, self.output)
        self.assertEqual(decoded.pixel(1, 0), (0, 0, 255))
        self.assertEqual([Path(call.args[0][0]).name for call in converter.call_args_list], ["magick", "convert", "ffmpeg"])
        self.assertEqual(list(self.output.iterdir()), [])

    def test_failed_jpeg_converters_report_diagnostics_and_clean_temporary_files(self):
        self.image.write_bytes(b"\xff\xd8\xff\xd9")
        with mock.patch.object(digitizer, "read_pillow", side_effect=ImportError("no PIL")), \
                mock.patch.object(digitizer.shutil, "which", side_effect=lambda name: "/tools/" + name), \
                mock.patch.object(digitizer.subprocess, "run", side_effect=subprocess.TimeoutExpired("converter", 60)) as converter:
            with self.assertRaisesRegex(digitizer.DigitizeError, "JPG/JPEG.*magick/convert/ffmpeg"):
                digitizer.read_image(self.image, self.output)
        self.assertEqual(converter.call_count, 3)
        self.assertEqual(list(self.output.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
