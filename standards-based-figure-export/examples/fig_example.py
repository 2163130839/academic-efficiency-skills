"""自造等价示例；不来源于期刊或题目附件。"""

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np

mpl.rcParams["savefig.bbox"] = "tight"
mpl.rcParams["pdf.fonttype"] = 3


def make_figure():
    voltage = np.linspace(0, 1, 101)
    first = 0.3 + 0.65 * (1 - np.exp(-3.2 * voltage))
    second = 0.24 + 0.61 * (1 - np.exp(-2.6 * voltage))
    figure, axes = plt.subplots(figsize=(6.4, 4.2))
    axes.plot(voltage, first, label="Sample A", linewidth=1.2, color="#00796b")
    axes.plot(voltage, second, label="Sample B", linewidth=1.2, color="#c05b17")
    axes.fill_between(voltage, first - 0.045, first + 0.045,
                      color="#00796b", alpha=0.2, linewidth=0)
    axes.set_xlabel("Potential (V)")
    axes.set_ylabel(r"Capacity (mAh g$^{-1}$)")
    axes.grid(linewidth=0.3, linestyle="--")
    axes.legend(loc="lower right")
    figure.tight_layout()
    return figure
