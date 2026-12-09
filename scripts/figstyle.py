"""Shared matplotlib style for the figures in results/figures.

Colors are a validated categorical palette, assigned in a fixed order and kept
with the entity (the graph implementation is always blue, the flat/tree
alternative always orange). Three of the slots fall below 3:1 contrast on white,
so every figure also carries a legend or direct labels, and every number in a
figure is also written to a CSV in results/.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
GRAY = "#a0a0a0"
INK, INK_2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"

RELATION_COLORS = {"finetune": BLUE, "quantized": ORANGE, "adapter": AQUA, "merge": YELLOW, "unspecified": GRAY}


def apply() -> None:
    plt.rcParams.update({
        "figure.dpi": 110, "savefig.dpi": 160, "savefig.bbox": "tight",
        "font.family": "DejaVu Sans", "font.size": 10,
        "axes.edgecolor": AXIS, "axes.labelcolor": INK_2, "axes.titlecolor": INK,
        "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlelocation": "left",
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
        "xtick.color": INK_2, "ytick.color": INK_2, "legend.frameon": False,
        "text.color": INK, "lines.linewidth": 2,
    })


def subtitle(ax, text: str) -> None:
    """A secondary-ink line under the title."""
    ax.text(0, 1.01, text, transform=ax.transAxes, color=INK_2, fontsize=9, va="bottom")
