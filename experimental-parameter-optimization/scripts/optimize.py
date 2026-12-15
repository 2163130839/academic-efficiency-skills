#!/usr/bin/env python3
"""Experimental parameter optimization toolkit (pure standard library).

Modes (selected by the ``mode`` field of the input JSON):
  design    -- generate a DOE design (full/fractional factorial, LHS,
               central composite, Box-Behnken) with constraint filtering.
  analyze   -- fit a quadratic response surface to existing data and
               predict the constrained optimum.
  recommend -- fit a Gaussian-process surrogate (RBF kernel) to existing
               data and recommend the next experiments by Expected
               Improvement (Bayesian optimization).

All numbers are computed here deterministically; callers (human or LLM)
only interpret the output.  Factors are handled in coded units
(low -> -1, high -> +1) internally and reported in real units.

Usage:
  python3 scripts/optimize.py --input in.json --format both
  python3 scripts/optimize.py --input in.json --format json --out-json r.json
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import random
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

Point = Dict[str, float]  # factor name -> real-unit value
Coded = List[float]       # coded coordinates, aligned with factor order


class InputError(ValueError):
    """Raised for any invalid user input; CLI turns it into exit code 2."""


# --------------------------------------------------------------------------
# Input parsing / validation
# --------------------------------------------------------------------------

def parse_factors(spec: Any) -> List[Dict[str, Any]]:
    if not isinstance(spec, list) or not spec:
        raise InputError("factors must be a non-empty list")
    factors, seen = [], set()
    for i, f in enumerate(spec):
        if not isinstance(f, dict) or "name" not in f:
            raise InputError(f"factors[{i}] must be an object with a name")
        name = str(f["name"])
        if name in seen:
            raise InputError(f"duplicate factor name: {name}")
        seen.add(name)
        try:
            low, high = float(f["low"]), float(f["high"])
        except (KeyError, TypeError, ValueError):
            raise InputError(f"factor {name}: numeric low/high are required")
        if not low < high:
            raise InputError(f"factor {name}: low ({low}) must be < high ({high})")
        factors.append({"name": name, "low": low, "high": high,
                        "unit": str(f.get("unit", ""))})
    if len(factors) > 12:
        raise InputError("at most 12 factors are supported")
    return factors


def parse_objective(spec: Any) -> Dict[str, str]:
    spec = spec or {}
    direction = str(spec.get("direction", "maximize")).lower()
    if direction not in ("maximize", "minimize"):
        raise InputError("objective.direction must be maximize or minimize")
    return {"name": str(spec.get("name", "response")), "direction": direction}


def parse_constraints(spec: Any, factors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Constraints are evaluated in real units.

    Linear form: {"name":..., "coefficients": {"temperature_C": 1.0},
                  "rhs": 200, "sense": "<="}
    Sum form:    {"name":..., "type": "sum", "factors": ["a", "b"],
                  "rhs": 1.0, "sense": "==", "tolerance": 0.02}
    """
    names = {f["name"] for f in factors}
    out = []
    for i, c in enumerate(spec or []):
        if not isinstance(c, dict):
            raise InputError(f"constraints[{i}] must be an object")
        sense = str(c.get("sense", "<="))
        if sense not in ("<=", ">=", "=="):
            raise InputError(f"constraints[{i}].sense must be <=, >= or ==")
        try:
            rhs = float(c["rhs"])
        except (KeyError, TypeError, ValueError):
            raise InputError(f"constraints[{i}].rhs must be numeric")
        if c.get("type") == "sum":
            flist = [str(x) for x in c.get("factors", [])]
            unknown = [x for x in flist if x not in names]
            if not flist or unknown:
                raise InputError(f"constraints[{i}]: unknown sum factors {unknown}")
            coef = {x: 1.0 for x in flist}
        else:
            coef = {}
            for k, v in (c.get("coefficients") or {}).items():
                if k not in names:
                    raise InputError(f"constraints[{i}]: unknown factor {k}")
                coef[k] = float(v)
            if not coef:
                raise InputError(f"constraints[{i}]: coefficients are required")
        out.append({"name": str(c.get("name", f"constraint_{i+1}")),
                    "coefficients": coef, "rhs": rhs, "sense": sense,
                    "tolerance": float(c.get("tolerance", 1e-9))})
    return out


def constraint_violations(point: Point, constraints: List[Dict[str, Any]],
                          factors: List[Dict[str, Any]],
                          check_bounds: bool = True,
                          skip_bound_factors: Optional[set] = None) -> List[str]:
    """Return human-readable reasons this point is infeasible ([] = feasible)."""
    reasons = []
    skip = skip_bound_factors or set()
    if check_bounds:
        for f in factors:
            if f["name"] in skip:
                continue
            v = point[f["name"]]
            tol = 1e-9 * max(1.0, abs(f["high"] - f["low"]))
            if v < f["low"] - tol or v > f["high"] + tol:
                reasons.append(
                    f"{f['name']}={v:.6g} outside [{f['low']:.6g}, {f['high']:.6g}]")
    for c in constraints:
        lhs = sum(coef * point[name] for name, coef in c["coefficients"].items())
        tol = c["tolerance"]
        bad = (lhs > c["rhs"] + tol if c["sense"] == "<=" else
               lhs < c["rhs"] - tol if c["sense"] == ">=" else
               abs(lhs - c["rhs"]) > tol)
        if bad:
            reasons.append(
                f"{c['name']}: {lhs:.6g} {c['sense']} {c['rhs']:.6g} violated")
    return reasons


def coded_to_real(coded: Coded, factors: List[Dict[str, Any]]) -> Point:
    return {f["name"]: (f["low"] + f["high"]) / 2.0
            + c * (f["high"] - f["low"]) / 2.0
            for f, c in zip(factors, coded)}


def real_to_coded(point: Point, factors: List[Dict[str, Any]]) -> Coded:
    out = []
    for f in factors:
        if f["name"] not in point:
            raise InputError(f"data point is missing factor {f['name']}")
        mid, half = (f["low"] + f["high"]) / 2.0, (f["high"] - f["low"]) / 2.0
        out.append((float(point[f["name"]]) - mid) / half)
    return out


def apply_normalize_sum(point: Point, spec: Optional[Dict[str, Any]]) -> Point:
    """Scale listed factors so they sum to target (mixture proportions)."""
    if not spec:
        return point
    names = [str(x) for x in spec.get("factors", [])]
    target = float(spec.get("target", 1.0))
    total = sum(point[n] for n in names)
    if total <= 0:
        raise InputError("normalize_sum: listed factors must sum to a positive value")
    out = dict(point)
    for n in names:
        out[n] = point[n] * target / total
    return out


# --------------------------------------------------------------------------
# Design generators (coded units)
# --------------------------------------------------------------------------

def full_factorial(k: int) -> List[Coded]:
    return [list(p) for p in itertools.product((-1.0, 1.0), repeat=k)]


def fractional_factorial(k: int, p: int) -> Tuple[List[Coded], Dict[str, Any]]:
    """2^(k-p) design. Generated factors are products of base-factor subsets
    chosen greedily (largest subsets first) to keep resolution high."""
    if p < 1 or k - p < 2:
        raise InputError("fractional_factorial needs p>=1 and k-p>=2 base factors")
    base = k - p
    candidates: List[Tuple[int, ...]] = []
    for size in range(2, min(base, 4) + 1):
        candidates.extend(itertools.combinations(range(base), size))
    if base > 4:
        candidates.append(tuple(range(base)))

    def resolution_of(gens: List[Tuple[int, ...]]) -> int:
        words = [set(g) | {base + j} for j, g in enumerate(gens)]
        closure = [set()]
        for w in words:
            closure += [c ^ w for c in list(closure)]
        return min((len(c) for c in closure if c), default=99)

    # Choose generators maximizing resolution (exhaustive when feasible,
    # greedy otherwise); tie-break toward larger subsets.
    combos = list(itertools.combinations(candidates, p))
    if len(combos) <= 20000:
        generators = list(max(
            combos, key=lambda g: (resolution_of(list(g)),
                                   sum(len(x) for x in g))))
    else:
        generators = []
        while len(generators) < p:
            best = max((c for c in candidates if c not in generators),
                       key=lambda c: (resolution_of(generators + [c]), len(c)))
            generators.append(best)
    points = []
    for row in full_factorial(base):
        full = list(row)
        for s in generators:
            v = 1.0
            for idx in s:
                v *= row[idx]
            full.append(v)
        points.append(full)
    # Defining relation: words are {generated factor} U {subset}; resolution
    # is the shortest word in the closure under symmetric difference.
    words = [set(s) | {base + j} for j, s in enumerate(generators)]
    closure = [set()]
    for w in words:
        closure += [c ^ w for c in list(closure)]
    resolution = min(len(c) for c in closure if c)
    letters = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    gen_desc = [f"{letters[base+j]}=" + "".join(letters[i] for i in s)
                for j, s in enumerate(generators)]
    info = {"generators": gen_desc, "resolution": resolution,
            "aliasing_note": (
                f"Resolution {resolution}: main effects are aliased with "
                f"{resolution-1}-factor interactions or higher; "
                "interpret significant effects with this aliasing in mind.")}
    return points, info


def lhs_unit(n: int, k: int, seed: int) -> List[List[float]]:
    """Latin hypercube in [0,1)^k: each dimension hits every stratum once."""
    if n < 2:
        raise InputError("lhs needs n>=2")
    rng = random.Random(seed)
    columns = []
    for _ in range(k):
        perm = list(range(n))
        rng.shuffle(perm)
        columns.append([(perm[i] + rng.random()) / n for i in range(n)])
    return [[columns[j][i] for j in range(k)] for i in range(n)]


def lhs_coded(n: int, k: int, seed: int) -> List[Coded]:
    return [[-1.0 + 2.0 * u for u in row] for row in lhs_unit(n, k, seed)]


def central_composite(k: int, center_points: int,
                      alpha: Optional[float]) -> Tuple[List[Coded], float]:
    if k > 7:
        raise InputError("ccd supports at most 7 factors (2^k factorial part)")
    fact = full_factorial(k)
    if alpha is None:
        alpha = len(fact) ** 0.25  # rotatable
    points = [list(r) for r in fact]
    for j in range(k):
        for sign in (-alpha, alpha):
            row = [0.0] * k
            row[j] = sign
            points.append(row)
    points += [[0.0] * k for _ in range(center_points)]
    return points, alpha


def box_behnken(k: int, center_points: int) -> List[Coded]:
    if k < 3:
        raise InputError("box_behnken needs at least 3 factors")
    points = []
    for a, b in itertools.combinations(range(k), 2):
        for sa, sb in itertools.product((-1.0, 1.0), repeat=2):
            row = [0.0] * k
            row[a], row[b] = sa, sb
            points.append(row)
    points += [[0.0] * k for _ in range(center_points)]
    return points


# --------------------------------------------------------------------------
# Small dense linear algebra (pure standard library)
# --------------------------------------------------------------------------

def solve_linear(a: List[List[float]], b: List[float]) -> List[float]:
    """Gaussian elimination with partial pivoting."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            raise InputError("singular system: design/data do not identify the model "
                             "(add points or reduce model terms)")
        m[col], m[piv] = m[piv], m[col]
        for r in range(col + 1, n):
            factor = m[r][col] / m[col][col]
            for c in range(col, n + 1):
                m[r][c] -= factor * m[col][c]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (m[i][n] - sum(m[i][j] * x[j] for j in range(i + 1, n))) / m[i][i]
    return x


def cholesky(a: List[List[float]]) -> List[List[float]]:
    n = len(a)
    lower = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            s = a[i][j] - sum(lower[i][t] * lower[j][t] for t in range(j))
            if i == j:
                if s <= 0:
                    raise InputError("kernel matrix is not positive definite; "
                                     "increase noise or remove duplicate points")
                lower[i][j] = math.sqrt(s)
            else:
                lower[i][j] = s / lower[j][j]
    return lower


def cholesky_solve(lower: List[List[float]], b: List[float]) -> List[float]:
    n = len(b)
    y = [0.0] * n
    for i in range(n):
        y[i] = (b[i] - sum(lower[i][t] * y[t] for t in range(i))) / lower[i][i]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (y[i] - sum(lower[t][i] * x[t] for t in range(i + 1, n))) / lower[i][i]
    return x


# --------------------------------------------------------------------------
# Quadratic response surface
# --------------------------------------------------------------------------

def quadratic_terms(k: int, names: List[str]) -> List[str]:
    terms = ["intercept"] + names[:] + [f"{n}^2" for n in names]
    terms += [f"{names[i]}:{names[j]}"
              for i, j in itertools.combinations(range(k), 2)]
    return terms


def quadratic_features(coded: Coded) -> List[float]:
    k = len(coded)
    feats = [1.0] + list(coded) + [c * c for c in coded]
    feats += [coded[i] * coded[j] for i, j in itertools.combinations(range(k), 2)]
    return feats


def fit_response_surface(coded_data: List[Coded], y: List[float],
                         names: List[str]) -> Dict[str, Any]:
    k = len(names)
    terms = quadratic_terms(k, names)
    if len(y) < len(terms):
        raise InputError(
            f"quadratic model has {len(terms)} terms but only {len(y)} data "
            "points; collect more data or use recommend (GP) mode")
    x_rows = [quadratic_features(c) for c in coded_data]
    p = len(terms)
    xtx = [[sum(r[i] * r[j] for r in x_rows) for j in range(p)] for i in range(p)]
    for i in range(p):
        xtx[i][i] += 1e-10  # negligible ridge for numerical stability
    xty = [sum(r[i] * yv for r, yv in zip(x_rows, y)) for i in range(p)]
    beta = solve_linear(xtx, xty)
    y_hat = [sum(b * f for b, f in zip(beta, r)) for r in x_rows]
    y_mean = sum(y) / len(y)
    ss_res = sum((a - b) ** 2 for a, b in zip(y, y_hat))
    ss_tot = sum((a - y_mean) ** 2 for a in y)
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0
    dof = max(len(y) - p, 1)
    return {"terms": terms, "coefficients": beta, "r2": r2,
            "rmse": math.sqrt(ss_res / dof),
            "residuals": [a - b for a, b in zip(y, y_hat)]}


def predict_quadratic(beta: List[float], coded: Coded) -> float:
    return sum(b * f for b, f in zip(beta, quadratic_features(coded)))


def optimize_quadratic(beta: List[float], factors: List[Dict[str, Any]],
                       constraints: List[Dict[str, Any]], direction: str,
                       normalize_spec: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Grid search over the coded cube + coordinate-descent refinement."""
    k = len(factors)
    sign = 1.0 if direction == "maximize" else -1.0
    levels = max(5, min(41, int(200000 ** (1.0 / k))))
    grid = [-1.0 + 2.0 * i / (levels - 1) for i in range(levels)]
    skip_bounds = set(normalize_spec["factors"]) if normalize_spec else set()

    def feasible_value(coded: Coded) -> Optional[float]:
        point = apply_normalize_sum(coded_to_real(coded, factors), normalize_spec)
        if constraint_violations(point, constraints, factors,
                                 skip_bound_factors=skip_bounds):
            return None
        return sign * predict_quadratic(beta, coded)

    best_coded, best_val = None, None
    for combo in itertools.product(grid, repeat=k):
        val = feasible_value(list(combo))
        if val is not None and (best_val is None or val > best_val):
            best_coded, best_val = list(combo), val
    if best_coded is None:
        raise InputError("no feasible point inside the factor ranges satisfies "
                         "all constraints; relax the constraints")
    step = 2.0 / (levels - 1)
    while step > 1e-6:
        improved = False
        for j in range(k):
            for delta in (step, -step):
                trial = best_coded[:]
                trial[j] = max(-1.0, min(1.0, trial[j] + delta))
                val = feasible_value(trial)
                if val is not None and val > best_val + 1e-12:
                    best_coded, best_val, improved = trial, val, True
        if not improved:
            step /= 2.0
    point = apply_normalize_sum(coded_to_real(best_coded, factors), normalize_spec)
    return {"coded": best_coded, "point": point,
            "predicted": predict_quadratic(beta, best_coded),
            "on_boundary": any(abs(c) > 0.999 for c in best_coded)}


# --------------------------------------------------------------------------
# Gaussian process + Expected Improvement
# --------------------------------------------------------------------------

def _norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _norm_pdf(z: float) -> float:
    return math.exp(-0.5 * z * z) / math.sqrt(2.0 * math.pi)


class GaussianProcess:
    """RBF-kernel GP on coded inputs, standardized outputs."""

    def __init__(self, coded_data: List[Coded], y: List[float],
                 lengthscale: float = 1.0, noise: float = 1e-6):
        if len(y) < 3:
            raise InputError("recommend mode needs at least 3 observed points")
        self.x = coded_data
        self.y_mean = sum(y) / len(y)
        var = sum((v - self.y_mean) ** 2 for v in y) / len(y)
        self.y_std = math.sqrt(var) if var > 0 else 1.0
        self.y_std = self.y_std or 1.0
        z = [(v - self.y_mean) / self.y_std for v in y]
        self.lengthscale = lengthscale
        n = len(z)
        kernel = [[self._k(coded_data[i], coded_data[j])
                   + (noise if i == j else 0.0) for j in range(n)]
                  for i in range(n)]
        self.lower = cholesky(kernel)
        self.alpha = cholesky_solve(self.lower, z)

    def _k(self, a: Coded, b: Coded) -> float:
        d2 = sum((u - v) ** 2 for u, v in zip(a, b))
        return math.exp(-0.5 * d2 / (self.lengthscale ** 2))

    def predict(self, coded: Coded) -> Tuple[float, float]:
        """Posterior mean and standard deviation in original y units."""
        ks = [self._k(coded, xi) for xi in self.x]
        mean_z = sum(k * a for k, a in zip(ks, self.alpha))
        v = cholesky_solve(self.lower, ks)
        var_z = max(1.0 - sum(k * vi for k, vi in zip(ks, v)), 0.0)
        return (self.y_mean + mean_z * self.y_std,
                math.sqrt(var_z) * self.y_std)


def expected_improvement(mu: float, sigma: float, best: float,
                         direction: str, xi: float = 0.01) -> float:
    if sigma <= 0:
        return 0.0
    improvement = (mu - best - xi) if direction == "maximize" else (best - mu - xi)
    z = improvement / sigma
    return improvement * _norm_cdf(z) + sigma * _norm_pdf(z)


# --------------------------------------------------------------------------
# Modes
# --------------------------------------------------------------------------

def _round_point(point: Point) -> Point:
    return {k: round(v, 6) for k, v in point.items()}


def run_design(spec: Dict[str, Any], factors, objective, constraints) -> Dict[str, Any]:
    k = len(factors)
    method = str(spec.get("method", "lhs")).lower()
    seed = int(spec.get("seed", 42))
    center = int(spec.get("center_points", 3))
    normalize_spec = spec.get("normalize_sum")
    warnings: List[str] = []
    extra: Dict[str, Any] = {}
    check_bounds = True

    if method == "full_factorial":
        coded_points = full_factorial(k)
        if spec.get("add_center_points"):
            coded_points += [[0.0] * k for _ in range(center)]
    elif method == "fractional_factorial":
        coded_points, extra = fractional_factorial(k, int(spec.get("fraction_p", 1)))
        if spec.get("add_center_points"):
            coded_points += [[0.0] * k for _ in range(center)]
    elif method == "lhs":
        n = int(spec.get("n", 16))
        coded_points = lhs_coded(n, k, seed)
    elif method == "ccd":
        alpha_spec = spec.get("alpha")
        alpha = 1.0 if alpha_spec == "face" else (
            float(alpha_spec) if alpha_spec is not None else None)
        coded_points, alpha_used = central_composite(k, center, alpha)
        extra = {"alpha": round(alpha_used, 6),
                 "factorial_points": 2 ** k, "axial_points": 2 * k,
                 "center_points": center}
        if alpha_used > 1.0:
            check_bounds = False  # axial points exceed factorial levels by design
            warnings.append(
                f"CCD axial points (alpha={alpha_used:.3f}) lie outside the "
                "stated low/high factorial levels by design; verify the "
                "equipment and safety limits before running them, or use "
                "alpha='face' for a face-centered design.")
    elif method == "box_behnken":
        coded_points = box_behnken(k, center)
        extra = {"center_points": center,
                 "formula": "2k(k-1) + center_points"}
    else:
        raise InputError("method must be full_factorial, fractional_factorial, "
                         "lhs, ccd or box_behnken")

    if normalize_spec:
        warnings.append(
            "normalize_sum rescales mixture factors to the target sum; this "
            "breaks exact LHS stratification / factorial orthogonality, so "
            "treat the result as a pragmatic mixture design (a simplex "
            "lattice/centroid design is the textbook alternative).")
    skip_bounds = set(normalize_spec["factors"]) if normalize_spec else set()

    kept, filtered = [], []
    for coded in coded_points:
        point = apply_normalize_sum(coded_to_real(coded, factors), normalize_spec)
        reasons = constraint_violations(point, constraints, factors,
                                        check_bounds=check_bounds,
                                        skip_bound_factors=skip_bounds)
        entry = {"coded": [round(c, 6) for c in coded],
                 "point": _round_point(point)}
        if reasons:
            entry["reasons"] = reasons
            filtered.append(entry)
        else:
            kept.append(entry)
    if not kept:
        raise InputError("all design points were filtered out by the constraints; "
                         "relax constraints or widen factor ranges")
    if filtered:
        warnings.append(
            f"{len(filtered)} of {len(coded_points)} points were removed by "
            "constraints; the remaining design may lose orthogonality/"
            "balance - consider re-centering ranges instead of filtering.")
    # Randomized run order (seeded) to guard against time trends.
    order = list(range(len(kept)))
    random.Random(seed + 1).shuffle(order)
    for run_idx, idx in enumerate(order, start=1):
        kept[idx]["run_order"] = run_idx
    kept.sort(key=lambda e: e["run_order"])
    return {"mode": "design", "method": method, "objective": objective,
            "factors": factors, "seed": seed, "design_info": extra,
            "n_generated": len(coded_points), "n_kept": len(kept),
            "n_filtered": len(filtered), "points": kept,
            "filtered_points": filtered, "warnings": warnings}


def _parse_data(spec: Dict[str, Any], factors) -> Tuple[List[Coded], List[float], List[Point]]:
    data = spec.get("data")
    if not isinstance(data, list) or not data:
        raise InputError("data must be a non-empty list of {x: {...}, y: number}")
    coded_data, y, points = [], [], []
    for i, row in enumerate(data):
        if not isinstance(row, dict) or "x" not in row or "y" not in row:
            raise InputError(f"data[{i}] must have x (object) and y (number)")
        point = {name: float(v) for name, v in row["x"].items()}
        coded_data.append(real_to_coded(point, factors))
        y.append(float(row["y"]))
        points.append(point)
    return coded_data, y, points


def run_analyze(spec, factors, objective, constraints) -> Dict[str, Any]:
    coded_data, y, points = _parse_data(spec, factors)
    names = [f["name"] for f in factors]
    fit = fit_response_surface(coded_data, y, names)
    optimum = optimize_quadratic(fit["coefficients"], factors, constraints,
                                 objective["direction"],
                                 spec.get("normalize_sum"))
    best_idx = (max if objective["direction"] == "maximize" else min)(
        range(len(y)), key=lambda i: y[i])
    warnings = []
    if fit["r2"] < 0.7:
        warnings.append(f"R^2={fit['r2']:.3f} is low: the quadratic surface "
                        "explains the data poorly; check outliers, transform "
                        "the response, or switch to GP recommend mode.")
    if optimum["on_boundary"]:
        warnings.append("predicted optimum sits on the boundary of the factor "
                        "ranges; the true optimum may lie outside - consider "
                        "a follow-up design shifted in that direction instead "
                        "of extrapolating.")
    return {"mode": "analyze", "objective": objective, "factors": factors,
            "n_data": len(y),
            "model": {"terms": fit["terms"],
                      "coefficients": [round(c, 6) for c in fit["coefficients"]],
                      "r2": round(fit["r2"], 6), "rmse": round(fit["rmse"], 6),
                      "note": "coefficients are in coded units (low=-1, high=+1)"},
            "best_observed": {"point": _round_point(points[best_idx]),
                              "y": y[best_idx]},
            "predicted_optimum": {
                "point": _round_point(optimum["point"]),
                "coded": [round(c, 6) for c in optimum["coded"]],
                "predicted_y": round(optimum["predicted"], 6),
                "on_boundary": optimum["on_boundary"]},
            "warnings": warnings}


def run_recommend(spec, factors, objective, constraints) -> Dict[str, Any]:
    coded_data, y, points = _parse_data(spec, factors)
    seed = int(spec.get("seed", 42))
    n_rec = int(spec.get("recommend_n", 3))
    pool_size = int(spec.get("candidate_pool", 4000))
    xi = float(spec.get("xi", 0.01))
    normalize_spec = spec.get("normalize_sum")
    gp = GaussianProcess(coded_data, y,
                         lengthscale=float(spec.get("lengthscale", 1.0)),
                         noise=float(spec.get("noise", 1e-6)))
    best = max(y) if objective["direction"] == "maximize" else min(y)
    skip_bounds = set(normalize_spec["factors"]) if normalize_spec else set()

    candidates = []
    n_filtered = 0
    for coded in lhs_coded(pool_size, len(factors), seed):
        point = apply_normalize_sum(coded_to_real(coded, factors), normalize_spec)
        if constraint_violations(point, constraints, factors,
                                 skip_bound_factors=skip_bounds):
            n_filtered += 1
            continue
        mu, sigma = gp.predict(coded)
        ei = expected_improvement(mu, sigma, best, objective["direction"], xi)
        candidates.append({"coded": coded, "point": point, "mu": mu,
                           "sigma": sigma, "ei": ei})
    if not candidates:
        raise InputError("no feasible candidate in the pool satisfies all "
                         "constraints; relax constraints or enlarge the pool")
    candidates.sort(key=lambda c: c["ei"], reverse=True)

    # Greedy batch selection with a minimum coded distance for diversity.
    min_dist = float(spec.get("min_batch_distance", 0.25))
    selected: List[Dict[str, Any]] = []
    for cand in candidates:
        if all(math.dist(cand["coded"], s["coded"]) >= min_dist
               for s in selected):
            selected.append(cand)
        if len(selected) >= n_rec:
            break
    if len(selected) < n_rec:  # relax diversity if pool is too concentrated
        for cand in candidates:
            if cand not in selected:
                selected.append(cand)
            if len(selected) >= n_rec:
                break

    recommendations = []
    for rank, cand in enumerate(selected, start=1):
        explore_ratio = cand["sigma"] / (abs(cand["mu"] - best) + cand["sigma"] + 1e-12)
        kind = ("exploration-leaning (high uncertainty)" if explore_ratio > 0.6
                else "exploitation-leaning (near predicted best)"
                if explore_ratio < 0.35 else "balanced explore/exploit")
        recommendations.append({
            "rank": rank, "point": _round_point(cand["point"]),
            "coded": [round(c, 6) for c in cand["coded"]],
            "predicted_mean": round(cand["mu"], 6),
            "predicted_std": round(cand["sigma"], 6),
            "expected_improvement": round(cand["ei"], 6),
            "character": kind})
    best_idx = (max if objective["direction"] == "maximize" else min)(
        range(len(y)), key=lambda i: y[i])
    return {"mode": "recommend", "objective": objective, "factors": factors,
            "n_data": len(y), "candidate_pool": pool_size,
            "n_candidates_filtered": n_filtered,
            "best_observed": {"point": _round_point(points[best_idx]),
                              "y": y[best_idx]},
            "recommendations": recommendations,
            "warnings": [
                "GP predictions are model estimates, not measurements; run "
                "the recommended points, append results to data, and repeat.",
                "Expected Improvement balances exploration (high sigma) and "
                "exploitation (high predicted mean); xi controls the "
                "exploration bonus."]}


# --------------------------------------------------------------------------
# Markdown rendering
# --------------------------------------------------------------------------

def _fmt_point(point: Point) -> str:
    return ", ".join(f"{k}={v:.6g}" for k, v in point.items())


def render_markdown(result: Dict[str, Any]) -> str:
    obj = result["objective"]
    lines = [f"# Experimental Parameter Optimization - {result['mode']}",
             "",
             f"Objective: {obj['direction']} **{obj['name']}**", ""]
    lines.append("## Factors")
    lines.append("| factor | low | high | unit |")
    lines.append("|---|---|---|---|")
    for f in result["factors"]:
        lines.append(f"| {f['name']} | {f['low']:.6g} | {f['high']:.6g} | {f['unit']} |")
    lines.append("")

    if result["mode"] == "design":
        lines += [f"## Design: {result['method']}",
                  f"Generated {result['n_generated']} points, kept "
                  f"{result['n_kept']}, filtered {result['n_filtered']} "
                  f"(seed={result['seed']}). Run in the given run_order "
                  "(randomized) to guard against time trends.", ""]
        if result["design_info"]:
            lines.append(f"Design info: `{json.dumps(result['design_info'], ensure_ascii=False)}`")
            lines.append("")
        names = [f["name"] for f in result["factors"]]
        lines.append("| run_order | " + " | ".join(names) + " |")
        lines.append("|---|" + "---|" * len(names))
        for p in result["points"]:
            lines.append(f"| {p['run_order']} | " +
                         " | ".join(f"{p['point'][n]:.6g}" for n in names) + " |")
        if result["filtered_points"]:
            lines += ["", "### Filtered out by constraints"]
            for p in result["filtered_points"]:
                lines.append(f"- {_fmt_point(p['point'])} - "
                             + "; ".join(p["reasons"]))
    elif result["mode"] == "analyze":
        m = result["model"]
        lines += ["## Quadratic response surface (coded units)",
                  f"Data points: {result['n_data']}, R^2 = {m['r2']:.4f}, "
                  f"RMSE = {m['rmse']:.6g}", "",
                  "| term | coefficient |", "|---|---|"]
        for term, coef in zip(m["terms"], m["coefficients"]):
            lines.append(f"| {term} | {coef:.6g} |")
        bo, po = result["best_observed"], result["predicted_optimum"]
        lines += ["",
                  f"Best observed: {_fmt_point(bo['point'])} -> "
                  f"{obj['name']} = {bo['y']:.6g}",
                  f"Predicted optimum: {_fmt_point(po['point'])} -> "
                  f"predicted {obj['name']} = {po['predicted_y']:.6g}"
                  + (" (on boundary)" if po["on_boundary"] else "")]
    else:  # recommend
        bo = result["best_observed"]
        lines += ["## Bayesian optimization recommendations (GP + EI)",
                  f"Observed points: {result['n_data']}; candidate pool "
                  f"{result['candidate_pool']} "
                  f"({result['n_candidates_filtered']} filtered by constraints).",
                  f"Best observed: {_fmt_point(bo['point'])} -> "
                  f"{obj['name']} = {bo['y']:.6g}", "",
                  "| rank | point | predicted mean | predicted std | EI | character |",
                  "|---|---|---|---|---|---|"]
        for r in result["recommendations"]:
            lines.append(
                f"| {r['rank']} | {_fmt_point(r['point'])} | "
                f"{r['predicted_mean']:.6g} | {r['predicted_std']:.6g} | "
                f"{r['expected_improvement']:.6g} | {r['character']} |")
    if result.get("warnings"):
        lines += ["", "## Warnings"]
        lines += [f"- {w}" for w in result["warnings"]]
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def run(spec: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(spec, dict):
        raise InputError("input JSON must be an object")
    mode = str(spec.get("mode", "")).lower()
    factors = parse_factors(spec.get("factors"))
    objective = parse_objective(spec.get("objective"))
    constraints = parse_constraints(spec.get("constraints"), factors)
    if spec.get("normalize_sum"):
        names = {f["name"] for f in factors}
        unknown = [x for x in spec["normalize_sum"].get("factors", [])
                   if x not in names]
        if unknown:
            raise InputError(f"normalize_sum: unknown factors {unknown}")
    if mode == "design":
        return run_design(spec, factors, objective, constraints)
    if mode == "analyze":
        return run_analyze(spec, factors, objective, constraints)
    if mode == "recommend":
        return run_recommend(spec, factors, objective, constraints)
    raise InputError("mode must be design, analyze or recommend")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Experimental parameter optimization (DOE + RSM + GP/EI)")
    parser.add_argument("--input", required=True, help="input JSON file")
    parser.add_argument("--format", choices=("json", "markdown", "both"),
                        default="both")
    parser.add_argument("--out-md", help="write Markdown report to this file")
    parser.add_argument("--out-json", help="write JSON result to this file")
    args = parser.parse_args(argv)
    try:
        with open(args.input, "r", encoding="utf-8") as fh:
            spec = json.load(fh)
        result = run(spec)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"error: cannot read input: {exc}", file=sys.stderr)
        return 2
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    markdown = render_markdown(result)
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    wrote = []
    if args.out_md:
        with open(args.out_md, "w", encoding="utf-8") as fh:
            fh.write(markdown)
        wrote.append(args.out_md)
    if args.out_json:
        with open(args.out_json, "w", encoding="utf-8") as fh:
            fh.write(payload + "\n")
        wrote.append(args.out_json)
    if wrote:
        print("wrote: " + ", ".join(wrote))
    else:
        if args.format in ("markdown", "both"):
            print(markdown)
        if args.format == "both":
            print("---JSON---")
        if args.format in ("json", "both"):
            print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
