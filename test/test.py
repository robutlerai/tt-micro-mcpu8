# SPDX-FileCopyrightText: © 2026 Robutler
# SPDX-License-Identifier: Apache-2.0
#
# Tests for tt_um_robutler_mcpu8p (MCPU8+). The test plays the host exactly as the RP2040 on the demo board would: it drives the
# clock by hand, serves a 64-byte memory on ui in each address phase and takes the accumulator into memory in each data
# phase after a store. The same tests run on the RTL (make) and on the hardened gate-level netlist (make GATES=yes).

import os

import cocotb
from cocotb.triggers import Timer

GL = os.environ.get("GATES") == "yes"
HALF = 50  # ns: a 10 MHz clock if it ran free

NOR, ADD, STA, JCC = 0x00, 0x40, 0x80, 0xC0
X = 0xBF  # the prefix (the byte that was STA 63); the next byte is {xop, a}
AND, XOR, RCR, LDI = "AND", "XOR", "RCR", "LDI"
XOP = {AND: 0x00, XOR: 0x40, RCR: 0x80, LDI: 0xC0}
ZERO, ALLONE, ONE = 0x3D, 0x3E, 0x3F  # constants every program keeps at the top of memory


def assemble(prog, data):
    """prog: list of (op, address); an op of AND, XOR, RCR or LDI takes two bytes, the prefix X then {xop, a}.
    data: {address: byte}. Returns the 64-byte memory image."""
    mem, i = [0] * 64, 0
    for op, a in prog:
        if op in XOP:
            mem[i], mem[i + 1] = X, XOP[op] | (a & 0x3F)
            i += 2
        else:
            mem[i] = op | (a & 0x3F)
            i += 1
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
    """The memory and the clock, as the demo board's RP2040 runs them."""

    def __init__(self, dut):
        self.dut, self.mem, self.stores, self.fetch = dut, [0] * 64, [], []

    async def pulse(self):
        await Timer(HALF, unit="ns")
        self.dut.clk.value = 1
        await Timer(HALF, unit="ns")
        self.dut.clk.value = 0

    async def reset(self):
        self.dut.clk.value = 0
        self.dut.ui_in.value = 0
        self.dut.rst_n.value = 0
        for _ in range(3):
            await self.pulse()
        self.dut.rst_n.value = 1
        self.stores, self.fetch = [], []
        await Timer(HALF, unit="ns")

    async def step(self):
        """One CPU step: an address phase, then a data phase. Returns the address shown."""
        v = int(self.dut.uo_out.value)
        adr, wr = v & 0x3F, v >> 7
        self.fetch.append(adr)
        self.dut.ui_in.value = self.mem[adr]
        await self.pulse()
        await Timer(1, unit="ns")
        acc = int(self.dut.uo_out.value)
        if wr:
            self.mem[adr] = acc
            self.stores.append((adr, acc))
        await self.pulse()
        await Timer(1, unit="ns")
        return adr

    async def run_until(self, halt, limit=5000):
        n = 0
        while n < limit:
            adr = await self.step()
            n += 1
            if adr == halt and self.fetch[-2:] == [halt, halt]:
                return n
        raise AssertionError(f"no halt at {halt} within {limit} steps; last fetches {self.fetch[-8:]}")


@cocotb.test()
async def test_reset_state(dut):
    """After reset: address phase, address 0, no write, carry clear; then the data phase shows a zero accumulator."""
    h = Host(dut)
    await h.reset()
    assert int(dut.uo_out.value) == 0x00, f"address phase after reset shows {int(dut.uo_out.value):#04x}"
    h.mem = [0x80 | 0x10] + [0] * 63  # STA 0x10
    dut.ui_in.value = h.mem[0]
    await h.pulse()
    await Timer(1, unit="ns")
    assert int(dut.uo_out.value) == 0x00, "data phase after reset: accumulator not 0"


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


async def run_prog(dut, prog, data, halt, limit=400):
    h = Host(dut)
    h.mem = assemble(prog, data)
    await h.reset()
    await h.run_until(halt, limit=limit)
    return h


@cocotb.test()
async def test_and_xor(dut):
    """AND and XOR with a memory operand; C is kept by both (set by an ADD before, seen by a JCC after)."""
    prog = [
        (NOR, ALLONE),  # 0     acc = 0
        (ADD, 0x20),    # 1     acc = 0xF0
        (ADD, 0x20),    # 2     0x1E0: acc 0xE0, C = 1
        (AND, 0x21),    # 3,4   0xE0 & 0x6C = 0x60
        (STA, 0x30),    # 5
        (XOR, 0x22),    # 6,7   0x60 ^ 0xA5 = 0xC5
        (STA, 0x31),    # 8
        (JCC, 0x3A),    # 9     C still 1: not taken, C cleared
        (XOR, 0x22),    # 10,11 0xC5 ^ 0xA5 = 0x60, C stays 0
        (STA, 0x32),    # 12
        (JCC, 15),      # 13    C 0: taken
        (STA, 0x33),    # 14    skipped
        (JCC, 15),      # 15    halt
    ]
    h = await run_prog(dut, prog, {0x20: 0xF0, 0x21: 0x6C, 0x22: 0xA5}, 15)
    assert h.stores == [(0x30, 0x60), (0x31, 0xC5), (0x32, 0x60)], f"stores {h.stores}"
    assert 14 not in h.fetch, f"the skipped STA at 14 was fetched: {h.fetch}"  # a JCC not taken shows its target once (no store)


@cocotb.test()
async def test_rcr(dut):
    """RCR rotates the 9-bit ring {acc, C} right by one: acc[7] takes C, C takes acc[0]. Nine RCRs give the value back."""
    prog = [(NOR, ALLONE), (ADD, 0x20), (STA, 0x30)]            # 0..2   acc = 0x81, C = 0
    prog += [(RCR, 0), (STA, 0x31)]                             # 3..5   acc 0x40, C 1
    prog += [(RCR, 0), (STA, 0x32)]                             # 6..8   acc 0xA0, C 0
    prog += [(RCR, 0)] * 7                                      # 9..22  seven more: nine in all
    prog += [(STA, 0x33), (JCC, 26), (STA, 0x34), (JCC, 26)]    # 23..26 back to 0x81 with C 0: JCC taken
    h = await run_prog(dut, prog, {0x20: 0x81}, 26)
    assert h.stores == [(0x30, 0x81), (0x31, 0x40), (0x32, 0xA0), (0x33, 0x81)], f"stores {h.stores}"


@cocotb.test()
async def test_ldi(dut):
    """LDI loads a 6-bit immediate, zero-extended, and keeps C."""
    prog = [
        (LDI, 0x3F), (STA, 0x30),   # 0..2  acc = 0x3F
        (ADD, 0x20),                # 3     0x3F + 0xE0 = 0x11F: acc 0x1F, C 1
        (LDI, 0x00), (STA, 0x31),   # 4..6  acc = 0, C still 1
        (LDI, 0x2A), (STA, 0x32),   # 7..9
        (JCC, 0x3A),                # 10    C 1: not taken, C cleared
        (JCC, 12),                  # 11    taken
        (JCC, 12),                  # 12    halt
    ]
    h = await run_prog(dut, prog, {0x20: 0xE0}, 12)
    assert h.stores == [(0x30, 0x3F), (0x31, 0x00), (0x32, 0x2A)], f"stores {h.stores}"


@cocotb.test()
async def test_prefix_never_stores(dut):
    """The prefix byte 0xBF (STA 63 on MCPU) does not write: WR stays 0 and mem[63] keeps its value."""
    prog = [(NOR, ALLONE), (ADD, 0x20), (LDI, 5), (XOR, 0x20), (STA, 0x30), (JCC, 7)]
    h = await run_prog(dut, prog, {0x20: 0x77}, 7)
    assert h.mem[63] == 0x01 and all(a != 63 for a, _ in h.stores), f"stores {h.stores}"
    assert h.stores == [(0x30, 0x72)], f"stores {h.stores}"


def popcount_image(x):
    """Counts the ones in x with RCR: each RCR moves the low bit into C, and JCC adds one when C is set."""
    XV, N, K = 0x20, 0x21, 0x22
    prog = [
        (LDI, 0),       # 0,1   acc = 0
        (STA, N),       # 2     n = 0
        (LDI, 8),       # 3,4
        (STA, K),       # 5     k = 8
        (NOR, ALLONE),  # 6     loop: acc = 0
        (ADD, XV),      # 7     acc = x, C = 0
        (RCR, 0),       # 8,9   C = x[0], acc = x >> 1
        (STA, XV),      # 10
        (JCC, 16),      # 11    bit 0: skip; bit 1: C cleared, count it
        (NOR, ALLONE),  # 12
        (ADD, N),       # 13
        (ADD, ONE),     # 14
        (STA, N),       # 15    n = n + 1
        (NOR, ALLONE),  # 16    skip:
        (ADD, K),       # 17
        (ADD, ALLONE),  # 18    k - 1
        (STA, K),       # 19
        (ADD, ALLONE),  # 20    C = (k != 0)
        (JCC, 23),      # 21    k == 0: done
        (JCC, 6),       # 22    C was cleared above: always taken
        (JCC, 23),      # 23    halt
    ]
    return assemble(prog, {XV: x}), 23, N


@cocotb.test()
async def test_popcount(dut):
    """A program on the new instructions: popcount by RCR for several bytes."""
    h = Host(dut)
    for x in [0x00, 0x01, 0x80, 0xA5, 0xFF, 0x3C, 0x7E]:
        h.mem, halt, n = popcount_image(x)
        await h.reset()
        steps = await h.run_until(halt)
        assert h.mem[n] == bin(x).count("1"), f"popcount({x:#04x}) = {h.mem[n]}"
        dut._log.info(f"popcount({x:#04x}) = {h.mem[n]} in {steps} steps")


@cocotb.test()
async def test_checksum(dut):
    """XOR checksum of five bytes, masked to the low nibble with AND, then the high nibble by RCR four times."""
    d = [0x12, 0x34, 0x56, 0x78, 0x9A]
    prog = [(LDI, 0)] + [(XOR, 0x20 + i) for i in range(5)] + [(STA, 0x30), (AND, 0x28), (STA, 0x31)]
    # acc now (xor & 0x0F); C is 0. Rotate the stored xor right four times through C (C = 0): its high nibble.
    prog += [(NOR, ALLONE), (ADD, 0x30)] + [(RCR, 0)] * 4 + [(AND, 0x28), (STA, 0x32)]
    halt = sum(2 if op in XOP else 1 for op, _ in prog)
    prog += [(JCC, halt)]
    data = {0x20 + i: v for i, v in enumerate(d)}
    data[0x28] = 0x0F
    h = await run_prog(dut, prog, data, halt)
    c = 0
    for v in d:
        c ^= v
    assert h.stores == [(0x30, c), (0x31, c & 0x0F), (0x32, c >> 4)], f"stores {h.stores}, want {c:#04x}"
