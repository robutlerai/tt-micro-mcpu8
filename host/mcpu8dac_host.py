# SPDX-FileCopyrightText: © 2026 Robutler
# SPDX-License-Identifier: Apache-2.0
#
# A fast memory host for MCPU8 DAC on the Tiny Tapeout demo board (TTDB v3, RP2350B), in MicroPython.
#
# NOT YET RUN ON A BOARD. It is checked in simulation only: test/test.py runs this same file under CPython against the
# RTL and the gate-level netlist (test_host_*), with the RP2350's registers modelled, and docs/info.md gives the cycle
# budget from mpy-cross's Thumb-2 output.
#
# The CPU on the chip runs the program; this file only serves its 64-byte memory and drives its clock, as the run() loop
# in docs/info.md does, but fast enough for sound: `serve` is a viper function (MicroPython compiles it to machine code)
# that reads and writes the RP2350's GPIO registers directly and paces every tile clock off the 1 MHz system timer.
#
# Usage, at the demo board's REPL with this file copied to the board (for example with mpremote cp):
#
#     import mcpu8dac_host as h
#     mem = [...]                      # the 64 bytes, for example the melody image in docs/info.md
#     # select the project first, as for any other project
#     mem, clocks, late_us = h.play(mem)   # 400 kHz tile clock; returns when the CPU halts (two fetches of `stop`)
#
# Pins (tt-micropython-firmware, src/ttboard/pins/gpio_map_dbv3.py): the project clock is GPIO 16, ui_in[7:0] are
# GPIO 17 to 24, uo_out[7:0] are GPIO 33 to 40. Registers (pico-sdk, rp2350 hardware_regs): SIO at 0xd0000000 with
# GPIO_HI_IN at 0x008 (GPIO 32 to 47), GPIO_OUT_SET at 0x018 and GPIO_OUT_CLR at 0x020; TIMER0 at 0x400b0000 with
# TIMERAWL, the low word of the microsecond count, at 0x028.
#
# Timing. Times are kept in quarter microseconds. Each tile clock has a rising edge at its deadline t. The loop then
# counts the clock, drops the clock pin (a high pulse of about 40 instructions), reads uo_out, which the rising edge set,
# and does that phase's work: in an address phase it puts mem[A] on ui_in, in a store phase it writes the accumulator
# into mem[A]. Then it waits for the next deadline. The work has to finish within one clock period less the high pulse:
# docs/info.md gives the instruction counts. The timer counts whole microseconds, so a single clock period is 2 or
# 3 us at 400 kHz, and the average is exact. An edge that comes late (an interrupt, for example) does not move the
# deadlines: the next clocks come sooner until the loop is back on time, so pitch and tempo stay right on average.
# `late_us` is the latest any rising edge came after its deadline.

import micropython


@micropython.viper
def serve(mem: ptr8, clocks: int, period: int, stop: int, stats: ptr32) -> int:
    sio = ptr32(0xD0000000)   # SIO. Word 2: GPIO_HI_IN; word 6: GPIO_OUT_SET; word 8: GPIO_OUT_CLR
    tmr = ptr32(0x400B0000)   # TIMER0. Word 10: TIMERAWL, microseconds
    clk = 1 << 16             # GPIO 16, the project clock
    ui_mask = 0xFF << 17      # ui_in[7:0], GPIO 17 to 24
    t = tmr[10] << 2          # the next rising edge, in quarter microseconds
    n = 0
    ph = 0                    # the tile's phase: 0 address, 1 data, 2 store (reset leaves it in an address phase)
    a = 0
    prev = -1
    wr = 0
    acc = 0
    late = 0
    while n < clocks:
        # the falling edge, a few dozen instructions after the rising one; then read what the rising edge set
        sio[8] = clk
        v = (sio[2] >> 1) & 0xFF  # uo_out[7:0] on GPIO 33 to 40
        if ph == 0:               # address phase: {DAC, WR, A[5:0]}
            a = v & 0x3F
            if a == stop and prev == stop:
                break
            prev = a
            wr = v & 0x40
            sio[8] = ui_mask
            sio[6] = mem[a] << 17
            ph = 1
        elif ph == 1:             # data phase: acc[6:0]
            acc = v & 0x7F
            if wr:
                ph = 2
            else:
                ph = 0
        else:                     # store phase: acc[7] on uo[0]
            mem[a] = acc | ((v & 1) << 7)
            ph = 0
        # the next rising edge
        t += period
        d = (tmr[10] << 2) - t
        while d < 0:
            d = (tmr[10] << 2) - t
        if d > late:
            late = d
        sio[6] = clk
        n += 1
    stats[0] = n
    stats[1] = late
    return n


def reset():
    """Hold rst_n low for three clocks and release it, as reset() in docs/info.md; leaves the clock low and driven."""
    from ttboard.demoboard import DemoBoard
    tt = DemoBoard.get()
    tt.clock_project_stop()
    tt.reset_project(True)
    for _ in range(3):
        tt.clock_project_once()
    tt.reset_project(False)


def play(mem, hz=400_000, clocks=4_000_000, stop=0x1E, irq=True):
    """Reset the tile and serve mem (64 bytes) at a tile clock of hz until the CPU fetches `stop` twice in a row, or for
    `clocks` clocks. hz must divide 4,000,000. irq=False runs with interrupts off (USB is not served meanwhile).
    Returns (the memory after the run, the clocks run, the latest edge in microseconds)."""
    import array
    import machine
    if 4_000_000 % hz:
        raise ValueError("hz must divide 4,000,000")
    buf = bytearray(mem)
    stats = array.array("i", [0, 0])
    reset()
    state = None if irq else machine.disable_irq()
    try:
        serve(buf, clocks, 4_000_000 // hz, stop, stats)
    finally:
        if state is not None:
            machine.enable_irq(state)
    return list(buf), stats[0], stats[1] / 4
