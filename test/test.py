# SPDX-FileCopyrightText: © 2026 Robutler
# SPDX-License-Identifier: Apache-2.0
#
# Tests for tt_um_robutler_mcpu8dac. The test plays the host exactly as the RP2040 on the demo board would: it drives the
# clock by hand, serves a 64-byte memory on ui in each address phase and, after a store, takes acc[6:0] from the data
# phase and acc[7] from the store phase into memory. On every clock it also checks uo[7], the DAC output, against a model
# of the DAC's registers. The same tests run on the RTL (make) and on the hardened gate-level netlist (make GATES=yes).

import os

import cocotb
from cocotb.task import bridge, resume
from cocotb.triggers import Timer
from cocotb.utils import get_sim_time

GL = os.environ.get("GATES") == "yes"
HALF = 50  # ns: a 10 MHz clock if it ran free

NOR, ADD, STA, JCC = 0x00, 0x40, 0x80, 0xC0
ZERO, ALLONE, ONE = 0x3D, 0x3E, 0x3F  # constants every program keeps at the top of memory


def assemble(prog, data):
    """prog: list of (op, address); data: {address: byte}. Returns the 64-byte memory image."""
    mem = [0] * 64
    for i, (op, a) in enumerate(prog):
        mem[i] = op | (a & 0x3F)
    for a, v in data.items():
        mem[a] = v & 0xFF
    mem[ZERO], mem[ALLONE], mem[ONE] = 0x00, 0xFF, 0x01
    return mem


def gcd_image(a, b):
    """GCD by repeated subtraction; a at 0x20, b at 0x21; the result is left in b, a ends at 0."""
    A, B = 0x20, 0x21
    prog = [
        (NOR, ALLONE),  # 0  start: acc = 0
        (NOR, B),       # 1  acc = ~b
        (ADD, ONE),     # 2  acc = -b
        (ADD, A),       # 3  acc = a - b, carry set when a >= b
        (JCC, 9),       # 4  a < b: go to neg
        (STA, A),       # 5  a = a - b
        (ADD, ALLONE),  # 6  carry set when a != 0
        (JCC, 13),      # 7  a == 0: done, result in b
        (JCC, 0),       # 8  carry was cleared by the JCC above: always taken
        (NOR, ZERO),    # 9  neg: acc = ~(a - b)
        (ADD, ONE),     # 10 acc = b - a
        (STA, B),       # 11 b = b - a
        (JCC, 0),       # 12 carry clear here: always taken
        (JCC, 13),      # 13 end: loop here
    ]
    return assemble(prog, {A: a, B: b}), 13


def fib_image():
    """Fibonacci: stores each term to OUT (0x30) until the next sum overflows 8 bits, then halts."""
    X, Y, T, OUT = 0x20, 0x21, 0x22, 0x30
    prog = [
        (NOR, ALLONE),  # 0  loop: acc = 0
        (ADD, X),       # 1  acc = x
        (STA, OUT),     # 2  out = x
        (ADD, Y),       # 3  acc = x + y, carry on overflow
        (JCC, 6),       # 4  no overflow: go on
        (JCC, 5),       # 5  halt (carry was cleared by the JCC above)
        (STA, T),       # 6  t = x + y
        (NOR, ALLONE),  # 7
        (ADD, Y),       # 8
        (STA, X),       # 9  x = y
        (NOR, ALLONE),  # 10
        (ADD, T),       # 11
        (STA, Y),       # 12 y = t (carry clear: acc was 0 before the add)
        (JCC, 0),       # 13
    ]
    return assemble(prog, {X: 0, Y: 1}), 5, OUT


class Host:
    """The memory and the clock, as the demo board's RP2040 runs them, plus a model of the DAC checked on every clock."""

    def __init__(self, dut):
        self.dut, self.mem, self.stores, self.fetch = dut, [0] * 64, [], []
        self.dac = self.sig = self.pdm = 0
        self.ones = 0  # uo[7] samples that were 1 since the last count_from()
        self.n = 0  # clocks since reset was released
        self.loads = []  # (clock, value) of each DAC load
        self.record = None  # a bytearray: uo[7] of every clock, when set

    async def pulse(self, load=None, reset=False):
        """One clock. load: the value the DAC takes at this edge (the end of the store phase of STA 63)."""
        await Timer(HALF, unit="ns")
        self.dut.clk.value = 1
        if reset:
            self.dac = self.sig = self.pdm = 0
        else:
            t = self.sig + self.dac
            self.sig, self.pdm = t & 0xFF, t >> 8
            if load is not None:
                self.dac = load
        await Timer(HALF - 1, unit="ns")  # sampled late in the high half: the gate-level models' unit delays add up
        got = int(self.dut.uo_out.value) >> 7
        assert got == self.pdm, f"uo[7] = {got}, the DAC model says {self.pdm} (dac {self.dac}, sig {self.sig})"
        self.ones += got
        if not reset:
            self.n += 1
            if load is not None:
                self.loads.append((self.n, load))
            if self.record is not None:
                self.record.append(got)
        await Timer(1, unit="ns")
        self.dut.clk.value = 0

    async def reset(self):
        self.dut.clk.value = 0
        self.dut.ui_in.value = 0
        self.dut.rst_n.value = 0
        for _ in range(3):
            await self.pulse(reset=True)
        self.dut.rst_n.value = 1
        self.stores, self.fetch = [], []
        self.n, self.loads = 0, []
        await Timer(HALF, unit="ns")

    async def step(self):
        """One CPU step: an address phase, a data phase and, for a store, a store phase. Returns the address shown."""
        v = int(self.dut.uo_out.value)
        adr, wr = v & 0x3F, (v >> 6) & 1
        self.fetch.append(adr)
        self.dut.ui_in.value = self.mem[adr]
        await self.pulse()
        acc = int(self.dut.uo_out.value) & 0x7F
        if wr:
            await self.pulse()
            v = int(self.dut.uo_out.value)
            assert v & 0x7E == 0, f"store phase shows {v:#04x}: only uo[7] and uo[0] may be set"
            acc |= (v & 1) << 7
            self.mem[adr] = acc
            self.stores.append((adr, acc))
            await self.pulse(load=acc if adr == 63 else None)
        else:
            await self.pulse()
        return adr

    async def run_until(self, halt, limit=5000):
        n = 0
        while n < limit:
            adr = await self.step()
            n += 1
            if adr == halt and self.fetch[-2:] == [halt, halt]:
                return n
        raise AssertionError(f"no halt at {halt} within {limit} steps; last fetches {self.fetch[-8:]}")

    async def clocks(self, n):
        """n clocks with the CPU halted in a JCC loop (taken: address phase, data phase, same address)."""
        for _ in range(n // 2):
            await self.step()


@cocotb.test()
async def test_reset_state(dut):
    """After reset: address phase, address 0, no write, DAC output 0; then the data phase shows a zero accumulator."""
    h = Host(dut)
    await h.reset()
    assert int(dut.uo_out.value) == 0x00, f"address phase after reset shows {int(dut.uo_out.value):#04x}"
    h.mem = [0x80 | 0x10] + [0] * 63  # STA 0x10
    dut.ui_in.value = h.mem[0]
    await h.pulse()
    assert int(dut.uo_out.value) == 0x00, "data phase after reset: accumulator not 0 or DAC output not 0"


@cocotb.test()
async def test_gcd(dut):
    """GCD by repeated subtraction for several pairs; b holds the result and a reaches 0."""
    import math
    h = Host(dut)
    for a, b in [(126, 124), (48, 18), (200, 75), (13, 7), (255, 85)]:
        h.mem, halt = gcd_image(a, b)
        await h.reset()
        n = await h.run_until(halt)
        assert h.mem[0x21] == math.gcd(a, b), f"gcd({a}, {b}): b = {h.mem[0x21]}"
        assert h.mem[0x20] == 0, f"gcd({a}, {b}): a = {h.mem[0x20]}"
        dut._log.info(f"gcd({a}, {b}) = {h.mem[0x21]} in {n} steps")


@cocotb.test()
async def test_program_load(dut):
    """Load one program, run it, load another into the same memory, pulse rst_n, run that: the CPU runs what the host holds."""
    h = Host(dut)
    h.mem, halt = gcd_image(48, 18)
    await h.reset()
    for _ in range(10):  # part of the way through GCD
        await h.step()
    h.mem, halt, out = fib_image()
    await h.reset()
    await h.run_until(halt)
    seq = [v for a, v in h.stores if a == out]
    want = [0, 1, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144]
    assert seq == want, f"Fibonacci stores {seq}"
    dut._log.info(f"Fibonacci out: {seq}")


@cocotb.test()
async def test_instructions(dut):
    """Each instruction alone: NOR, ADD with and without carry, STA with WR on the pins, JCC taken and not taken."""
    h = Host(dut)
    prog = [
        (NOR, ALLONE),  # 0 acc = 0
        (ADD, 0x20),    # 1 acc = 0xF0
        (STA, 0x30),    # 2 store 0xF0
        (ADD, 0x21),    # 3 0xF0 + 0x20 = 0x110: acc 0x10, carry 1
        (STA, 0x31),    # 4 store 0x10
        (JCC, 0x3A),    # 5 carry set: not taken, carry cleared
        (JCC, 8),       # 6 carry clear: taken to 8
        (STA, 0x33),    # 7 skipped
        (NOR, 0x22),    # 8 ~(0x10 | 0x05) = 0xEA
        (STA, 0x32),    # 9 store 0xEA
        (JCC, 10),      # 10 halt
    ]
    h.mem = assemble(prog, {0x20: 0xF0, 0x21: 0x20, 0x22: 0x05})
    await h.reset()
    await h.run_until(10, limit=100)
    assert h.stores == [(0x30, 0xF0), (0x31, 0x10), (0x32, 0xEA)], f"stores {h.stores}"
    assert 7 not in h.fetch, f"the skipped STA at 7 was fetched: {h.fetch}"


def dac_image(v):
    """Loads v into the DAC (STA 63) and halts at 4."""
    return assemble([(NOR, ALLONE), (ADD, 0x20), (STA, 63), (JCC, 4), (JCC, 4)], {0x20: v}), 4


@cocotb.test()
async def test_dac_density(dut):
    """STA 63 loads the DAC: any 256 consecutive clocks then hold exactly that many ones on uo[7]."""
    h = Host(dut)
    for v in [0, 1, 64, 128, 200, 255, 0x5A]:
        h.mem, halt = dac_image(v)
        await h.reset()
        await h.run_until(halt, limit=50)
        assert h.mem[63] == v, f"mem[63] = {h.mem[63]}, want {v} (the host stores what the DAC got)"
        for _ in range(2):
            h.ones = 0
            await h.clocks(256)
            assert h.ones == v, f"DAC {v}: {h.ones} ones in 256 clocks"
        dut._log.info(f"DAC {v}: {v} ones in each of two 256-clock windows")


@cocotb.test()
async def test_dac_alternates_at_half(dut):
    """At 128 the output alternates on every clock: 0 1 0 1 ..."""
    h = Host(dut)
    h.mem, halt = dac_image(128)
    await h.reset()
    await h.run_until(halt, limit=50)
    seq = []
    for _ in range(16):
        await h.pulse()
        seq.append(int(dut.uo_out.value) >> 7)
    assert all(seq[i] != seq[i + 1] for i in range(15)), f"PDM at 128: {seq}"


@cocotb.test()
async def test_dac_ramp(dut):
    """A program steps the DAC up by 0x20 eight times (a ramp, wrapping to 0); every clock's output matches the model."""
    V, STEP = 0x20, 0x21
    prog = [
        (NOR, ALLONE),  # 0  loop: acc = 0
        (ADD, V),       # 1  acc = v
        (ADD, STEP),    # 2  acc = v + 0x20, carry when it wraps
        (STA, V),       # 3  v = acc
        (STA, 63),      # 4  DAC = acc
        (JCC, 0),       # 5  no wrap: again
        (JCC, 7),       # 6  carry was cleared by the JCC above: always taken
        (JCC, 7),       # 7  halt
    ]
    h = Host(dut)
    h.mem = assemble(prog, {V: 0, STEP: 0x20})
    await h.reset()
    await h.run_until(7, limit=200)
    loads = [v for a, v in h.stores if a == 63]
    assert loads == [0x20, 0x40, 0x60, 0x80, 0xA0, 0xC0, 0xE0, 0x00], f"DAC loads {loads}"


@cocotb.test()
async def test_reset_clears_dac(dut):
    """Reset clears the DAC: after a load of 200 and a reset, uo[7] stays 0."""
    h = Host(dut)
    h.mem, halt = dac_image(200)
    await h.reset()
    await h.run_until(halt, limit=50)
    h.mem = [0xC0] + [0] * 63  # JCC 0: halt at once, no store
    await h.reset()
    h.ones = 0
    await h.clocks(300)
    assert h.ones == 0, f"{h.ones} ones after reset"


@cocotb.test()
async def test_melody_short(dut):
    """The melody program with 2 half periods a note: every DAC load (clock and value) as the clock-exact model says."""
    import melody
    mem = melody.image(nbytes=lambda nm: (melody.note_bytes(nm)[0], 256 - 2))
    h = Host(dut)
    h.mem = list(mem)
    await h.reset()
    await h.run_until(0x1E, limit=100000)
    _, want, _, _ = melody.run(mem)
    assert h.loads == want, f"DAC loads differ from the model: first {h.loads[:6]} vs {want[:6]}"
    got = melody.notes_of(h.loads)
    hp = [melody.half_period(round((melody.CLOCK / (2 * melody.FREQ[nm[0]]) - 38) / 6)) for nm in melody.MARY]
    assert [g[0] for g in got] == hp and all(g[1] == 2 for g in got), f"notes {got}"
    dut._log.info(f"melody, short: {len(got)} notes, half periods {[g[0] for g in got]} clocks")


@cocotb.test(skip=os.environ.get("MELODY") != "full")
async def test_melody_full(dut):
    """The whole melody (1.96 M clocks; run with MELODY=full): uo[7] of every clock written to melody_pdm.bin."""
    import melody
    mem = melody.image()
    h = Host(dut)
    h.mem = list(mem)
    await h.reset()
    h.record = bytearray()
    await h.run_until(0x1E, limit=1_000_000)
    _, want, halt, _ = melody.run(mem)
    assert h.loads == want, "DAC loads differ from the model"
    notes = melody.notes_of(h.loads)
    assert len(notes) == len(melody.MARY), f"{len(notes)} notes"
    with open("melody_pdm.bin", "wb") as f:
        f.write(bytes(h.record))
    dut._log.info(f"melody, full: {len(notes)} notes, {len(h.record)} clocks recorded, halt at {halt}")


# The fast host. host/mcpu8dac_host.py is the MicroPython program for the demo board (TTDB v3, RP2350B) that serves the
# memory and paces the clock fast enough for sound. These tests run that same file under CPython: `serve` is called as
# it is written, and the RP2350 registers it touches are modelled here and wired to the tile as on the board (GPIO 16 the
# clock, GPIO 17 to 24 ui_in, GPIO 33 to 40 uo_out). Each register access costs COST ns of simulated time. The timer
# counts whole microseconds of simulated time; while the program polls it, the model skips to the next microsecond, which
# is what a tight polling loop sees. So these tests check the program's bus protocol and its pacing against the tile;
# whether the RP2350 is fast enough is the cycle budget in docs/info.md, and nothing here has run on a board.

HOST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "host", "mcpu8dac_host.py")
COST = 40  # ns per register access (a stand-in for instruction time; the tile only needs the order of the accesses)
CLK_BIT, UI_SHIFT = 1 << 16, 17


class Board:
    """The registers serve() uses: SIO GPIO_HI_IN (word 2), GPIO_OUT_SET (6), GPIO_OUT_CLR (8); TIMER0 TIMERAWL (10)."""

    def __init__(self, dut):
        self.dut, self.ui, self.spin = dut, 0, False
        self.t0 = None           # the first timer value the program reads (us): its clock counts from there
        self.edges = []          # simulated time (ns) of each rising clock edge
        self.bits = bytearray()  # uo[7] at each read of uo_out (one per clock, the first before any edge)

    async def sio_read(self, i):
        assert i == 2, f"SIO word {i} read: only GPIO_HI_IN is expected"
        self.spin = False
        await Timer(COST, unit="ns")
        v = int(self.dut.uo_out.value)
        self.bits.append(v >> 7)
        return v << 1  # uo_out[0] is GPIO 33, bit 1 of GPIO_HI_IN

    async def sio_write(self, i, v):
        assert i in (6, 8), f"SIO word {i} written: only GPIO_OUT_SET and GPIO_OUT_CLR are expected"
        assert v & ~(CLK_BIT | (0xFF << UI_SHIFT)) == 0, f"write {v:#x} touches pins other than the clock and ui_in"
        self.spin = False
        await Timer(COST, unit="ns")
        ui = (v >> UI_SHIFT) & 0xFF
        if i == 6:
            if ui:
                self.ui |= ui
                self.dut.ui_in.value = self.ui
            if v & CLK_BIT:
                self.dut.clk.value = 1
                self.edges.append(round(get_sim_time("ns")))
        else:
            if ui:
                self.ui &= ~ui & 0xFF
                self.dut.ui_in.value = self.ui
            if v & CLK_BIT:
                self.dut.clk.value = 0

    async def timer_read(self, i):
        assert i == 10, f"TIMER0 word {i} read: only TIMERAWL is expected"
        now = round(get_sim_time("ns"))
        await Timer(1000 - now % 1000 if self.spin else COST, unit="ns")
        self.spin = True
        us = round(get_sim_time("ns")) // 1000
        if self.t0 is None:
            self.t0 = us
        return us


class _Regs:
    def __init__(self, read, write=None):
        self.read, self.write = resume(read), write and resume(write)

    def __getitem__(self, i):
        return self.read(i)

    def __setitem__(self, i, v):
        self.write(i, v)


def load_host(board):
    """host/mcpu8dac_host.py as a module, with micropython's viper names bound to the register model."""
    import sys
    import types
    mp = types.ModuleType("micropython")
    mp.viper, mp.const = (lambda f: f), (lambda x: x)
    sys.modules["micropython"] = mp

    def ptr32(x):
        if x == 0xD0000000:
            return _Regs(board.sio_read, board.sio_write)
        if x == 0x400B0000:
            return _Regs(board.timer_read)
        return x  # the stats array

    ns = {"__name__": "mcpu8dac_host", "ptr8": lambda b: b, "ptr32": ptr32}
    with open(HOST) as f:
        exec(compile(f.read(), HOST, "exec"), ns)
    return ns


async def host_run(dut, mem, stop, clocks, period=10):
    """Reset the tile, then serve mem with the host program at 4,000,000 / period Hz. Returns (board, memory, stats)."""
    h = Host(dut)
    await h.reset()
    board = Board(dut)
    serve = load_host(board)["serve"]
    buf, stats = bytearray(mem), [0, 0]
    await bridge(serve)(buf, clocks, period, stop, stats)
    return board, buf, stats


def check_pacing(board, period_ns):
    """Each rising edge comes after its deadline (the first timer read plus k periods), by less than 1 us plus the cost
    of one register access. Returns the mean clock period in ns."""
    e = board.edges
    for k, t in enumerate(e):
        due = board.t0 * 1000 + (k + 1) * period_ns
        assert 0 <= t - due < 1000 + COST, f"edge {k + 1} at {t} ns, due at {due} ns"
    return (e[-1] - e[0]) / (len(e) - 1)


@cocotb.test()
async def test_host_gcd(dut):
    """host/mcpu8dac_host.py serves GCD at a 400 kHz clock: the result is right, it stops on the halt loop, edges on time."""
    import math
    for a, b in [(48, 18), (126, 124)]:
        mem, halt = gcd_image(a, b)
        board, out, (n, late) = await host_run(dut, mem, halt, 10_000)
        assert out[0x21] == math.gcd(a, b) and out[0x20] == 0, f"gcd({a}, {b}): a = {out[0x20]}, b = {out[0x21]}"
        assert n < 10_000, "the host did not stop on the halt loop"
        assert late < 4, f"an edge came {late / 4} us late"
        mean = check_pacing(board, 2500)
        dut._log.info(f"host gcd({a}, {b}) = {out[0x21]}: {n} clocks, mean period {mean:.1f} ns, latest edge {late / 4} us")


async def host_melody(dut, mem):
    import melody
    want_bits, _, halt, want_mem = melody.run(mem)
    board, out, (n, late) = await host_run(dut, mem, 0x1E, 4_000_000)
    got = bytes(board.bits[1:n + 1])  # the read after edge k, for k = 1 .. n
    assert got == want_bits[:n], f"uo[7] differs from the model at clock {next(i for i in range(n) if got[i] != want_bits[i]) + 1}"
    assert list(out) == list(want_mem), "the memory after the run differs from the model"
    assert late < 4, f"an edge came {late / 4} us late"
    mean = check_pacing(board, 2500)
    # pitch in simulated time: from one DAC load to the next, in microseconds, against the model's clocks x 2.5 us
    _, loads, _, _ = melody.run(mem)
    for (c0, _), (c1, _) in zip(loads, loads[1:]):
        dt = (board.edges[c1 - 1] - board.edges[c0 - 1]) / 1000
        assert abs(dt - (c1 - c0) * 2.5) < 1, f"loads at clocks {c0} and {c1} are {dt} us apart"
    return n, halt, mean, late


@cocotb.test()
async def test_host_melody_short(dut):
    """host/mcpu8dac_host.py plays the melody with 2 half periods a note: uo[7] equals the model on every clock, and each
    half period lasts its clocks x 2.5 us of simulated time to within 1 us."""
    import melody
    mem = melody.image(nbytes=lambda nm: (melody.note_bytes(nm)[0], 256 - 2))
    n, halt, mean, late = await host_melody(dut, mem)
    dut._log.info(f"host melody, short: {n} clocks (the model halts at {halt}), mean period {mean:.1f} ns, latest edge {late / 4} us")


@cocotb.test(skip=os.environ.get("MELODY") != "full")
async def test_host_melody_full(dut):
    """The whole melody through host/mcpu8dac_host.py (run with MELODY=full)."""
    import melody
    n, halt, mean, late = await host_melody(dut, melody.image())
    dut._log.info(f"host melody, full: {n} clocks (the model halts at {halt}), mean period {mean:.1f} ns, latest edge {late / 4} us")
