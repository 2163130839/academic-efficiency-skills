#!/usr/bin/env python3
"""Unit tests for scripts/optimize.py. Run from the package root:

    python3 -m unittest discover -s tests -v
"""

import contextlib
import io
import itertools
import json
import math
import os
import sys
from types import SimpleNamespace
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import optimize as opt  # noqa: E402


def make_factors(k, low=-1.0, high=1.0):
    return [{"name": f"x{i+1}", "low": low, "high": high, "unit": ""}
            for i in range(k)]


class TestDesigns(unittest.TestCase):
    def test_lhs_stratification(self):
        n, k = 20, 4
        rows = opt.lhs_unit(n, k, seed=123)
        self.assertEqual(len(rows), n)
        for j in range(k):
            strata = sorted(int(row[j] * n) for row in rows)
            self.assertEqual(strata, list(range(n)),
                             f"dimension {j} must hit every stratum once")
            for row in rows:
                self.assertTrue(0.0 <= row[j] < 1.0)

    def test_lhs_reproducible_with_seed(self):
        self.assertEqual(opt.lhs_unit(10, 3, 42), opt.lhs_unit(10, 3, 42))
        self.assertNotEqual(opt.lhs_unit(10, 3, 42), opt.lhs_unit(10, 3, 43))

    def test_full_factorial_count(self):
        for k in (2, 3, 5):
            self.assertEqual(len(opt.full_factorial(k)), 2 ** k)

    def test_fractional_factorial_count_and_resolution(self):
        points, info = opt.fractional_factorial(4, 1)  # 2^(4-1), D=ABC
        self.assertEqual(len(points), 8)
        self.assertEqual(info["resolution"], 4)
        points, info = opt.fractional_factorial(6, 2)  # 2^(6-2)
        self.assertEqual(len(points), 16)
        self.assertGreaterEqual(info["resolution"], 4)
        for row in points:
            self.assertTrue(all(v in (-1.0, 1.0) for v in row))

    def test_ccd_count(self):
        points, alpha = opt.central_composite(3, center_points=4, alpha=None)
        self.assertEqual(len(points), 2 ** 3 + 2 * 3 + 4)
        self.assertAlmostEqual(alpha, 8 ** 0.25)  # rotatable
        face, alpha_face = opt.central_composite(3, center_points=2, alpha=1.0)
        self.assertEqual(alpha_face, 1.0)
        self.assertTrue(all(abs(v) <= 1.0 for row in face for v in row))

    def test_box_behnken_count(self):
        for k in (3, 4):
            points = opt.box_behnken(k, center_points=3)
            self.assertEqual(len(points), 2 * k * (k - 1) + 3)
        with self.assertRaises(opt.InputError):
            opt.box_behnken(2, center_points=3)


class TestConstraints(unittest.TestCase):
    def test_constraint_filtering_actually_filters(self):
        spec = {
            "mode": "design", "method": "full_factorial",
            "objective": {"name": "y", "direction": "maximize"},
            "factors": [{"name": "temperature_C", "low": 100, "high": 300},
                        {"name": "time_h", "low": 1, "high": 10}],
            "constraints": [{"name": "temp_cap",
                             "coefficients": {"temperature_C": 1.0},
                             "rhs": 200, "sense": "<="}],
        }
        result = opt.run(spec)
        self.assertEqual(result["n_generated"], 4)
        self.assertEqual(result["n_filtered"], 2)  # both 300 degC corners
        self.assertEqual(result["n_kept"], 2)
        for entry in result["points"]:
            self.assertLessEqual(entry["point"]["temperature_C"], 200)
        for entry in result["filtered_points"]:
            self.assertTrue(any("temp_cap" in r for r in entry["reasons"]))

    def test_sum_constraint_and_normalize(self):
        point = {"a": 0.3, "b": 0.5}
        normalized = opt.apply_normalize_sum(
            point, {"factors": ["a", "b"], "target": 1.0})
        self.assertAlmostEqual(normalized["a"] + normalized["b"], 1.0)
        factors = [{"name": "a", "low": 0, "high": 1, "unit": ""},
                   {"name": "b", "low": 0, "high": 1, "unit": ""}]
        constraints = opt.parse_constraints(
            [{"type": "sum", "factors": ["a", "b"], "rhs": 1.0,
              "sense": "==", "tolerance": 0.001}], factors)
        self.assertEqual(opt.constraint_violations(normalized, constraints,
                                                   factors), [])
        self.assertTrue(opt.constraint_violations(point, constraints, factors))


class TestResponseSurface(unittest.TestCase):
    def test_recovers_known_quadratic_optimum(self):
        # Truth (coded units): y = 10 - (x1-0.3)^2 - 2*(x2+0.2)^2
        # optimum at (0.3, -0.2), y=10.
        coded = opt.box_behnken(3, center_points=3)  # 3rd factor unused-ish
        coded = [row[:2] for row in opt.central_composite(2, 5, 1.0)[0]]
        coded += opt.lhs_coded(12, 2, seed=5)
        y = [10 - (c[0] - 0.3) ** 2 - 2 * (c[1] + 0.2) ** 2 for c in coded]
        factors = make_factors(2)
        fit = opt.fit_response_surface(coded, y, ["x1", "x2"])
        self.assertGreater(fit["r2"], 0.9999)
        optimum = opt.optimize_quadratic(fit["coefficients"], factors, [],
                                         "maximize", None)
        self.assertAlmostEqual(optimum["coded"][0], 0.3, delta=0.02)
        self.assertAlmostEqual(optimum["coded"][1], -0.2, delta=0.02)
        self.assertAlmostEqual(optimum["predicted"], 10.0, delta=0.05)

    def test_optimum_respects_constraint(self):
        coded = opt.lhs_coded(25, 2, seed=9)
        y = [-(c[0] - 0.9) ** 2 - (c[1]) ** 2 for c in coded]  # opt x1=0.9
        factors = make_factors(2)
        fit = opt.fit_response_surface(coded, y, ["x1", "x2"])
        constraints = opt.parse_constraints(
            [{"name": "x1_cap", "coefficients": {"x1": 1.0},
              "rhs": 0.2, "sense": "<="}], factors)
        optimum = opt.optimize_quadratic(fit["coefficients"], factors,
                                         constraints, "maximize", None)
        self.assertLessEqual(optimum["point"]["x1"], 0.2 + 1e-6)
        self.assertAlmostEqual(optimum["point"]["x1"], 0.2, delta=0.02)


class TestGaussianProcessEI(unittest.TestCase):
    def test_ei_nonnegative_and_zero_sigma(self):
        self.assertEqual(opt.expected_improvement(5, 0, 4, "maximize"), 0.0)
        for mu, sigma in [(0, 1), (10, 0.1), (-5, 2)]:
            self.assertGreaterEqual(
                opt.expected_improvement(mu, sigma, 0, "maximize"), 0.0)
            self.assertGreaterEqual(
                opt.expected_improvement(mu, sigma, 0, "minimize"), 0.0)

    def test_gp_interpolates_training_points(self):
        coded = opt.lhs_coded(10, 2, seed=3)
        y = [math.sin(2 * c[0]) + c[1] ** 2 for c in coded]
        gp = opt.GaussianProcess(coded, y)
        for c, yv in zip(coded, y):
            mu, sigma = gp.predict(c)
            self.assertAlmostEqual(mu, yv, delta=0.05)
            self.assertLess(sigma, 0.1)

    def test_recommendations_feasible_and_counted(self):
        spec = {
            "mode": "recommend", "seed": 42, "recommend_n": 3,
            "candidate_pool": 2000,
            "objective": {"name": "y", "direction": "maximize"},
            "factors": [{"name": "temperature_C", "low": 100, "high": 300},
                        {"name": "time_h", "low": 1, "high": 10}],
            "constraints": [{"name": "temp_cap",
                             "coefficients": {"temperature_C": 1.0},
                             "rhs": 220, "sense": "<="}],
            "data": [{"x": {"temperature_C": t, "time_h": h}, "y": yv}
                     for t, h, yv in [(120, 2, 40), (180, 5, 62),
                                       (200, 8, 58), (150, 3, 55),
                                       (210, 6, 66), (130, 9, 45)]],
        }
        result = opt.run(spec)
        self.assertEqual(len(result["recommendations"]), 3)
        self.assertGreater(result["n_candidates_filtered"], 0)
        for rec in result["recommendations"]:
            self.assertLessEqual(rec["point"]["temperature_C"], 220)
            self.assertGreaterEqual(rec["expected_improvement"], 0.0)
            self.assertGreaterEqual(rec["predicted_std"], 0.0)


class TestCLI(unittest.TestCase):
    def run_cli(self, input_path, *extra):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            returncode = opt.main(["--input", input_path, *extra])
        return SimpleNamespace(returncode=returncode, stdout=stdout.getvalue(),
                               stderr=stderr.getvalue())

    def test_examples_end_to_end(self):
        expected = {
            "material-synthesis-input.json": ("design", "points"),
            "battery-electrolyte-input.json": ("recommend", "recommendations"),
            "enzyme-reaction-input.json": ("analyze", "predicted_optimum"),
        }
        for fname, (mode, key) in expected.items():
            proc = self.run_cli(os.path.join(ROOT, "examples", fname),
                                "--format", "json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["mode"], mode)
            self.assertIn(key, payload)

    def test_both_format_contains_markdown_and_json(self):
        proc = self.run_cli(
            os.path.join(ROOT, "examples", "enzyme-reaction-input.json"),
            "--format", "both")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("# Experimental Parameter Optimization", proc.stdout)
        self.assertIn("---JSON---", proc.stdout)

    def test_bad_input_nonzero_exit(self):
        bad = os.path.join(ROOT, "tests", "_bad_input.json")
        with open(bad, "w", encoding="utf-8") as fh:
            json.dump({"mode": "design", "factors": []}, fh)
        try:
            proc = self.run_cli(bad)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("error", proc.stderr.lower())
        finally:
            os.remove(bad)


if __name__ == "__main__":
    unittest.main()
