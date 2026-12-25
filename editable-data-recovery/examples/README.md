# 自造示例

本目录只有自造线图的 `example-meta.json`，不含任何真实实验数据或图片二进制。测试用标准库自行编码 PNG，在临时目录画白底、黑轴框、红色 y=2x 折线，以及另一场景的两根蓝色竖棒；还验证线性/对数像素标定、缺范围比例、自动系列、彩色元数据和图像后备路径。**51 项测试通过**，测试目录随运行结束自动清理。

先从仓库根目录切换到包目录，再用包根入口运行：

```bash
cd challenge-skills/editable-data-recovery
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
cd ../..
```

如需保留一份可打开的自造线图及重绘结果，仍在仓库根目录执行下列代码。它复用测试的 PNG 编码器，图片和产物写入新的系统临时目录，不写入 Skill 包：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path("challenge-skills/editable-data-recovery").resolve()
helpers = runpy.run_path(str(root / "tests/test_digitize.py"))
work = Path(tempfile.mkdtemp(prefix="editable-data-recovery-example-"))
image = work / "synthetic.png"
helpers["write_png"](image, helpers["synthetic_line"]())
subprocess.run([
    sys.executable, str(root / "digitize.py"), str(image),
    str(root / "examples/example-meta.json"), str(work / "output")
], check=True)
print("自造图片与输出目录：", work)
PY
```

输出 `data.csv`、`figure.svg`、`digitize-report.json`。CSV 是像素估读而非原始记录；SVG 可用浏览器查看、矢量编辑器编辑文字和折线。替换自己的图片时必须重填像素框、轴范围和系列颜色，不能沿用自造示例坐标。平台的 `result.json` 由执行 Skill 的代理根据当次 case 契约另行生成。
