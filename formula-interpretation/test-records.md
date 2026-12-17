# 测试与包体记录

执行日期为 2026-12-15。以下是当前包目录中的真实运行记录，全部离线完成。退出码 `0` 表示成功。

## 自动化测试

```bash
python3 -m unittest discover -s tests -v
```

关键输出来自 `unittest -v`。

```text
Ran 28 tests in 2.543s
OK
```

退出码为 `0`，通过 `28` 个测试。

## 三份示例及配套检查

以下逐条复跑了三个示例的所有文档命令，包括薛定谔能量的 eV 换算、贝叶斯互补后验及归一化检查、阿伦尼乌斯指数的独立量纲检查。命令和 JSON 摘录均来自真实进程输出。

### examples/01-schrodinger-equation.md，命令 1

```bash
python3 scripts/formula_check.py \
  --formula 'E*phi = -(hbar**2/(2*m))*d2phi + V*phi' \
  --lhs-dim 'M L^2 T^-2' \
  --rhs-expr '-(hbar**2/(2*m))*d2phi + V*phi' \
  --symbol-dims '{"hbar":"M L^2 T^-1","m":"M","d2phi":"L^-2","V":"M L^2 T^-2","phi":"dimensionless"}' \
  --expr 'pi**2*hbar**2/(2*m*L**2)' \
  --values '{"hbar":1.054571817e-34,"m":9.1093837015e-31,"L":1e-9}' \
  --format json
```

关键输出摘录

```json
{
  "dimensions": {
    "status": "pass",
    "lhs": "M L^2 T^-2",
    "rhs": "M L^2 T^-2",
    "expression": "-(hbar**2/(2*m))*d2phi + V*phi"
  },
  "numeric": {
    "status": "pass",
    "expression": "pi**2*hbar**2/(2*m*L**2)",
    "values": {
      "hbar": 1.054571817e-34,
      "m": 9.1093837015e-31,
      "L": 1e-09
    },
    "value": 6.024667394854711e-20
  },
  "brackets": {
    "status": "pass",
    "errors": []
  },
  "errors": []
}
```

退出码为 `0`。

### examples/01-schrodinger-equation.md，命令 2

```bash
python3 scripts/formula_check.py \
  --expr '(pi**2*hbar**2/(2*m*L**2))/joules_per_eV' \
  --values '{"hbar":1.054571817e-34,"m":9.1093837015e-31,"L":1e-9,"joules_per_eV":1.602176634e-19}' \
  --format json
```

关键输出摘录

```json
{
  "dimensions": {
    "status": "not_requested"
  },
  "numeric": {
    "status": "pass",
    "expression": "(pi**2*hbar**2/(2*m*L**2))/joules_per_eV",
    "values": {
      "hbar": 1.054571817e-34,
      "m": 9.1093837015e-31,
      "L": 1e-09,
      "joules_per_eV": 1.602176634e-19
    },
    "value": 0.3760301621559356
  },
  "brackets": {
    "status": "not_requested",
    "errors": []
  },
  "errors": []
}
```

退出码为 `0`。

### examples/02-bayes-theorem.md，命令 1

```bash
python3 scripts/formula_check.py \
  --formula 'q=s*p/(s*p+f*(1-p))' \
  --lhs-dim 'dimensionless' \
  --rhs-expr 's*p/(s*p+f*(1-p))' \
  --symbol-dims '{"p":"dimensionless","s":"dimensionless","f":"dimensionless"}' \
  --expr 's*p/(s*p+f*(1-p))' \
  --values '{"p":0.01,"s":0.95,"f":0.05}' \
  --format json
```

关键输出摘录

```json
{
  "dimensions": {
    "status": "pass",
    "lhs": "dimensionless",
    "rhs": "dimensionless",
    "expression": "s*p/(s*p+f*(1-p))"
  },
  "numeric": {
    "status": "pass",
    "expression": "s*p/(s*p+f*(1-p))",
    "values": {
      "p": 0.01,
      "s": 0.95,
      "f": 0.05
    },
    "value": 0.16101694915254236
  },
  "brackets": {
    "status": "pass",
    "errors": []
  },
  "errors": []
}
```

退出码为 `0`。

### examples/02-bayes-theorem.md，命令 2

```bash
python3 scripts/formula_check.py \
  --expr 'f*(1-p)/(s*p+f*(1-p))' \
  --values '{"p":0.01,"s":0.95,"f":0.05}' \
  --format json
```

关键输出摘录

```json
{
  "dimensions": {
    "status": "not_requested"
  },
  "numeric": {
    "status": "pass",
    "expression": "f*(1-p)/(s*p+f*(1-p))",
    "values": {
      "p": 0.01,
      "s": 0.95,
      "f": 0.05
    },
    "value": 0.8389830508474576
  },
  "brackets": {
    "status": "not_requested",
    "errors": []
  },
  "errors": []
}
```

退出码为 `0`。

### examples/02-bayes-theorem.md，命令 3

```bash
python3 scripts/formula_check.py \
  --expr 's*p/(s*p+f*(1-p)) + f*(1-p)/(s*p+f*(1-p))' \
  --values '{"p":0.01,"s":0.95,"f":0.05}' \
  --format json
```

关键输出摘录

```json
{
  "dimensions": {
    "status": "not_requested"
  },
  "numeric": {
    "status": "pass",
    "expression": "s*p/(s*p+f*(1-p)) + f*(1-p)/(s*p+f*(1-p))",
    "values": {
      "p": 0.01,
      "s": 0.95,
      "f": 0.05
    },
    "value": 1.0
  },
  "brackets": {
    "status": "not_requested",
    "errors": []
  },
  "errors": []
}
```

退出码为 `0`。

基于以上三个 CLI `numeric.value` 的独立断言摘录如下。

```json
{
  "posterior": 0.16101694915254236,
  "complement": 0.8389830508474576,
  "posterior_sum": 1.0,
  "posterior_in_0_1": true,
  "complement_in_0_1": true,
  "posterior_sum_is_1": true
}
```

### examples/03-arrhenius-equation.md，命令 1

```bash
python3 scripts/formula_check.py \
  --lhs-dim 'dimensionless' \
  --rhs-expr 'Ea/(R*T)' \
  --symbol-dims '{"Ea":"M L^2 T^-2","R":"M L^2 T^-2 Theta^-1","T":"Theta"}' \
  --format json
```

关键输出摘录

```json
{
  "dimensions": {
    "status": "pass",
    "lhs": "dimensionless",
    "rhs": "dimensionless",
    "expression": "Ea/(R*T)"
  },
  "numeric": {
    "status": "not_requested"
  },
  "brackets": {
    "status": "not_requested",
    "errors": []
  },
  "errors": []
}
```

退出码为 `0`。

### examples/03-arrhenius-equation.md，命令 2

```bash
python3 scripts/formula_check.py \
  --formula 'k=A*exp(-Ea/(R*T))' \
  --lhs-dim 'T^-1' \
  --rhs-expr 'A*exp(-Ea/(R*T))' \
  --symbol-dims '{"A":"T^-1","Ea":"M L^2 T^-2","R":"M L^2 T^-2 Theta^-1","T":"Theta"}' \
  --expr 'exp(Ea/R*(1/T1-1/T2))' \
  --values '{"Ea":50000,"R":8.314462618,"T1":300,"T2":320}' \
  --format json
```

关键输出摘录

```json
{
  "dimensions": {
    "status": "pass",
    "lhs": "T^-1",
    "rhs": "T^-1",
    "expression": "A*exp(-Ea/(R*T))"
  },
  "numeric": {
    "status": "pass",
    "expression": "exp(Ea/R*(1/T1-1/T2))",
    "values": {
      "Ea": 50000,
      "R": 8.314462618,
      "T1": 300,
      "T2": 320
    },
    "value": 3.5002592308793683
  },
  "brackets": {
    "status": "pass",
    "errors": []
  },
  "errors": []
}
```

退出码为 `0`。

## 失败输入验证

### 量纲不一致的表达式

```bash
python3 scripts/formula_check.py \
  --formula 'E=m*c' \
  --lhs-dim 'M L^2 T^-2' \
  --rhs-expr 'm*c' \
  --symbol-dims '{"m":"M","c":"L T^-1"}' \
  --format json
```

真实输出摘录

```json
{
  "dimensions": {
    "status": "fail",
    "lhs": "M L^2 T^-2",
    "rhs": "M L T^-1",
    "expression": "m*c"
  },
  "errors": [
    "两侧量纲不一致，左侧 M L^2 T^-2，右侧 M L T^-1"
  ]
}
```

标准错误输出为

```text
错误 — 两侧量纲不一致，左侧 M L^2 T^-2，右侧 M L T^-1
```

退出码为 `1`。

### 非法函数调用

```bash
python3 scripts/formula_check.py \
  --expr '__import__(1)' \
  --format json
```

真实输出摘录

```json
{
  "numeric": {
    "status": "error",
    "message": "不允许的函数调用，仅支持 exp/log/log10/sqrt/sin/cos/tan/abs"
  },
  "errors": [
    "不允许的函数调用，仅支持 exp/log/log10/sqrt/sin/cos/tan/abs"
  ]
}
```

标准错误输出为

```text
错误 — 不允许的函数调用，仅支持 exp/log/log10/sqrt/sin/cos/tan/abs
```

退出码为 `1`。

## 包体统计

统计日期为 2026-12-15。以下 `find` 统计当前目录内所有普通文件的字节数，递归时排除 `.git` 和所有 `__pycache__` 目录。统计包括本记录文件本身，不包含目录元数据。

```bash
find . -type d \( -name .git -o -name __pycache__ \) -prune -o -type f -printf '%s\n' | awk '{n+=$1} END {printf "%.0f\n", n}'
```

统计结果为 `90834` 字节（约 `0.0908` MB，按 1 MB = 1,000,000 字节），低于 1 MB。包内文件须为 UTF-8 纯文本。

## 2026-12-15 固定案例适配试跑（等价输入，非固定案例原文）
按出版商 MathML 案例形态构造 source-formulas.xml 等价输入试跑 `scripts/mathml_extract.py`：提取 1 条公式，source_id=eq-3，latex_like={E}_{k}=\frac{{p}^{2}}{2m}，结构计数含 mfrac/msub/msup；无公式文件返回空列表（缺失分支走 partial/insufficient_evidence，不反推不填 0）。
unittest：30/30 全过（新增 test_mathml_extract.py 2 项）。

## 2026-12-17 增强后回归记录

### 自动化测试

实际执行命令：

```bash
python3 -m unittest discover -s tests
```

真实输出：

```text
........................................
----------------------------------------------------------------------
Ran 41 tests in 1.337s

OK
```

退出码为 `0`，41/41 通过。相对先前 30 项记录，新增 4 项公式量纲/符号测试和 7 项 MathML 提取测试。

### 新 MathML 完整示例的提取 CLI

用临时 XML 文件实际调用 `python3 scripts/mathml_extract.py FILE.xml`，输入含 `disp-formula id="eq-kinetic-01"`、命名空间 MathML、`mrow/msub/mfrac/msup`。真实输出摘录：

```json
{
  "formula_count": 1,
  "source_id": "eq-kinetic-01",
  "latex_like": "{E}_{k}=\\frac{1}{2}m{v}^{2}",
  "structure_counts": {
    "math": 1,
    "mfrac": 1,
    "mi": 4,
    "mn": 3,
    "mo": 1,
    "mrow": 1,
    "msub": 1,
    "msup": 1
  },
  "warnings": []
}
```

命令退出码为 `0`。该输出同时核实外层来源 ID 继承、MathML 命名空间解析和嵌套结构保留。

### `examples/04-mathml-full-interpretation.md` 的脚本检查

实际运行其 `formula_check.py` 命令，输入自选值 `m=2 kg`、`v=3 m/s`。真实结果中 `dimensions.status=pass`，左右量纲均为 `M L^2 T^-2`；`numeric.status=pass`，`numeric.value=9.0`，退出码 `0`。该数值是示例验算，不是论文或固定案例数据。

### 更新后的阿伦尼乌斯量纲命令

将摩尔单位纳入 `Amount` 基量后，实际运行 `examples/03-arrhenius-equation.md` 中的完整命令。真实输出为 `dimensions.status=pass`、两侧 `T^-1`，`numeric.status=pass`、`numeric.value=3.5002592308793683`，退出码 `0`。

### 包体积

执行标准库递归文件统计，排除 `.git` 和 `__pycache__`，得到 `137109` 字节，约 `0.137 MB`（按 1 MB = 1,000,000 字节），低于 1 MB。

本节记录的是本地测试和自包含样例，不代表已对官方固定案例进行端到端评测或产生新的竞赛分数。
