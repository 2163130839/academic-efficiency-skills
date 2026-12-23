# 测试与包体记录

执行日期为 2026-12-23。以下是当前包目录中的真实运行记录，全部离线完成。退出码 `0` 表示成功。

## 自动化测试

```bash
python3 -m unittest discover -s challenge-skills/formula-interpretation/tests -v
```

关键输出来自 `unittest -v`。

```text
Ran 44 tests
OK
```

退出码为 `0`，通过 `44` 个测试；新增报告值对账的 match/mismatch/零值/非法参数覆盖，以及中心差分偏导、弹性、缺失变量和 `f=0` 覆盖。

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

统计日期为 2026-12-23。以下 `find` 统计当前目录内所有普通文件的字节数，递归时排除 `.git` 和所有 `__pycache__` 目录。统计包括本记录文件本身，不包含目录元数据。

```bash
find . -type d \( -name .git -o -name __pycache__ \) -prune -o -type f -printf '%s\n' | awk '{n+=$1} END {printf "%.0f\n", n}'
```

统计结果为 `134396` 字节（约 `0.1344` MB，按 1 MB = 1,000,000 字节），低于 1 MB。包内文件须为 UTF-8 纯文本。

## 2026-12-22 固定案例 MathML 适配试跑（等价输入，非固定案例原文）
按出版商 MathML 案例形态构造 source-formulas.xml 等价输入试跑 `scripts/mathml_extract.py`：提取分式、上下标、希腊字母和矩阵，记录 source_id、symbols、warnings，并对两个文件的同源公式标记 duplicate_of、汇总 total/unique；无公式文件返回空列表（缺失分支走 partial/insufficient_evidence，不反推不填 0）。
unittest：44/44 全过（新增对账与敏感度 CLI 回归 6 项，`test_mathml_extract.py` 8 项）。
