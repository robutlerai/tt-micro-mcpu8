# SPDX-FileCopyrightText: © 2026 Robutler
# SPDX-License-Identifier: Apache-2.0
#
# waves.py <rtl.vcd> <gl.vcd> <out dir>: draws the waveform figures in docs/images from the VCDs of the cocotb tests.
#
# The VCDs come from one run of four tests, in this order, on the RTL and on the gate-level netlist (GATES=yes):
# test_reset_state, test_dac_alternates_at_half, test_dac_ramp, test_host_melody_short, with Icarus writing VCD
# (tb.v's $dumpfile; cocotb's runner with waves on and vvp's -vcd instead of -fst). Each test starts with a reset, so
# the rising edges of rst_n split the dump into the four tests. The first three tests clock the tile at 10 MHz
# (a 100 ns period); test_host_melody_short runs host/mcpu8dac_host.py, which paces the clock at 400 kHz.
#
# Besides the figures it prints checks: for each window, whether uo_out sampled once a clock is the same in the RTL
# and the gate-level dump, and the melody's half periods and gap as measured in the dump.
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

SIGS = ["clk", "rst_n", "ui_in", "uo_out", "ph", "hi", "pc", "adreg", "accumulator", "dac"]


def read_vcd(path):
    """{name: [(time_ps, value)]} for tb's ports and user_project's registers; GL bit wires are joined into vectors."""
    ids, bits, scope = {}, {}, []
    with open(path) as f:
        for line in f:
            w = line.split()
            if not w:
                continue
            if w[0] == "$scope":
                scope.append(w[2])
            elif w[0] == "$upscope":
                scope.pop()
            elif w[0] == "$var":
                code, name = w[3], w[4].lstrip("\\")
                base, idx = (name.split("[")[0], int(name.split("[")[1][:-1])) if "[" in name and len(w) == 6 else (name, None)
                where = ".".join(scope)
                if where == "tb" and base in ("clk", "rst_n", "ui_in", "uo_out") or where == "tb.user_project" and base in SIGS:
                    if where == "tb.user_project" and base in ("clk", "rst_n", "ui_in", "uo_out"):
                        continue
                    ids.setdefault(code, []).append((base, idx))
            elif w[0] == "$enddefinitions":
                break
        t, cur, out = 0, {}, {}
        for line in f:
            c = line[0]
            if c == "#":
                t = int(line[1:])
                continue
            if c == "b":
                val, code = line[1:].split()
            elif c in "01xz":
                val, code = c, line[1:].strip()
            else:
                continue
            for base, idx in ids.get(code, ()):
                v = int(val, 2) if set(val) <= {"0", "1"} else None
                if idx is None:
                    nv = v
                else:
                    old = cur.get(base) or 0
                    nv = None if v is None else (old & ~(1 << idx)) | (v << idx)
                if cur.get(base, -1) != nv or base not in cur:
                    cur[base] = nv
                    tr = out.setdefault(base, [])
                    if tr and tr[-1][0] == t:  # several bits of a vector at one time: one change
                        tr.pop()
                    if not tr or tr[-1][1] != nv:
                        tr.append((t, nv))
    return out


def at(trace, t):
    """The value of a trace at time t (the last change at or before t)."""
    lo, hi = 0, len(trace) - 1
    if trace[0][0] > t:
        return None
    while lo < hi:
        m = (lo + hi + 1) // 2
        if trace[m][0] <= t:
            lo = m
        else:
            hi = m - 1
    return trace[lo][1]


def rises(trace):
    return [t for (t, v), (_, p) in zip(trace[1:], trace) if v == 1 and p == 0]


def per_clock(d, t0, t1, delay):
    """uo_out sampled `delay` ps after each rising clock edge in [t0, t1)."""
    return [at(d["uo_out"], t + delay) for t in rises(d["clk"]) if t0 <= t < t1]


def lane_bit(ax, y, trace, t0, t1, scale, color="k"):
    xs, ys = [], []
    v = at(trace, t0) or 0
    xs.append(t0); ys.append(v)
    for t, nv in trace:
        if t0 < t < t1:
            xs += [t, t]; ys += [v, nv or 0]; v = nv or 0
    xs.append(t1); ys.append(v)
    ax.plot((np.array(xs) - t0) / scale, y + 0.7 * np.array(ys), color=color, lw=1)


def lane_bus(ax, y, trace, t0, t1, scale, fmt, minw=0.0):
    edges = [t0] + [t for t, _ in trace if t0 < t < t1] + [t1]
    for a, b in zip(edges, edges[1:]):
        xa, xb = (a - t0) / scale, (b - t0) / scale
        ax.plot([xa, xb], [y, y], color="k", lw=0.8)
        ax.plot([xa, xb], [y + 0.7, y + 0.7], color="k", lw=0.8)
        ax.plot([xa, xa], [y, y + 0.7], color="k", lw=0.8)
        v = at(trace, a)
        if xb - xa >= minw:
            ax.text((xa + xb) / 2, y + 0.35, "x" if v is None else fmt(v), ha="center", va="center", fontsize=7.5)


def phase_trace(d):
    """'A', 'D' or 'S' (address, data, store) from ph and hi."""
    ts = sorted({t for t, _ in d["ph"]} | {t for t, _ in d["hi"]})
    out, last = [], None
    for t in ts:
        ph, hi = at(d["ph"], t), at(d["hi"], t)
        v = None if ph is None or hi is None else (0 if not ph else 2 if hi else 1)
        if v != last:
            out.append((t, v)); last = v
    return out


def steps_figure(d, t0, t1, title, path):
    """The first steps after reset: ports and registers, one lane each, time in clocks of 100 ns."""
    scale = 100_000  # ps per clock
    lanes = [("clk", "bit", d["clk"], None), ("rst_n", "bit", d["rst_n"], None),
             ("ui_in (host)", "bus", d["ui_in"], lambda v: f"{v:02X}"),
             ("phase", "bus", phase_trace(d), lambda v: "ADS"[v]),
             ("uo_out[6:0]", "bus", [(t, None if v is None else v & 0x7F) for t, v in d["uo_out"]], lambda v: f"{v:02X}"),
             ("PC", "bus", d["pc"], lambda v: f"{v:02X}"), ("A", "bus", d["adreg"], lambda v: f"{v:02X}"),
             ("acc", "bus", [(t, None if v is None else v & 0xFF) for t, v in d["accumulator"]], lambda v: f"{v:02X}"),
             ("carry", "bit", [(t, None if v is None else v >> 8) for t, v in d["accumulator"]], None),
             ("DAC value", "bus", d["dac"], lambda v: f"{v:02X}"),
             ("uo[7] (DAC out)", "bit", [(t, None if v is None else v >> 7) for t, v in d["uo_out"]], None)]
    fig, ax = plt.subplots(figsize=(13, 0.42 * len(lanes) + 0.9))
    for i, (name, kind, tr, fmt) in enumerate(lanes):
        y = (len(lanes) - 1 - i) * 1.0
        ax.text(-0.3, y + 0.35, name, ha="right", va="center", fontsize=9)
        (lane_bit if kind == "bit" else lambda *a: lane_bus(*a, fmt))(ax, y, tr, t0, t1, scale)
    ax.set_xlim(0, (t1 - t0) / scale)
    ax.set_ylim(-0.3, len(lanes))
    ax.set_yticks([])
    ax.set_xlabel("clocks (100 ns each in this test)")
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.set_title(title, fontsize=10.5, loc="left")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def dac_figure(d, w128, wramp, path):
    """The DAC output at a value of 128 and during the ramp program, with the density of ones over 32 clocks."""
    scale = 100_000
    fig, axs = plt.subplots(2, 1, figsize=(13, 4.6), gridspec_kw={"height_ratios": [1, 1.5]})
    t0, t1 = w128
    ax = axs[0]
    lane_bit(ax, 1.2, d["clk"], t0, t1, scale)
    lane_bit(ax, 0, [(t, None if v is None else v >> 7) for t, v in d["uo_out"]], t0, t1, scale, "#b5651d")
    ax.text(-0.3, 1.55, "clk", ha="right", va="center", fontsize=9)
    ax.text(-0.3, 0.35, "uo[7]", ha="right", va="center", fontsize=9)
    ax.set_xlim(0, (t1 - t0) / scale); ax.set_ylim(-0.2, 2.1); ax.set_yticks([])
    ax.set_title("DAC value 128: uo[7] alternates on every clock (a 50 % duty square wave at half the clock)", fontsize=10, loc="left")
    ax.set_xlabel("clocks")
    t0, t1 = wramp
    ax = axs[1]
    lane_bus(ax, 1.3, d["dac"], t0, t1, scale, lambda v: f"{v:02X}", minw=4)
    lane_bit(ax, 0.3, [(t, None if v is None else v >> 7) for t, v in d["uo_out"]], t0, t1, scale, "#b5651d")
    ax.text(-1, 1.65, "DAC value", ha="right", va="center", fontsize=9)
    ax.text(-1, 0.65, "uo[7]", ha="right", va="center", fontsize=9)
    clocks = [t for t in rises(d["clk"]) if t0 <= t < t1]
    segs = [t for t, _ in d["dac"] if t0 < t < t1]
    bounds = [t0] + segs + [t1]
    for a_, b_ in zip(bounds, bounds[1:]):
        cs = [t for t in clocks if a_ <= t < b_]
        if not cs:
            continue
        ones = sum(at(d["uo_out"], t + 50_000) >> 7 for t in cs)
        v = at(d["dac"], a_ + 1) or 0
        xa, xb = (a_ - t0) / scale, (b_ - t0) / scale
        ax.plot([xa, xb], [-0.9 + 0.9 * ones / len(cs)] * 2, color="#2b5797", lw=1.6)
        ax.plot([xa, xb], [-0.9 + 0.9 * v / 256] * 2, color="#888", lw=1, ls="--")
        ax.text((xa + xb) / 2, -0.98, f"{ones}/{len(cs)}", ha="center", va="top", fontsize=7.5, color="#2b5797")
    ax.text(-1, -0.45, "ones per clock in each\nstep (solid); value/256\n(dashed)", ha="right", va="center", fontsize=8)
    ax.set_xlim(0, (t1 - t0) / scale); ax.set_ylim(-1.2, 2.2); ax.set_yticks([])
    ax.set_title("The ramp program: STA 63 steps the DAC by 0x20, and the density of ones on uo[7] follows it", fontsize=10, loc="left")
    ax.set_xlabel("clocks")
    for a in axs:
        for s in ("top", "right", "left"):
            a.spines[s].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def melody_figure(d, t0, t1, path):
    """A slice of the melody as host/mcpu8dac_host.py plays it at 400 kHz: two notes with the gap between them."""
    scale = 1e9  # ps per ms
    uo7 = [(t, None if v is None else v >> 7) for t, v in d["uo_out"]]
    dac = [(t, v) for t, v in d["dac"] if t0 <= t < t1 and v is not None]
    fig, axs = plt.subplots(3, 1, figsize=(13, 5.6), sharex=True, gridspec_kw={"height_ratios": [0.8, 0.8, 1.4]})
    lane_bus(axs[0], 0, d["dac"], t0, t1, scale, lambda v: f"{v:02X}", minw=0.6)
    axs[0].set_title("A slice of the melody, short version (two half periods a note), as the host program plays it at a 400 kHz clock", fontsize=10, loc="left")
    axs[0].set_ylim(-0.2, 1); axs[0].set_yticks([]); axs[0].set_ylabel("DAC value", rotation=0, ha="right", va="center")
    lane_bit(axs[1], 0, uo7, t0, t1, scale, "#b5651d")
    axs[1].set_ylim(-0.2, 1); axs[1].set_yticks([]); axs[1].set_ylabel("uo[7]", rotation=0, ha="right", va="center")
    # the 1 kOhm / 22 nF filter of the datasheet, as a 1-pole response to uo[7] (sampled every 0.5 us)
    ts = np.arange(t0, t1, 500_000)
    x = np.array([at(uo7, t) or 0 for t in ts], float)
    a = 1 - np.exp(-0.5e-6 / (1e3 * 22e-9))
    y = np.zeros_like(x)
    for i in range(1, len(x)):
        y[i] = y[i - 1] + a * (x[i] - y[i - 1])
    axs[2].plot((ts - t0) / scale, 3.3 * y, color="#2b5797", lw=1.2)
    axs[2].set_ylabel("after 1 kOhm / 22 nF (V,\nfor a 3.3 V pin)", rotation=0, ha="right", va="center", fontsize=8.5)
    axs[2].set_xlabel("ms (simulated time)")
    # annotate the half periods and the gap, measured in the dump
    for (ta, va), (tb, vb) in zip(dac, dac[1:]):
        xa, xb = (ta - t0) / scale, (tb - t0) / scale
        label = f"{xb - xa:.3f} ms: high half period" if va == 255 else f"{xb - xa:.3f} ms: low half period, then the gap"
        axs[2].annotate("", xy=(xa, 3.55), xytext=(xb, 3.55), arrowprops=dict(arrowstyle="<->", lw=0.8))
        axs[2].text((xa + xb) / 2, 3.65, label, ha="center", va="bottom", fontsize=8)
    axs[2].set_ylim(-0.2, 4.1)
    for ax in axs:
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main():
    rtl, gl, out = read_vcd(sys.argv[1]), read_vcd(sys.argv[2]), sys.argv[3]
    for name, d in (("RTL", rtl), ("GL", gl)):
        print(name, "rst_n rises (ns):", [t // 1000 for t in rises(d["rst_n"])])
    windows = {}
    for name, d in (("rtl", rtl), ("gl", gl)):
        r = rises(d["rst_n"])
        # test 2 (DAC at 128): from 3 clocks before reset ends to 34 clocks after
        windows[name, "steps"] = (r[1] - 350_000, r[1] + 3_450_000)
        # the alternation at 128, after the program halts
        windows[name, "128"] = (r[1] + 2_050_000, r[1] + 3_650_000)
        windows[name, "ramp"] = (r[2] - 50_000, r[3] - 400_000)
        windows[name, "melody"] = (r[3], None)
    # RTL and GL, uo_out once a clock, 50 ns after each rising edge, in each test window
    for w in ("steps", "ramp"):
        a = per_clock(rtl, *windows["rtl", w], 50_000)
        b = per_clock(gl, *windows["gl", w], 50_000)
        print(f"{w}: {len(a)} clocks, uo_out equal in RTL and GL: {a == b}")
    # the melody window: from the second note's first DAC load to the third note's last, then the first 4 notes
    dacs = {k: [(t, v) for t, v in d["dac"] if t >= windows[k, "melody"][0] and v is not None] for k, d in (("rtl", rtl), ("gl", gl))}
    a = [v for _, v in dacs["rtl"]]; b = [v for _, v in dacs["gl"]]
    print(f"melody: {len(a)} DAC loads, values equal in RTL and GL: {a == b};",
          "largest difference in load time (ns, the gate delays of the netlist):",
          max(abs(x - y) for (x, _), (y, _) in zip(dacs["rtl"], dacs["gl"])) / 1000)
    loads = dacs["gl"]
    gaps = [i for i, ((t0, v0), (t1, v1)) in enumerate(zip(loads, loads[1:])) if v0 == 0 and v1 == 255]
    starts = [loads[i + 1][0] for i in gaps]  # the DAC goes to 0xFF: a note starts (notes 2, 3, ...)
    m0 = starts[0] - 1_500_000_000           # 1.5 ms before the second note
    m1 = starts[1] + 5_000_000_000           # to 5 ms into the third
    hp = [(t1 - t0) / 1e6 for (t0, _), (t1, _) in zip(loads, loads[1:])][:8]
    print("melody, first intervals between DAC loads (us):", [f"{x:.1f}" for x in hp])
    steps_figure(rtl, *windows["rtl", "steps"], "RTL: reset, then NOR 3E, ADD 20, STA 3F (loads the DAC with 0x80), JCC 04: the first 34 clocks after reset",
                 f"{out}/wave-reset-rtl.png")
    steps_figure(gl, *windows["gl", "steps"], "Gate level (REDA's netlist): the same clocks",
                 f"{out}/wave-reset-gl.png")
    dac_figure(gl, windows["gl", "128"], windows["gl", "ramp"], f"{out}/wave-dac.png")
    melody_figure(gl, m0, m1, f"{out}/wave-melody.png")


if __name__ == "__main__":
    main()
