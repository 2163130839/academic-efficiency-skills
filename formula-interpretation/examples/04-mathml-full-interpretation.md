# MathML 来源公式的完整八段解读

**自包含的演示材料，非官方论文或固定案例。** 数值输入是明确标注的自选验算值，便于复算 MathML 结构、来源定位和脚本检查流程。

以下代码块作为本示例的 `publisher-source.xml` 内容。

## 来源材料摘录

```xml
<article>
  <p id="model">在经典、非相对论模型中，质量保持不变，速度远小于光速。</p>
  <p id="definitions">E_k 表示平动动能，m 表示物体质量，v 表示其速度大小。</p>
  <disp-formula id="eq-kinetic-01">
    <math xmlns="http://www.w3.org/1998/Math/MathML" display="block">
      <mrow>
        <msub><mi>E</mi><mi>k</mi></msub>
        <mo>=</mo>
        <mfrac><mn>1</mn><mn>2</mn></mfrac>
        <mi>m</mi>
        <msup><mi>v</mi><mn>2</mn></msup>
      </mrow>
    </math>
  </disp-formula>
  <p id="momentum">本模型中的动量定义为 p=mv。</p>
</article>
```

提取器从 `disp-formula` 继承 `source_id=eq-kinetic-01`。表达式为
`{E}_{k}=\frac{1}{2}m{v}^{2}`，结构计数包含 `msub=1`、`mfrac=1`、`msup=1`。定义和适用条件分别位于 `publisher-source.xml#definitions`、`publisher-source.xml#model`，关系 `p=mv` 位于 `publisher-source.xml#momentum`。

### 1. 一句话含义

来源 `eq-kinetic-01` 表示在该经典非相对论模型中，质量为 `m`、速度大小为 `v` 的物体平动动能为 `E_k=0.5*m*v^2`。

### 2. 符号表（含单位）

| 符号 | 规范名 | 原文定义 | 定义位置 | 角色 | 单位 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `E_k` | `E_k` | 平动动能 | `publisher-source.xml#definitions` | 因变量 | J | 原文已定义 |
| `m` | `m` | 物体质量 | `publisher-source.xml#definitions` | 正参数 | kg | 原文已定义 |
| `v` | `v` | 速度大小 | `publisher-source.xml#definitions` | 自变量 | m·s⁻¹ | 原文已定义 |
| `1/2` | 常数 | 不适用，公式中的显式数值 | 公式 `eq-kinetic-01` | 无量纲系数 | dimensionless | 公式明确给出 |

公式中没有其余可变符号。此处公式上下文未给出物体身份、测量误差或具体观测值，因此这些信息均不补写。

### 3. 量纲检查

使用 SI 单位。左侧 `dim(E_k)=J=M L^2 T^-2`。右侧为
\[
\dim\!\left(\frac12mv^2\right)
=1\cdot M\cdot(LT^{-1})^2
=M L^2 T^{-2}
=\mathrm{J}.
\]

脚本实际检查 `0.5*m*v**2`，量纲表用 SI 单位 `kg`、`m s^-1` 输入。`dimensions.status=pass`，所以判定为**一致**。

```bash
python3 scripts/formula_check.py \
  --formula 'E_k=1/2*m*v**2' \
  --lhs-dim 'J' \
  --rhs-expr '0.5*m*v**2' \
  --symbol-dims '{"m":"kg","v":"m s^-1"}' \
  --format json
```

### 4. 逐项物理/统计含义

- `m` 是物体质量，`v^2` 表示速度大小的平方，因此速度增大时动能按平方增长。
- `1/2` 是无量纲比例系数，`m*v^2` 给出质量与速度平方的乘积。
- 原文适用条件是经典、非相对论且质量保持不变，来源为 `publisher-source.xml#model`。公式没有给出速度或质量的具体测量值。

### 5. 极限与特殊情形

- 固定 `m>0`，令 `v -> 0`，则 `E_k -> 0`。速度趋近静止时，模型给出的平动动能趋近零。
- 固定有限 `v`，令 `m -> 0+`，则 `E_k -> 0`。这是公式的数学极限，不能据此断言零静质量物体满足该经典模型。
- 固定 `m>0`，形式上令 `v -> infinity`，则该表达式发散；原文限定 `v << c`，所以此极限超出模型适用范围，不能解释为相对论性高速物体的物理预测。

### 6. 数值算例

来源摘录没有给出数值。以下是**自选验算值，非论文数据**：`m=2 kg`、`v=3 m/s`。代入计算表达式得到 `E_k=0.5*2*3^2 J`。脚本真实 JSON 报告 `numeric.status=pass`、`numeric.value=9.0`，所以该组验算值对应 `9.0 J`。

```bash
python3 scripts/formula_check.py \
  --formula 'E_k=1/2*m*v**2' \
  --lhs-dim 'J' \
  --rhs-expr '0.5*m*v**2' \
  --symbol-dims '{"m":"kg","v":"m s^-1"}' \
  --expr '0.5*m*v**2' \
  --values '{"m":2,"v":3}' \
  --format json
```

### 7. 常见误读

- 错误读法把 MathML 中的 `mfrac` 解释为整个 `m*v^2` 都在分母。正确读法是 `mfrac` 只包住数值 `1` 和 `2`，其后 `m` 与 `v^2` 在分数外相乘。检查动作是查看 `mfrac` 的两个直接子节点及其在 `mrow` 中的位置。
- 错误读法把 `E_k` 的 `k` 当作 `E` 的幂。正确读法是 `msub` 给出下标，表示动能符号中的标记。检查动作是核对 MathML 节点为 `msub` 而非 `msup`。
- 错误读法把平方只作用于 `m` 或把整个 `m*v` 一起平方。正确读法是 `msup` 的底数只有 `v`，指数为 `2`。检查动作是检查该 `msup` 节点的两个直接子节点。

### 8. 与相关公式关系

来源 `publisher-source.xml#momentum` 给出 `p=m*v`。在 `m != 0` 时将 `v=p/m` 代入，得
\[
E_k=\frac12m\left(\frac{p}{m}\right)^2=\frac{p^2}{2m}.
\]
该改写沿用相同的经典、非相对论前提，未引入新的论文数值。
