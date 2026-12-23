"""公式检查器的行为测试与三个自造案例的黄金数值回归。"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import subprocess
import sys
import unittest
from fractions import Fraction

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from formula_check import (
    FormulaError,
    UnknownSymbolError,
    check_brackets,
    check_dimensions,
    dimension_of_expression,
    extract_symbols,
    format_dimension,
    parse_dimension,
    safe_eval,
)

class SymbolTests(unittest.TestCase):
    """验证希腊字母、下标、标识符与结构命令的边界。"""

    def test_greek_and_subscripts(self) -> None:
        formula = r"\psi_0 + \alpha x_{max} + \hbar + \psi_0 + x_max"
        self.assertEqual(extract_symbols(formula), ["psi_0", "alpha", "x_max", "hbar"])

    def test_structure_commands_and_labels(self) -> None:
        formula = r"\left[\frac{x}{y}+\sqrt{z}+\partial f+\int g+\sum a_i+\exp(t)+\log(u)\right]"
        self.assertEqual(extract_symbols(formula), ["x", "y", "z", "f", "g", "a_i", "t", "u"])
        self.assertEqual(extract_symbols(r"x+\text{sample label}+\operatorname{sin}(y)"), ["x", "y"])

    def test_plain_identifiers_constants_and_scientific_notation(self) -> None:
        self.assertEqual(extract_symbols("E = 1e-3 * mass * v**2 + pi + e"), ["E", "mass", "v"])

    def test_unicode_and_unknown_commands(self) -> None:
        self.assertEqual(extract_symbols(r"ψ_0 + α + \custom{z}"), ["psi_0", "alpha", "custom", "z"])

    def test_complex_subscript_stays_explicit(self) -> None:
        self.assertEqual(extract_symbols(r"x_{i+1} + x_{\mathrm{max}}"), ["x_{i+1}", "x_max"])


class BracketTests(unittest.TestCase):
    """错误包含类型和字符位置，支持不可见 LaTeX 定界符。"""

    def test_balanced(self) -> None:
        for formula in ("({x}+[y])", r"\left[\frac{x}{y}\right]", r"\left. x \right|",
                        r"\left\langle x \right\rangle", r"\{x\}"):
            with self.subTest(formula=formula):
                self.assertEqual(check_brackets(formula)["status"], "pass")

    def test_mismatch_and_position(self) -> None:
        result = check_brackets("(x]")
        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["errors"][0]["type"], "mismatched_closing")
        self.assertEqual(result["errors"][0]["position"], 3)

    def test_unclosed_and_unexpected(self) -> None:
        self.assertEqual(check_brackets("(x")["errors"][0]["position"], 1)
        self.assertEqual(check_brackets("x)")["errors"][0]["type"], "unexpected_closing")

    def test_left_right_errors(self) -> None:
        for formula in (r"\left(x", r"x\right)", r"\left[x\right)", r"\left x", r"\left({x\right)}"):
            with self.subTest(formula=formula):
                self.assertEqual(check_brackets(formula)["status"], "fail")
        self.assertEqual(check_brackets(r"\left(x")["errors"][0]["type"], "unclosed_left")


class DimensionTests(unittest.TestCase):
    """精确量纲代数覆盖分数幂、加减、函数与未知符号。"""

    def test_parse_spaces_and_multiplication(self) -> None:
        expected = {"M": Fraction(1), "L": Fraction(2), "T": Fraction(-2)}
        self.assertEqual(parse_dimension("M L^2 T^-2"), expected)
        self.assertEqual(parse_dimension("M*L^2*T^-2"), expected)
        self.assertEqual(parse_dimension("M * L^2 * T^-2"), expected)

    def test_fraction_temperature_and_cancellation(self) -> None:
        self.assertEqual(parse_dimension("L^1/2"), parse_dimension("L^(1/2)"))
        self.assertEqual(parse_dimension("Θ theta^-1 Theta^2"), {"Theta": Fraction(2)})
        self.assertEqual(parse_dimension("L L^-1"), {})
        self.assertEqual(parse_dimension("1"), parse_dimension("dimensionless"))
        self.assertEqual(format_dimension(parse_dimension("T^-1 L^1/2")), "L^1/2 T^-1")

    def test_reject_bad_dimension(self) -> None:
        for text in ("", "kg", "M**L", "L^1/0", "L^0.5", "ML", "T*", "N", "L^^2"):
            with self.subTest(text=text), self.assertRaises(FormulaError):
                parse_dimension(text)

    def test_energy_pass_and_fail(self) -> None:
        dimensions = {"m": "M", "c": "L T^-1"}
        self.assertEqual(check_dimensions("M L^2 T^-2", "m*c**2", dimensions)["status"], "pass")
        failure = check_dimensions("M L^2 T^-2", "m*c", dimensions)
        self.assertEqual(failure["status"], "fail")
        self.assertEqual(failure["rhs"], "M L T^-1")

    def test_kinetic_energy_and_addition(self) -> None:
        dimensions = {"m": "M", "v": "L T^-1", "E": "M L^2 T^-2"}
        self.assertEqual(check_dimensions("M L^2 T^-2", "0.5*m*v**2 + E", dimensions)["status"], "pass")
        with self.assertRaisesRegex(FormulaError, "量纲不一致"):
            dimension_of_expression("m+v", dimensions)
        with self.assertRaisesRegex(FormulaError, "量纲不一致"):
            dimension_of_expression("m-v", dimensions)

    def test_fractional_power_and_functions(self) -> None:
        self.assertEqual(dimension_of_expression("x**(1/2)", {"x": "L"}), {"L": Fraction(1, 2)})
        self.assertEqual(dimension_of_expression("sqrt(x)", {"x": "L^2"}), {"L": Fraction(1)})
        self.assertEqual(dimension_of_expression("abs(x)", {"x": "M"}), {"M": Fraction(1)})
        self.assertEqual(dimension_of_expression("exp(E/(k_B*T))", {
            "E": "M L^2 T^-2", "k_B": "M L^2 T^-2 Theta^-1", "T": "Theta"}), {})
        with self.assertRaisesRegex(FormulaError, "参数须为 dimensionless"):
            dimension_of_expression("exp(x)", {"x": "L"})

    def test_unknowns_are_listed(self) -> None:
        with self.assertRaises(UnknownSymbolError) as caught:
            dimension_of_expression("a*b+c", {"c": "L"})
        self.assertEqual(caught.exception.unknown, ["a", "b"])

    def test_variable_exponents_and_constants(self) -> None:
        self.assertEqual(dimension_of_expression("p**n + pi/e", {"p": "1", "n": "1"}), {})
        with self.assertRaises(FormulaError):
            dimension_of_expression("x**n", {"x": "L", "n": "1"})
        with self.assertRaises(FormulaError):
            dimension_of_expression("x**n", {"x": "L", "n": "T"})
        with self.assertRaises(FormulaError):
            dimension_of_expression("pi", {"pi": "L"})


class NumericalTests(unittest.TestCase):
    """三个黄金用例绑定文档的输入、数值与概率不变量。"""

    def test_bayes_golden(self) -> None:
        values = {"p": 0.01, "s": 0.95, "f": 0.05}
        posterior = safe_eval("s*p/(s*p+f*(1-p))", values)
        self.assertAlmostEqual(posterior, 0.16101694915254236, places=14)
        self.assertTrue(0 <= posterior <= 1)
        self.assertAlmostEqual(safe_eval("s*p+f*(1-p)", values), 0.059, places=14)
        self.assertAlmostEqual(safe_eval("s*p/(s*p+f*(1-p)) + f*(1-p)/(s*p+f*(1-p))", values), 1.0)

    def test_arrhenius_golden(self) -> None:
        values = {"Ea": 50000, "R": 8.314462618, "T1": 300, "T2": 320}
        ratio = safe_eval("exp(Ea/R*(1/T1-1/T2))", values)
        independent_ratio = math.exp(-50000 / (8.314462618 * 320)) / math.exp(-50000 / (8.314462618 * 300))
        self.assertAlmostEqual(ratio, independent_ratio, places=12)
        self.assertGreater(ratio, 1)

    def test_schrodinger_golden(self) -> None:
        values = {"hbar": 1.054571817e-34, "m": 9.1093837015e-31, "L": 1e-9}
        energy = safe_eval("pi**2*hbar**2/(2*m*L**2)", values)
        independent_energy = (2 * math.pi * values["hbar"]) ** 2 / (8 * values["m"] * values["L"] ** 2)
        self.assertAlmostEqual(energy / independent_energy, 1.0, places=14)
        self.assertGreater(energy, 0)

    def test_arithmetic_functions_and_constants(self) -> None:
        self.assertEqual(safe_eval("0.5*m*v**2", {"m": 2, "v": 3}), 9)
        self.assertEqual(safe_eval("-(+x) % 4", {"x": 3}), 1)
        for expression, expected in (("log(e)", 1), ("log(8,2)", 3), ("log10(100)", 2),
                                     ("sqrt(9)", 3), ("abs(-2)", 2), ("sin(pi/2)", 1),
                                     ("cos(0)+tan(0)", 1)):
            with self.subTest(expression=expression):
                self.assertAlmostEqual(safe_eval(expression), expected)

    def test_reject_unsafe_nodes(self) -> None:
        for expression in ("__import__('os')", "x.real", "x[0]", "'text'", "[1,2]",
                           "(lambda: 1)()", "open(1)", "1 < 2", "True", "sqrt(x=4)"):
            with self.subTest(expression=expression), self.assertRaises(FormulaError):
                safe_eval(expression, {"x": 1})

    def test_unknowns_division_syntax_and_domain(self) -> None:
        with self.assertRaises(UnknownSymbolError) as caught:
            safe_eval("a+b", {})
        self.assertEqual(caught.exception.unknown, ["a", "b"])
        for expression in ("1/0", "1%0", "0**-1", "x+", "sqrt(-1)", "(-1)**0.5", "exp(1000)"):
            with self.subTest(expression=expression), self.assertRaises(FormulaError):
                safe_eval(expression, {"x": 1})

    def test_reject_bad_values_and_resource_excess(self) -> None:
        for values in ({"x": True}, {"x": "1"}, {"x": math.inf}, {"e": 2}):
            with self.subTest(values=values), self.assertRaises(FormulaError):
                safe_eval("x", values)
        with self.assertRaises(FormulaError):
            safe_eval("9**9**9")
        with self.assertRaises(FormulaError):
            safe_eval("1+" * 300 + "1")


class CLITests(unittest.TestCase):
    """CLI 的退出码、stderr 与结构化输出约定。"""

    def run_cli(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([sys.executable, "scripts/formula_check.py", *arguments],
                              cwd=ROOT, env=environment, text=True, capture_output=True, check=False)

    def test_json_output(self) -> None:
        result = self.run_cli("--formula", "E=m*c**2", "--lhs-dim", "M L^2 T^-2",
                              "--rhs-expr", "m*c**2", "--symbol-dims", '{"m":"M","c":"L T^-1"}',
                              "--expr", "m*c**2", "--values", '{"m":2,"c":3}', "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["symbols"], ["E", "m", "c"])
        self.assertEqual(report["dimensions"]["status"], "pass")
        self.assertEqual(report["numeric"]["value"], 18)
        self.assertEqual(result.stderr, "")

    def test_failure_retains_json_and_stderr(self) -> None:
        result = self.run_cli("--lhs-dim", "M L^2 T^-2", "--rhs-expr", "m*c",
                              "--symbol-dims", '{"m":"M","c":"L T^-1"}', "--format", "json")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("量纲不一致", result.stderr)
        self.assertEqual(json.loads(result.stdout)["dimensions"]["status"], "fail")

    def test_unknowns_and_invalid_json(self) -> None:
        result = self.run_cli("--expr", "x+y", "--format", "json")
        self.assertEqual(json.loads(result.stdout)["numeric"]["unknown"], ["x", "y"])
        self.assertNotEqual(result.returncode, 0)
        for values in ("[]", "{", '{"x":NaN}', '{"x":1,"x":2}', '{"x":1e999}'):
            with self.subTest(values=values):
                result = self.run_cli("--expr", "x", "--values", values, "--format", "json")
                self.assertNotEqual(result.returncode, 0)
                self.assertTrue(result.stderr.strip())

    def test_reconciliation_match(self) -> None:
        result = self.run_cli("--expr", "2*x", "--values", '{"x":2}',
                              "--reported", "4", "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        reconciliation = json.loads(result.stdout)["numeric"]["reconciliation"]
        self.assertEqual(reconciliation["reported"], 4)
        self.assertEqual(reconciliation["computed"], 4)
        self.assertEqual(reconciliation["abs_error"], 0)
        self.assertEqual(reconciliation["rel_error"], 0)
        self.assertEqual(reconciliation["verdict"], "match")
        self.assertEqual(reconciliation["tolerance"], 0.01)
        markdown = self.run_cli("--expr", "2*x", "--values", '{"x":2}',
                                "--reported", "4", "--format", "markdown")
        self.assertEqual(markdown.returncode, 0, markdown.stderr)
        self.assertIn("对账：", markdown.stdout)
        self.assertIn('"verdict": "match"', markdown.stdout)

    def test_reconciliation_mismatch(self) -> None:
        result = self.run_cli("--expr", "2*x", "--values", '{"x":2}',
                              "--reported", "5", "--tolerance", "0.01", "--format", "json")
        self.assertNotEqual(result.returncode, 0)
        report = json.loads(result.stdout)
        self.assertEqual(report["numeric"]["reconciliation"]["verdict"], "mismatch")
        self.assertIn("报告值与计算值不匹配", report["errors"])

    def test_reconciliation_reported_zero_and_invalid_inputs(self) -> None:
        result = self.run_cli("--expr", "0", "--values", "{}", "--reported", "0",
                              "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        reconciliation = json.loads(result.stdout)["numeric"]["reconciliation"]
        self.assertIsNone(reconciliation["rel_error"])
        self.assertEqual(reconciliation["verdict"], "match")
        self.assertIn("reported 为 0", reconciliation["rel_error_note"])
        for option, value in (("--tolerance", "-0.1"), ("--tolerance", "nan"),
                              ("--reported", "nan")):
            with self.subTest(option=option):
                result = self.run_cli("--expr", "1", "--values", "{}", option, value,
                                      "--format", "json")
                self.assertNotEqual(result.returncode, 0)
                report = json.loads(result.stdout)
                self.assertTrue(report["errors"])

    def test_sensitivity_known_function(self) -> None:
        result = self.run_cli("--expr", "0.5*m*v**2", "--values", '{"m":2,"v":3}',
                              "--sensitivity", "v", "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        sensitivity = json.loads(result.stdout)["sensitivity"]
        self.assertEqual(sensitivity["method"], "central_difference")
        self.assertEqual(sensitivity["method_description"], "(f(x+h)-f(x-h))/(2h)")
        self.assertEqual(sensitivity["step"], {"relative": 1e-6, "zero_absolute": 1e-6})
        self.assertEqual(sensitivity["relative_step"], 1e-6)
        self.assertEqual(sensitivity["zero_absolute_step"], 1e-6)
        variable = sensitivity["variables"]["v"]
        self.assertEqual(variable["status"], "pass")
        self.assertAlmostEqual(variable["derivative"], 6, places=8)
        self.assertAlmostEqual(variable["elasticity"], 2, places=8)
        self.assertEqual(variable["step"], 3e-6)

    def test_sensitivity_missing_variable(self) -> None:
        result = self.run_cli("--expr", "x**2", "--values", '{"x":2}',
                              "--sensitivity", "x,missing", "--format", "json")
        self.assertNotEqual(result.returncode, 0)
        variable = json.loads(result.stdout)["sensitivity"]["variables"]["missing"]
        self.assertEqual(variable["status"], "error")
        self.assertIn("不在 values 中", variable["message"])
        result = self.run_cli("--expr", "sqrt(x)", "--values", '{"x":-1}',
                              "--sensitivity", "x", "--format", "json")
        self.assertNotEqual(result.returncode, 0)
        variable = json.loads(result.stdout)["sensitivity"]["variables"]["x"]
        self.assertEqual(variable["status"], "error")
        self.assertIn("数值域错误", variable["message"])

    def test_sensitivity_zero_output_elasticity_is_null(self) -> None:
        result = self.run_cli("--expr", "x-x", "--values", '{"x":2}',
                              "--sensitivity", "x", "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        variable = json.loads(result.stdout)["sensitivity"]["variables"]["x"]
        self.assertEqual(variable["status"], "pass")
        self.assertIsNone(variable["elasticity"])
        self.assertIn("f=0", variable["elasticity_note"])

    def test_help_defaults_and_missing_arguments(self) -> None:
        self.assertEqual(self.run_cli("--help").returncode, 0)
        result = self.run_cli("--expr", "2+3")
        self.assertEqual(result.returncode, 0)
        self.assertIn("## JSON", result.stdout)
        for arguments in ((), ("--lhs-dim", "M"), ("--values", "{}"), ("--formula", "")):
            with self.subTest(arguments=arguments):
                result = self.run_cli(*arguments)
                self.assertNotEqual(result.returncode, 0)
                self.assertTrue(result.stderr.strip())


if __name__ == "__main__":
    unittest.main()
