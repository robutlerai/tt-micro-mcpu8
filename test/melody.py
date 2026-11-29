# melody.py: the melody program for tt_um_robutler_mcpu8dac (MCPU: NOR, ADD, STA, JCC; STA 63 loads the DAC), its 64-byte
# image, and a clock-exact model of the tile (2 clocks a step, 3 for a store; the DAC every clock) used to check the
# timing before the cocotb runs. Square wave: the DAC toggles between 0 and 255 every half period.
NOR, ADD, STA, JCC = 0x00, 0x40, 0x80, 0xC0
ALL, ONE, TWO, NV, HV, DAC = 0x1F, 0x20, 0x21, 0x22, 0x3E, 0x3F
SONG = 0x24
CLOCK = 400_000                         # Hz: the pitches below assume it; pitch and tempo scale with the clock
FREQ = {"C": 130.81, "D": 146.83, "E": 164.81, "G": 196.00}   # C3 D3 E3 G3
QUARTER = 0.3                           # s
MARY = "E D C D E E E2 D D D2 E G G2".split()

def half_period(k):
    return 6 * k + 38                    # clocks per half period for a delay of k loop passes (see the listing)

def note_bytes(name):
    p, half = name[0], name.endswith("2")
    k = round((CLOCK / (2 * FREQ[p]) - 38) / 6)
    n = round((2 if half else 1) * QUARTER * 2 * FREQ[p])
    assert 1 <= k <= 256 and 1 <= n <= 255, (name, k, n)
    return (256 - k) & 0xFF, 256 - n

PROGRAM = [
    (ADD, SONG),      # 00 next: acc = h' (this byte is moved on by 2 per note); acc is 0 here
    (STA, HV),        # 01
    (NOR, ALL),       # 02
    (ADD, SONG + 1),  # 03 acc = n' (moved on by 2 per note)
    (STA, NV),        # 04
    (ADD, ALL),       # 05 carry = (n' != 0)
    (JCC, 0x1E),      # 06 n' = 0 (the DAC byte at 63, 0 in the gap): end
    (NOR, ALL),       # 07
    (ADD, 0x00),      # 08 the instruction at 00
    (ADD, TWO),       # 09
    (STA, 0x00),      # 0A 00 now reads the next note's h'
    (ADD, ONE),       # 0B
    (STA, 0x03),      # 0C 03 now reads the next note's n'
    (NOR, ALL),       # 0D half: acc = 0
    (NOR, DAC),       # 0E acc = NOT dac
    (STA, DAC),       # 0F dac = 0 <-> 255
    (NOR, ALL),       # 10
    (ADD, HV),        # 11 acc = h'
    (ADD, ONE),       # 12 delay: count up to 256
    (JCC, 0x12),      # 13
    (ADD, NV),        # 14 acc is 0 here
    (ADD, ONE),       # 15
    (STA, NV),        # 16
    (JCC, 0x0D),      # 17 not wrapped: next half period
    (STA, DAC),       # 18 acc is 0: dac = 0, the gap between notes
    (ADD, ONE),       # 19 gap: 256 passes
    (JCC, 0x19),      # 1A
    (ADD, ONE),       # 1B and 256 more
    (JCC, 0x1B),      # 1C
    (JCC, 0x00),      # 1D carry clear: next note, acc 0
    (JCC, 0x1E),      # 1E end: stop here
]

def image(song=MARY, nbytes=None):
    mem = [0] * 64
    for i, (op, a) in enumerate(PROGRAM):
        mem[i] = op | a
    mem[ALL], mem[ONE], mem[TWO] = 0xFF, 0x01, 0x02
    data = [b for nm in song for b in (nbytes(nm) if nbytes else note_bytes(nm))]
    assert SONG + len(data) <= HV, "the song must end at 0x3D"
    start = HV - len(data)               # the song ends right before 0x3E, so 0x3E, 0x3F is the end mark
    assert start >= SONG and start % 2 == 0
    mem[start:HV] = data
    mem[0x00], mem[0x03] = ADD | start, ADD | (start + 1)
    return mem

def run(mem, max_clocks=5_000_000):
    """Clock-exact model: returns the DAC output bit per clock, the clock of each DAC load and the value, the halt clock."""
    mem = list(mem); acc = c = 0; pc = 0; clk = 0; sig = dac = 0; bits = bytearray(); loads = []
    def tick(n, load=None):
        nonlocal clk, sig, dac
        for i in range(n):
            t = sig + dac; sig = t & 0xFF; bits.append(t >> 8)
            if load is not None and i == n - 1:
                dac = load
            clk += 1
    last = []
    while clk < max_clocks:
        ins = mem[pc]; op, a = ins & 0xC0, ins & 0x3F
        last.append(pc); last = last[-2:]
        if op == JCC:
            tick(2)
            if c == 0:
                if a == pc:
                    return bytes(bits), loads, clk, mem
                pc = a
            else:
                tick(2); c = 0; pc = (pc + 1) & 0x3F
            continue
        tick(2)                          # fetch
        if op == NOR:
            tick(2); acc = ~(acc | mem[a]) & 0xFF
        elif op == ADD:
            tick(2); t = acc + mem[a]; acc, c = t & 0xFF, t >> 8
        else:
            mem[a] = acc; tick(3, acc if a == DAC else None)
            if a == DAC:
                loads.append((clk, acc))
        pc = (pc + 1) & 0x3F
    raise RuntimeError("no halt")

def notes_of(loads):
    """Splits the DAC loads into notes at the gaps: [(half period in clocks, half periods)] per note."""
    notes, seg = [], []
    for (t0, v0), (t1, v1) in zip(loads, loads[1:]):
        if v0 == 0 and v1 == 255 and t1 - t0 > 2500:
            notes.append(seg); seg = []
        else:
            seg.append(t1 - t0)
    notes.append(seg)
    return [(s[0], len(s)) for s in notes if s]


if __name__ == "__main__":
    mem = image()
    print("image:", " ".join("%02X" % b for b in mem))
    bits, loads, halt, _ = run(mem)
    print(f"halt after {halt} clocks, {halt / CLOCK:.3f} s at {CLOCK} Hz")
    for nm, (hp, n) in zip(MARY, notes_of(loads)):
        print(f"{nm:3} half period {hp} clocks = {CLOCK / (2 * hp):.2f} Hz (target {FREQ[nm[0]]}), {n} half periods, {n * hp / CLOCK:.3f} s")
