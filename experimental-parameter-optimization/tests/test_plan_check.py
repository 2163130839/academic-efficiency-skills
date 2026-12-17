import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from plan_check import check


SPEC = {
    "parameters": [
        {"name": "temperature", "unit": "degC", "min": 20, "max": 120, "step": 5},
        {"name": "pressure", "unit": "bar", "allowed_values": [1, 2, 3, 5]},
    ],
    "constraints": [{"expression": "temperature + 10*pressure <= 150", "label": "safety"}],
    "resource_contract": {
        "currency": "CNY", "budget": 2000,
        "unit_prices": {"machine_hour": 120, "sample": 35},
        "booking": {"max_machine_hours": 10},
    },
    "candidate_plans": [
        {"plan_id": "A", "version": 1,
         "parameters": {"temperature": 80, "pressure": 3},
         "resources": {"machine_hour": 8, "sample": 12}, "claimed_cost": 1380},
        {"plan_id": "B", "version": 1,
         "parameters": {"temperature": 130, "pressure": 4},
         "resources": {"machine_hour": 20, "sample": 12}, "claimed_cost": 999},
        {"plan_id": "C", "version": 2,
         "parameters": {"temperature": 82, "pressure": 2},
         "resources": {"machine_hour": 6, "sample": 10}},
    ],
}


def plan_result(spec, plan_id):
    return next(row for row in check(spec)["plans"] if row["plan_id"] == plan_id)


def check_status(result, subject):
    return next(row["status"] for row in result["checks"]
                if row["subject"] == subject)


class TestPlanCheckCompatibility(unittest.TestCase):
    def test_feasible_plan_and_legacy_fields(self):
        a = plan_result(SPEC, "A")
        self.assertTrue(a["feasible"])
        self.assertEqual(a["recomputed_cost"], 1380.0)
        self.assertEqual(a["budget_headroom"], 620.0)
        self.assertIn("violations", a)
        self.assertIn("warnings", a)

    def test_bounds_finite_domain_step_cost_budget_and_booking(self):
        b = plan_result(SPEC, "B")
        self.assertEqual(b["verdict"], "infeasible")
        subjects = {row["subject"] for row in b["checks"]
                    if row["status"] == "violation"}
        self.assertIn("parameter:temperature", subjects)
        self.assertIn("parameter:pressure", subjects)
        self.assertIn("claimed_cost", subjects)
        self.assertIn("budget", subjects)
        self.assertIn("booking:machine_hours", subjects)

    def test_step_off_grid_is_a_violation(self):
        c = plan_result(SPEC, "C")
        self.assertEqual(c["verdict"], "infeasible")
        self.assertEqual(check_status(c, "parameter:temperature"), "violation")
        self.assertTrue(any("off step grid" in row["reason"] for row in c["checks"]))


class TestAdditionalConstraints(unittest.TestCase):
    def test_composition_ratio_and_mutual_exclusion(self):
        spec = {
            "parameters": [
                {"name": "solvent_a", "min": 0, "max": 1},
                {"name": "solvent_b", "min": 0, "max": 1},
                {"name": "additive_x", "min": 0, "max": 1},
                {"name": "additive_y", "min": 0, "max": 1},
            ],
            "constraints": [
                {"type": "composition", "components": ["solvent_a", "solvent_b"],
                 "target": 1, "tolerance": 0.001},
                {"type": "ratio", "numerator": "solvent_a", "denominator": "solvent_b",
                 "minimum": 1, "maximum": 2},
                {"type": "mutual_exclusion", "parameters": ["additive_x", "additive_y"]},
            ],
            "resource_contract": {"budget": 0},
            "candidate_plans": [{"plan_id": "mix", "parameters": {
                "solvent_a": 0.6, "solvent_b": 0.4, "additive_x": 0.1, "additive_y": 0.2,
            }}],
        }
        result = check(spec)["plans"][0]
        self.assertEqual(check_status(result, "constraint:composition"), "pass")
        self.assertEqual(check_status(result, "constraint:ratio"), "pass")
        self.assertEqual(check_status(result, "constraint:mutual_exclusion"), "violation")

    def test_minimum_batch_and_window_capacity(self):
        spec = {
            "parameters": [{"name": "temperature", "min": 0, "max": 100}],
            "constraints": [
                {"type": "minimum_batch", "resource": "sample", "minimum": 4},
                {"type": "capacity", "resource": "machine_hour", "maximum": 8},
            ],
            "resource_contract": {
                "budget": 1000,
                "unit_prices": {"sample": 1, "machine_hour": 1},
                "booking": {"time_capacities": {
                    "machine_hour": {"max_quantity": 10, "window_days": 14,
                                     "prorate": True},
                }},
            },
            "candidate_plans": [{
                "plan_id": "short-window", "parameters": {"temperature": 50},
                "resources": {"sample": 3, "machine_hour": 6},
                "resource_windows": {"machine_hour": {"quantity": 6, "window_days": 7}},
            }],
        }
        result = check(spec)["plans"][0]
        self.assertEqual(check_status(result, "constraint:minimum_batch"), "violation")
        self.assertEqual(check_status(result, "constraint:capacity"), "pass")
        self.assertEqual(check_status(result, "time_capacity:machine_hour"), "violation")

        unpriced_by_time = copy.deepcopy(spec)
        unpriced_by_time["candidate_plans"][0]["resources"]["sample"] = 4
        time_capacity = unpriced_by_time["resource_contract"]["booking"][
            "time_capacities"]["machine_hour"]
        del time_capacity["prorate"]
        unresolved = check(unpriced_by_time)["plans"][0]
        self.assertEqual(check_status(unresolved, "time_capacity:machine_hour"),
                         "cannot_determine")
        self.assertEqual(unresolved["verdict"], "indeterminate")

    def test_fixed_fee_and_tiered_variable_cost(self):
        spec = {
            "parameters": [{"name": "x", "min": 0, "max": 1}],
            "resource_contract": {
                "budget": 1800,
                "unit_prices": {"machine_hour": 120},
                "fixed_fees": {"machine_hour": 50},
                "tiered_prices": {"sample": [
                    {"up_to": 10, "unit_price": 35},
                    {"up_to": None, "unit_price": 25},
                ]},
                "tiered_price_mode": "marginal",
            },
            "candidate_plans": [{"plan_id": "tiered", "parameters": {"x": 0.5},
                                 "resources": {"machine_hour": 8, "sample": 12},
                                 "claimed_cost": 1410}],
        }
        result = check(spec)["plans"][0]
        self.assertEqual(result["verdict"], "feasible")
        self.assertEqual(result["recomputed_cost"], 1410.0)
        self.assertEqual(result["cost_lines"]["machine_hour"]["total"], 1010.0)
        self.assertEqual(result["cost_lines"]["sample"]["total"], 400.0)
        self.assertEqual(result["cost_lines"]["sample"]["tiers"][0]["arithmetic"],
                         "10 × 35 = 350.00")
        self.assertEqual(result["cost_lines"]["sample"]["tiers"][1]["arithmetic"],
                         "2 × 25 = 50.00")
        self.assertIn("8 units: variable 960.00 + fixed 50.00 = 1010.00",
                      result["cost_lines"]["machine_hour"]["arithmetic"])

    def test_all_units_tier_mode_and_ambiguous_schedule(self):
        spec = {
            "parameters": [{"name": "x", "min": 0, "max": 1}],
            "resource_contract": {
                "budget": 500,
                "tiered_prices": {"sample": [
                    {"up_to": 10, "unit_price": 35},
                    {"up_to": None, "unit_price": 25},
                ]},
                "tiered_price_mode": "all_units",
            },
            "candidate_plans": [{"plan_id": "all-units", "parameters": {"x": 0.5},
                                 "resources": {"sample": 12}, "claimed_cost": 300}],
        }
        result = check(spec)["plans"][0]
        self.assertEqual(result["verdict"], "feasible")
        self.assertEqual(result["cost_lines"]["sample"]["variable_cost"], 300.0)
        self.assertEqual(result["cost_lines"]["sample"]["tiers"][0]["arithmetic"],
                         "12 × 25 = 300.00")

        del spec["resource_contract"]["tiered_price_mode"]
        unresolved = check(spec)["plans"][0]
        self.assertEqual(check_status(unresolved, "cost:sample"), "cannot_determine")
        self.assertEqual(unresolved["verdict"], "indeterminate")

    def test_unparseable_constraint_is_indeterminate(self):
        spec = {
            "parameters": [{"name": "x", "min": 0, "max": 1}],
            "constraints": [{"label": "unsupported", "expression": "x >> 2"}],
            "resource_contract": {"budget": 0},
            "candidate_plans": [{"plan_id": "unknown", "parameters": {"x": 0.5}}],
        }
        result = check(spec)
        plan = result["plans"][0]
        self.assertEqual(plan["verdict"], "indeterminate")
        self.assertIsNone(plan["feasible"])
        self.assertEqual(result["indeterminate_plan_ids"], ["unknown"])
        self.assertEqual(check_status(plan, "constraint:unsupported"), "cannot_determine")

    def test_missing_resource_price_is_not_assumed_free(self):
        spec = {
            "parameters": [{"name": "x", "min": 0, "max": 1}],
            "resource_contract": {"budget": 500},
            "candidate_plans": [{"plan_id": "unpriced", "parameters": {"x": 0.5},
                                 "resources": {"sample": 4}}],
        }
        result = check(spec)
        plan = result["plans"][0]
        self.assertEqual(check_status(plan, "cost:sample"), "cannot_determine")
        self.assertEqual(check_status(plan, "budget"), "cannot_determine")
        self.assertEqual(plan["verdict"], "indeterminate")
        self.assertIsNone(plan["recomputed_cost"])


class TestThreePlanExample(unittest.TestCase):
    def test_three_versioned_differentiated_plans_and_infeasibility(self):
        with (ROOT / "examples" / "bounded-contracts.json").open(encoding="utf-8") as file:
            spec = json.load(file)
        result = check(spec)
        self.assertEqual(result["candidate_set"]["candidate_count"], 3)
        self.assertEqual(result["candidate_set"]["distinct_design_count"], 3)
        self.assertEqual(result["candidate_set"]["status"], "pass")
        self.assertEqual([plan["verdict"] for plan in result["plans"]],
                         ["feasible", "feasible", "infeasible"])
        self.assertEqual([plan["recomputed_cost"] for plan in result["plans"]],
                         [1050.0, 1410.0, 1750.0])
        self.assertEqual([plan["budget_headroom"] for plan in result["plans"]],
                         [750.0, 390.0, 50.0])
        self.assertEqual(check_status(result["plans"][2],
                                      "constraint:planning_safety_envelope"), "violation")
        self.assertEqual(check_status(result["plans"][2], "budget"), "pass")
        self.assertEqual(check_status(result["plans"][2], "booking:machine_hour"), "pass")
        strategies = {plan["strategy"] for plan in spec["candidate_plans"]}
        self.assertEqual(len(strategies), 3)

    def test_all_three_infeasible_are_reported_without_executable_ids(self):
        with (ROOT / "examples" / "bounded-contracts.json").open(encoding="utf-8") as file:
            spec = json.load(file)
        for plan in spec["candidate_plans"]:
            plan["parameters"] = {"temperature_C": 120, "pressure_bar": 4}
        result = check(spec)
        self.assertEqual([plan["verdict"] for plan in result["plans"]],
                         ["infeasible", "infeasible", "infeasible"])
        self.assertEqual(result["feasible_plan_ids"], [])
        self.assertFalse(result["all_feasible"])
        self.assertTrue(all(check_status(plan, "constraint:planning_safety_envelope")
                            == "violation" for plan in result["plans"]))


if __name__ == "__main__":
    unittest.main()
