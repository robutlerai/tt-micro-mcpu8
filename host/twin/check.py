# check.py <out dir> <repo test dir>: checks a tilehost run of the melody against the clock-exact model.
# - uo[7] after every rising clock edge equals the model's bitstream (test/melody.py run()), clock for clock;
# - every clock period is the same number of clk_sys cycles (150 MHz / 400 kHz = 375);
# - the mux select seen on the pins: the subtile address on uio, nrst low then high, the inc pulses, ena high.
import struct
import sys

out, tdir = sys.argv[1], sys.argv[2]
sys.path.insert(0, tdir)
import melody  # noqa: E402

bits = open(f"{out}/uo7.bin", "rb").read()
eb = open(f"{out}/edges.bin", "rb").read()
edges = struct.unpack(f"<{len(eb) // 8}Q", eb)
want, loads, halt, _ = melody.run(melody.image())
n = len(bits)
print(f"clocks after reset: {n}; the model halts at {halt}")
first_diff = next((i for i in range(min(n, len(want))) if bits[i] != want[i]), None)
print("uo[7] equals the model on every clock:" , first_diff is None and n >= halt, "" if first_diff is None else f"(first difference at clock {first_diff + 1})")
per = [b - a for a, b in zip(edges, edges[1:])]
hist = {}
for p in per:
    hist[p] = hist.get(p, 0) + 1
print("clock periods in clk_sys cycles (count):", dict(sorted(hist.items())))
print(f"twin time from the first to the last clock: {(edges[-1] - edges[0]) / 150e6:.6f} s")
ev = [l.split() for l in open(f"{out}/events.txt")]
inc = sum(1 for c, p, v in ev if p == "gpio2" and v == "1")
print("mux inc pulses:", inc)
for name in ("gpio0", "gpio1", "gpio25", "gpio26", "gpio14", "gpio11"):
    print(name, [(int(c) / 150e6 * 1e3, v) for c, p, v in ev if p == name][:6], "(ms, level)")
