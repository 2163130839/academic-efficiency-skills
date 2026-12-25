"""Offline regression tests; temporary files stay inside the skill directory."""

import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "plan_check.py"
SPEC = importlib.util.spec_from_file_location("plan_check", SCRIPT)
PLAN_CHECK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PLAN_CHECK)
EXAMPLE = json.loads((ROOT / "examples" / "example-plan.json").read_text(encoding="utf-8"))


class PlanCheckTests(unittest.TestCase):
    def setUp(self):
        self.plan = copy.deepcopy(EXAMPLE)

    def report(self):
        return PLAN_CHECK.check_plan(self.plan)

    def codes(self, report, field="violations"):
        return {item["code"] for item in report[field]}

    def cli(self, raw, output=False):
        with tempfile.TemporaryDirectory(prefix=".plan-check-tests-", dir=ROOT) as directory:
            input_path = Path(directory) / "input.json"
            input_path.write_text(raw, encoding="utf-8")
            command = [sys.executable, str(SCRIPT), "--input", str(input_path)]
            output_path = Path(directory) / "output.json"
            if output:
                command.extend(["--output", str(output_path)])
            environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            result = subprocess.run(command, cwd=ROOT, env=environment, capture_output=True, text=True, encoding="utf-8", check=False)
            content = output_path.read_text(encoding="utf-8") if output_path.exists() else None
            return result, content

    def test_complete_plan_scores_one_and_echoes_text(self):
        report = self.report()
        self.assertEqual(report["completeness"]["score"], 1)
        self.assertEqual(len(report["completeness"]["elements"]), 6)
        self.assertTrue(all(element["status"] == "present" for element in report["completeness"]["elements"].values()))
        self.assertEqual(report["objective"], self.plan["objective"])
        self.assertEqual(report["hypothesis"], self.plan["hypothesis"])
        self.assertEqual(report["violations"], [])
        self.assertEqual(report["warnings"], [])
        self.assertEqual({item["category"] for item in report["confirmation_items"]}, {"expert", "safety", "ethics", "equipment_availability"})

    def test_missing_fields_lower_score_and_become_confirmations(self):
        del self.plan["variables"][0]["operational_definition"]
        del self.plan["variables"][0]["unit"]
        del self.plan["steps"][0]["duration_min"]
        del self.plan["steps"][0]["parameters"][0]["allowed"]
        self.plan["steps"][0]["parameters"][0]["source"] = "unknown"
        del self.plan["risks"][0]["fallback"]
        report = self.report()
        elements = report["completeness"]["elements"]
        self.assertLess(report["completeness"]["score"], 1)
        self.assertAlmostEqual(elements["hypothesis_and_variables"]["score"], 33 / 35, places=6)
        expected = round(((33 / 35) + 1 + 1 + (24 / 25) + (23 / 25) + (12 / 13)) / 6, 6)
        self.assertEqual(report["completeness"]["score"], expected)
        paths = {item["path"] for item in report["confirmation_items"]}
        for element in elements.values():
            self.assertTrue(set(element["missing"]).issubset(paths))
        self.assertIn("variables[0].unit", paths)
        self.assertIn("risks[0].fallback", paths)

    def test_no_evidence_scores_zero_not_fabricated_zero_cost_or_time(self):
        report = PLAN_CHECK.check_plan({})
        self.assertEqual(report["completeness"]["score"], 0)
        self.assertEqual(report["objective"], "unknown")
        self.assertEqual(report["schedule"]["critical_path_min"], "unknown")
        self.assertEqual(report["budget_check"]["total_known_cost"], "unknown")
        self.assertEqual(report["budget_check"]["within_budget"], "unknown")

    def test_parameter_out_of_allowed_range_reports_context(self):
        self.plan["steps"][0]["parameters"][0]["value"] = 31
        report = self.report()
        violation = next(item for item in report["violations"] if item["code"] == "parameter_out_of_allowed_range")
        self.assertEqual({key: violation[key] for key in ("step_id", "parameter", "value", "allowed", "unit")}, {"step_id": "s1", "parameter": "环境温度", "value": 31, "allowed": [20, 30], "unit": "degC"})

    def test_equipment_range_is_cross_checked(self):
        self.plan["steps"][0]["equipment"][0]["range"] = [18, 24]
        report = self.report()
        self.assertIn("parameter_out_of_equipment_range", self.codes(report))
        self.assertNotIn("parameter_out_of_allowed_range", self.codes(report))

    def test_unit_mismatch_is_not_silently_converted(self):
        self.plan["steps"][0]["equipment"][0]["unit"] = "K"
        self.plan["steps"][0]["equipment"][0]["range"] = [280, 300]
        report = self.report()
        self.assertNotIn("parameter_out_of_equipment_range", self.codes(report))
        self.assertTrue(any("没有可核对的同单位设备量程" in item for item in report["uncertainty"]))

    def test_missing_allowed_is_unverified(self):
        del self.plan["steps"][0]["parameters"][0]["allowed"]
        report = self.report()
        warning = next(item for item in report["warnings"] if item["code"] == "unverified_parameter")
        self.assertEqual(warning["status"], "unverified")
        self.assertEqual(warning["allowed"], "unknown")
        self.assertNotIn("parameter_out_of_allowed_range", self.codes(report))

    def test_unknown_parameter_source_is_unverified(self):
        self.plan["steps"][0]["parameters"][0]["source"] = "unknown"
        report = self.report()
        warning = next(item for item in report["warnings"] if item["code"] == "unverified_parameter")
        self.assertEqual(warning["status"], "unverified")
        self.assertIn("source_unknown", warning["reasons"])
        self.assertNotIn("parameter_out_of_allowed_range", self.codes(report))

    def test_null_numeric_evidence_is_reported_as_unknown(self):
        self.plan["steps"][0]["parameters"][0]["value"] = None
        self.plan["steps"][0]["parameters"][0]["allowed"] = None
        self.plan["steps"][0]["materials"][0]["unit_price"] = None
        report = self.report()
        warning = next(item for item in report["warnings"] if item["code"] == "unverified_parameter")
        self.assertEqual(warning["value"], "unknown")
        self.assertEqual(warning["allowed"], "unknown")
        self.assertEqual(report["budget_check"]["unknown_cost_items"][0]["unit_price"], "unknown")

    def test_parameter_interval_boundaries_are_inclusive(self):
        for value in (20, 30):
            with self.subTest(value=value):
                self.plan["steps"][0]["parameters"][0]["value"] = value
                self.assertEqual(self.report()["violations"], [])

    def test_topological_order_and_parallel_critical_path(self):
        self.plan["steps"] = list(reversed(self.plan["steps"]))
        schedule = self.report()["schedule"]
        positions = {identifier: index for index, identifier in enumerate(schedule["order"])}
        for step in self.plan["steps"]:
            for dependency in step["depends_on"]:
                self.assertLess(positions[dependency], positions[step["id"]])
        self.assertEqual(schedule["critical_path_min"], 110)
        self.assertEqual(schedule["serial_total_min"], 140)
        self.assertIs(schedule["within_time"], True)

    def test_time_limit_violation_has_excess_minutes(self):
        self.plan["constraints"]["total_time_min"] = 100
        report = self.report()
        violation = next(item for item in report["violations"] if item["code"] == "time_limit_exceeded")
        self.assertEqual(violation["over_by_min"], 10)
        self.assertIs(report["schedule"]["within_time"], False)

    def test_serial_excess_warns_without_rejecting_parallel_schedule(self):
        self.plan["constraints"]["total_time_min"] = 120
        report = self.report()
        self.assertIn("serial_time_exceeded", self.codes(report, "warnings"))
        self.assertNotIn("time_limit_exceeded", self.codes(report))
        self.assertIs(report["schedule"]["within_time"], True)

    def test_missing_duration_and_dependency_remain_unknown(self):
        del self.plan["steps"][0]["duration_min"]
        report = self.report()
        self.assertEqual(report["schedule"]["critical_path_min"], "unknown")
        self.assertEqual(report["schedule"]["serial_total_min"], "unknown")
        self.assertEqual(report["schedule"]["within_time"], "unknown")
        self.plan = copy.deepcopy(EXAMPLE)
        del self.plan["steps"][1]["depends_on"]
        self.assertEqual(self.report()["schedule"]["critical_path_min"], "unknown")

    def test_cycle_detection_identifies_real_cycle_not_downstream(self):
        self.plan["steps"][0]["depends_on"] = ["s2"]
        with self.assertRaisesRegex(PLAN_CHECK.PlanError, r"环成员: .*s1.*s2") as caught:
            self.report()
        self.assertNotIn("s4", str(caught.exception))
        result, _ = self.cli(json.dumps(self.plan, ensure_ascii=False))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("环成员", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_budget_sum_and_overrun(self):
        self.plan["constraints"]["budget"] = 300
        report = self.report()
        self.assertEqual(report["budget_check"]["total_known_cost"], 320)
        self.assertIs(report["budget_check"]["is_lower_bound"], False)
        self.assertIs(report["budget_check"]["within_budget"], False)
        violation = next(item for item in report["violations"] if item["code"] == "budget_exceeded")
        self.assertEqual(violation["over_by"], 20)

    def test_decimal_budget_arithmetic_does_not_create_false_overrun(self):
        for step in self.plan["steps"]:
            step["materials"] = []
        self.plan["steps"][0]["materials"] = [{"name": "synthetic", "spec": "synthetic", "quantity": 3, "unit_price": 0.1, "currency": "CNY"}]
        self.plan["constraints"]["budget"] = 0.3
        report = self.report()
        self.assertEqual(report["budget_check"]["total_known_cost"], 0.3)
        self.assertIs(report["budget_check"]["within_budget"], True)

    def test_unknown_price_makes_subtotal_lower_bound(self):
        del self.plan["steps"][0]["materials"][0]["unit_price"]
        report = self.report()
        budget = report["budget_check"]
        self.assertEqual(budget["total_known_cost"], 200)
        self.assertIs(budget["is_lower_bound"], True)
        self.assertEqual(budget["within_budget"], "unknown")
        self.assertEqual(len(budget["unknown_cost_items"]), 1)
        self.assertEqual(budget["unknown_cost_items"][0]["unit_price"], "unknown")

    def test_lower_bound_can_still_prove_budget_exceeded(self):
        del self.plan["steps"][0]["materials"][0]["unit_price"]
        self.plan["constraints"]["budget"] = 100
        report = self.report()
        self.assertIs(report["budget_check"]["within_budget"], False)
        self.assertIn("budget_exceeded", self.codes(report))

    def test_mixed_currency_is_not_added_without_exchange_evidence(self):
        self.plan["steps"][0]["materials"][0]["currency"] = "USD"
        report = self.report()
        self.assertEqual(report["budget_check"]["total_known_cost"], 200)
        self.assertEqual(report["budget_check"]["within_budget"], "unknown")
        self.assertIn("currency_mismatch", self.codes(report, "warnings"))

    def test_full_factorial_design(self):
        design = self.report()["design_table"]
        self.assertEqual(len(design), 6)
        self.assertEqual(design[0], {"模拟剂量": 0, "读数延迟_min": 5})
        self.assertEqual(design[-1], {"模拟剂量": 10, "读数延迟_min": 10})
        self.assertEqual(len({tuple(row.items()) for row in design}), 6)

    def test_design_cap_512_and_truncation_uncertainty(self):
        self.plan["factors"] = [{"name": "first", "levels": list(range(23))}, {"name": "second", "levels": list(range(23))}]
        report = self.report()
        self.assertEqual(len(report["design_table"]), 512)
        warning = next(item for item in report["warnings"] if item["code"] == "design_truncated")
        self.assertEqual(warning["total_combinations"], 529)
        self.assertTrue(any("截断" in item for item in report["uncertainty"]))

    def test_no_factors_and_empty_levels_are_explicit(self):
        del self.plan["factors"]
        report = self.report()
        self.assertEqual(report["design_table"], [])
        self.assertTrue(any("未提供 factors" in item for item in report["uncertainty"]))
        self.plan["factors"] = [{"name": "dose", "levels": []}]
        report = self.report()
        self.assertEqual(report["design_table"], [])
        self.assertIn("factors[0].levels", {item["path"] for item in report["confirmation_items"]})

    def test_blank_only_control_warns_about_positive_and_negative(self):
        self.plan["controls"] = self.plan["controls"][:1]
        report = self.report()
        warning = next(item for item in report["warnings"] if item["code"] == "missing_reference_controls")
        self.assertEqual(warning["missing_types"], ["negative", "positive"])

    def test_absent_controls_warn_and_reduce_completeness(self):
        del self.plan["controls"]
        report = self.report()
        self.assertIn("missing_controls", self.codes(report, "warnings"))
        self.assertEqual(report["completeness"]["elements"]["controls"]["score"], 0)

    def test_bad_json_and_wrong_steps_type_exit_nonzero(self):
        for raw in ("not JSON", "[]", '{"steps": {}}', '{"steps": null}'):
            with self.subTest(raw=raw):
                result, _ = self.cli(raw)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("plan_check:", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_unknown_dependency_exits_nonzero(self):
        self.plan["steps"][0]["depends_on"] = ["not-a-step"]
        result, _ = self.cli(json.dumps(self.plan, ensure_ascii=False))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("引用不存在的 id: not-a-step", result.stderr)

    def test_bad_nested_types_ranges_and_negative_numbers_are_rejected(self):
        mutations = [
            ("equipment", {}),
            ("materials", ["bad item"]),
            ("duration_min", -1),
            ("parameters", [{"value": True}]),
            ("parameters", [{"allowed": [40, 30]}]),
            ("equipment", [{"range": [1]}]),
        ]
        for field, value in mutations:
            with self.subTest(field=field, value=value):
                self.plan = copy.deepcopy(EXAMPLE)
                self.plan["steps"][0][field] = value
                with self.assertRaises(PLAN_CHECK.PlanError):
                    self.report()

    def test_duplicate_ids_and_factor_names_are_rejected(self):
        self.plan["steps"][1]["id"] = "s1"
        with self.assertRaisesRegex(PLAN_CHECK.PlanError, "唯一"):
            self.report()
        self.plan = copy.deepcopy(EXAMPLE)
        self.plan["factors"][1]["name"] = self.plan["factors"][0]["name"]
        with self.assertRaisesRegex(PLAN_CHECK.PlanError, "唯一"):
            self.report()

    def test_nonfinite_json_and_duplicate_keys_are_rejected(self):
        for raw in ('{"objective": "first", "objective": "second"}', '{"constraints": {"budget": NaN}}', '{"constraints": {"budget": 1e999}}'):
            with self.subTest(raw=raw):
                result, _ = self.cli(raw)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("plan_check:", result.stderr)

    def test_cli_stdout_and_output_file_are_equivalent(self):
        raw = json.dumps(self.plan, ensure_ascii=False)
        stdout_result, _ = self.cli(raw)
        file_result, content = self.cli(raw, output=True)
        self.assertEqual(stdout_result.returncode, 0, stdout_result.stderr)
        self.assertEqual(file_result.returncode, 0, file_result.stderr)
        self.assertEqual(file_result.stdout, "")
        self.assertEqual(json.loads(stdout_result.stdout), json.loads(content))
        self.assertEqual(set(json.loads(content)), {"objective", "hypothesis", "completeness", "violations", "warnings", "schedule", "budget_check", "design_table", "confirmation_items", "uncertainty"})

    def test_cli_refuses_to_overwrite_input(self):
        with tempfile.TemporaryDirectory(prefix=".plan-check-tests-", dir=ROOT) as directory:
            path = Path(directory) / "input.json"
            raw = json.dumps(self.plan, ensure_ascii=False)
            path.write_text(raw, encoding="utf-8")
            result = subprocess.run([sys.executable, str(SCRIPT), "--input", str(path), "--output", str(path)], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("不得覆盖", result.stderr)
            self.assertEqual(path.read_text(encoding="utf-8"), raw)


if __name__ == "__main__":
    unittest.main()
