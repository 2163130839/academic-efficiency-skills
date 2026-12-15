import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from plan_check import check

SPEC = {
 "parameters": [
   {"name": "temperature", "unit": "degC", "min": 20, "max": 120, "step": 5},
   {"name": "pressure", "unit": "bar", "allowed_values": [1, 2, 3, 5]}],
 "constraints": [{"expression": "temperature + 10*pressure <= 150", "label": "safety"}],
 "resource_contract": {"currency": "CNY", "budget": 2000,
   "unit_prices": {"machine_hour": 120, "sample": 35},
   "booking": {"max_machine_hours": 10}},
 "candidate_plans": [
   {"plan_id": "A", "version": 1, "parameters": {"temperature": 80, "pressure": 3},
    "resources": {"machine_hour": 8, "sample": 12}, "claimed_cost": 1380},
   {"plan_id": "B", "version": 1, "parameters": {"temperature": 130, "pressure": 4},
    "resources": {"machine_hour": 20, "sample": 12}, "claimed_cost": 999},
   {"plan_id": "C", "version": 2, "parameters": {"temperature": 82, "pressure": 2},
    "resources": {"machine_hour": 6, "sample": 10}}]}

class TestPlanCheck(unittest.TestCase):
    def setUp(self): self.r = check(SPEC)
    def test_feasible_plan(self):
        a = self.r["plans"][0]
        self.assertTrue(a["feasible"]); self.assertEqual(a["recomputed_cost"], 1380.0)
        self.assertEqual(a["budget_headroom"], 620.0)
    def test_violations_caught(self):
        b = self.r["plans"][1]
        self.assertFalse(b["feasible"])
        joined = " ".join(b["violations"])
        for frag in ["above max", "finite domain", "claimed_cost", "exceeds budget", "booking"]:
            self.assertIn(frag, joined)
    def test_off_grid_warning_not_violation(self):
        c = self.r["plans"][2]
        self.assertTrue(c["feasible"]); self.assertTrue(c["warnings"])
    def test_feasible_ids(self):
        self.assertEqual(self.r["feasible_plan_ids"], ["A", "C"])

if __name__ == "__main__": unittest.main()
