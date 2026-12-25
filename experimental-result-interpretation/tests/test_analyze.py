import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
import analyze  # noqa: E402


class AnalyzeTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)

    def tearDown(self):
        self.temporary_directory.cleanup()

    def write_csv(self, name, headers, rows):
        path = self.root / name
        with path.open("w", newline="", encoding="utf-8") as output_file:
            writer = csv.DictWriter(output_file, fieldnames=headers)
            writer.writeheader()
            writer.writerows(rows)
        return path

    def run_csv(self, name, headers, rows, config=None):
        path = self.write_csv(name, headers, rows)
        records, input_info = analyze.load_records(path)
        return analyze.analyze(records, input_info, config or {})

    def test_rising_series_detects_injected_outlier_with_row_id(self):
        rows = [
            {"Time": index, "Y": 35 if index == 10 else index, "Metric": "signal", "Unit": "a.u."}
            for index in range(1, 21)
        ]
        result = self.run_csv("rising.csv", ["Time", "Y", "Metric", "Unit"], rows)
        self.assertEqual(result["trend"][0]["trend"]["direction"], "上升")
        self.assertEqual([item["row_id"] for item in result["anomalies"]], [10])
        self.assertEqual(result["anomalies"][0]["value"], 35)

    def test_batch_enrichment_is_ranked_near_the_top(self):
        rows = []
        for index in range(1, 13):
            rows.append(
                {
                    "x": index,
                    "reading": 100 if index == 11 else index,
                    "batch": "B" if index >= 9 else "A",
                    "metric": "signal",
                }
            )
        result = self.run_csv("batch.csv", ["x", "reading", "batch", "metric"], rows)
        self.assertTrue(result["possible_causes"])
        self.assertIn("batch=B", result["possible_causes"][0]["candidate"])
        self.assertIn("supporting_evidence", result["possible_causes"][0])
        self.assertIn("excluding_evidence", result["possible_causes"][0])

    def test_stable_series_has_no_anomalies(self):
        rows = [{"value": 5, "x": index, "metric": "flat"} for index in range(1, 9)]
        result = self.run_csv("flat.csv", ["value", "x", "metric"], rows)
        self.assertEqual(result["anomalies"], [])
        self.assertEqual(result["trend"][0]["trend"]["direction"], "平稳")

    def test_repeated_observed_maximum_is_flagged_as_saturation_candidate(self):
        rows = [{"value": value, "metric": "bounded"} for value in [1, 2, 3, 4, 5, 10, 10]]
        result = self.run_csv(
            "maximum.csv",
            ["value", "metric"],
            rows,
            {"measurement_range": {"min": 0, "max": 10}},
        )
        saturation = [cause for cause in result["possible_causes"] if "饱和" in cause["candidate"]]
        self.assertEqual(len(saturation), 1)
        self.assertIn("row_id [6, 7]", saturation[0]["supporting_evidence"][0])

    def test_missing_values_and_missing_controls_are_in_uncertainty(self):
        rows = [
            {"value": "1", "metric": "signal"},
            {"value": "", "metric": "signal"},
            {"value": "3", "metric": "signal"},
        ]
        result = self.run_csv("missing.csv", ["value", "metric"], rows)
        uncertainty = " ".join(result["uncertainty"])
        self.assertIn("缺失", uncertainty)
        self.assertIn("对照", uncertainty)
        self.assertEqual(result["trend"][0]["missing_count"], 1)

    def test_json_array_input_preserves_data_row_ids(self):
        path = self.root / "array.json"
        path.write_text(json.dumps([{"reading": 2}, {"reading": 3}]), encoding="utf-8")
        records, input_info = analyze.load_records(path)
        result = analyze.analyze(records, input_info)
        self.assertEqual([source["row_id"] for source in result["sources"]["rows"]], [1, 2])
        self.assertEqual(result["sources"]["input"]["format"], "json")

    def test_json_records_object_and_config_fields_are_preserved(self):
        path = self.root / "records.json"
        path.write_text(
            json.dumps({"records": [{"y": 1, "metric": "m"}, {"y": 2, "metric": "m"}]}),
            encoding="utf-8",
        )
        records, input_info = analyze.load_records(path)
        config = {
            "case_id": "case-demo",
            "hypothesis": {"text": "原样配置"},
            "variables": ["x", "y"],
            "output_contract": {"required_field": "原样值"},
        }
        result = analyze.analyze(records, input_info, config)
        self.assertEqual(result["case_id"], "case-demo")
        self.assertEqual(result["scheme"]["hypothesis"], config["hypothesis"])
        self.assertEqual(result["scheme"]["controls"], "unknown")
        self.assertEqual(result["output_contract"], config["output_contract"])

    def test_inconsistent_units_are_not_pooled(self):
        rows = [
            {"value": 10, "metric": "mass", "unit": "mg"},
            {"value": 0.02, "metric": "mass", "unit": "g"},
        ]
        result = self.run_csv("units.csv", ["value", "metric", "unit"], rows)
        metric = result["trend"][0]
        self.assertFalse(metric["unit_consistent"])
        self.assertIsNone(metric["mean"])
        self.assertTrue(any("单位混杂" in item for item in result["uncertainty"]))

    def test_cli_writes_json_and_markdown(self):
        path = self.write_csv("cli.csv", ["value"], [{"value": 1}, {"value": 2}, {"value": 3}])
        output_prefix = self.root / "out" / "result"
        exit_code = analyze.main(
            ["--input", str(path), "--format", "both", "--output-prefix", str(output_prefix)]
        )
        self.assertEqual(exit_code, 0)
        self.assertTrue(output_prefix.with_suffix(".json").is_file())
        self.assertTrue(output_prefix.with_suffix(".md").is_file())
        written = json.loads(output_prefix.with_suffix(".json").read_text(encoding="utf-8"))
        self.assertIn("review_steps", written)
        self.assertIn("follow_up_experiments", written)


if __name__ == "__main__":
    unittest.main()
