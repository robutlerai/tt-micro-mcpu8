# SPDX-FileCopyrightText: © 2026 Robutler
# SPDX-License-Identifier: Apache-2.0
#
# sta_path.py <reda-sta-ss-report.json> <out.png>: draws the worst setup path and the worst hold path that REDA's timing
# engine (reda-time) reported for MCPU8 DAC at the ss_100C_1v60 corner (10 ns clock, inputs 2 ns after the edge, routed
# parasitics with crosstalk). The report is the engine's own JSON (times in femtoseconds), saved from REDA's Timing step on
# the routed design; REDA shows the result as one line and draws no path, so this script draws it.
import json
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

rep = json.load(open(sys.argv[1]))
ns = lambda fs: fs / 1e6
su, ho = rep["worst"]["setup"], rep["worst"]["hold"]
lib = rep["libraries"][0]


def stages(path):
    """(cell instance, cell type, start, end) per cell: from the arrival at its input pin to the arrival at its output."""
    out = []
    for a, b in zip(path, path[1:]):
        ia, ib = a["pin"].split("/")[0], b["pin"].split("/")[0]
        if ia == ib and b["cell"]:
            out.append((ia, b["cell"].replace("sky130_fd_sc_hd__", ""), ns(a["arrival"]), ns(b["arrival"])))
    return out


fig, (ax, bx) = plt.subplots(2, 1, figsize=(13, 6.4), gridspec_kw={"height_ratios": [3.2, 1]})
st = stages(su["path"])
for i, (inst, cell, t0, t1) in enumerate(st):
    y = len(st) - i
    ax.barh(y, t1 - t0, left=t0, height=0.6, color="#2b5797" if i % 2 == 0 else "#5b8fd6")
    ax.text(t1 + 0.05, y, f"{inst} {cell}  {(t1 - t0) * 1000:.0f} ps", va="center", fontsize=8.5)
ax.axvline(ns(su["path"][0]["arrival"]), color="#888", ls="--", lw=1)
ax.text(ns(su["path"][0]["arrival"]) + 0.03, len(st) + 0.9, "ui_in[0] changes 2 ns after the edge", fontsize=8.5, color="#555")
ax.axvline(ns(su["arrival"]), color="#b5651d", lw=1.4)
ax.axvline(ns(su["required"]), color="#2e7d32", lw=1.4)
ax.annotate("", xy=(ns(su["required"]), 2.2), xytext=(ns(su["arrival"]), 2.2), arrowprops=dict(arrowstyle="<->", lw=1))
ax.text((ns(su["arrival"]) + ns(su["required"])) / 2, 2.45, f"setup slack +{ns(su['slack']):.3f} ns", ha="center", fontsize=9.5)
ax.text(ns(su["arrival"]) + 0.05, len(st) + 0.9, f"arrives {ns(su['arrival']):.3f} ns", fontsize=8.5, color="#b5651d")
ax.text(ns(su["required"]) - 0.05, len(st) + 0.9, f"required {ns(su['required']):.3f} ns", fontsize=8.5, color="#2e7d32", ha="right")
ax.set_xlim(0, 10); ax.set_ylim(0.3, len(st) + 1.5); ax.set_yticks([])
ax.set_title(f"Worst setup path: ui_in[0] to {su['endpoint']} (the D input of accumulator[7]), {len(st)} cells, {lib}", fontsize=10.5, loc="left")
for s in ("top", "right", "left"):
    ax.spines[s].set_visible(False)
sh = stages(ho["path"])
cq = [s for s in sh if s[1].startswith("dfxtp")][0]
bx.barh(1, cq[3] - cq[2], left=cq[2], height=0.5, color="#b5651d")
bx.text(cq[3] + 0.05, 1, f"{cq[0]} {cq[1]} clock to Q {(cq[3] - cq[2]) * 1000:.0f} ps, then {ho['path'][-1]['delay']} fs of wire to {ho['endpoint']}", va="center", fontsize=8.5)
bx.text(0.02, 1.55, f"Worst hold path: the DAC's output flop {cq[0]} to {ho['endpoint']}, hold slack +{ns(ho['slack']):.3f} ns", fontsize=10.5)
bx.set_xlim(0, 10); bx.set_ylim(0.4, 1.9); bx.set_yticks([]); bx.set_xlabel("ns after the clock edge (10 ns clock)")
for s in ("top", "right", "left"):
    bx.spines[s].set_visible(False)
fig.tight_layout()
fig.savefig(sys.argv[2], dpi=170)
