## How it works

MCPU8 DAC is a complete 8-bit CPU with a digital-to-analog converter (DAC) in a micro tile. The CPU is MCPU, the minimal CPU Tim Böscke designed to fit a 32-macrocell CPLD: four instructions, an 8-bit accumulator with a carry flag, a 6-bit program counter, and a 64-byte memory that holds both the program and its data. The CPU is on the chip. The memory is outside it, in whatever drives the pins: on the Tiny Tapeout demo board that is the RP2040, which keeps the 64 bytes in an array.

The DAC is a first-order sigma-delta modulator with its own output pin, `uo[7]`. A program sets its 8-bit value by storing to address 63. With a resistor and a capacitor on `uo[7]`, the CPU drives an analog voltage.

**Instructions.** Each instruction is one byte: the top two bits are the opcode, the low six bits a memory address `a`.

| Byte | Instruction | Effect |
|---|---|---|
| `00aaaaaa` | NOR a | acc = NOT (acc OR mem[a]) |
| `01aaaaaa` | ADD a | acc = acc + mem[a]; carry = the carry out of bit 7 |
| `10aaaaaa` | STA a | mem[a] = acc; for a = 63 the DAC's value is also set to acc |
| `11aaaaaa` | JCC a | if carry is 0, jump to a; otherwise clear carry and go on |

The other operations come from short sequences. With the constants 0x00, 0xFF and 0x01 kept in memory: `NOR allones` clears the accumulator, `NOR zero` inverts it, `NOR allones; ADD x` loads x, `NOR zero; ADD one` negates, and `JCC` right after a `JCC` that was not taken always jumps.

**The DAC.** On every clock the tile adds the DAC value to an 8-bit sum, and `uo[7]` is the carry out of that addition: `{uo[7], sum} = sum + value`. Any 256 consecutive clocks hold exactly `value` ones on `uo[7]`, spread as evenly as the bits allow; at 128 the pin alternates on every clock. The DAC runs on every clock whatever the CPU is doing, and reset sets its value to 0. A store to 63 still goes to memory too, so the host's mem[63] always holds the DAC's value.

**The bus.** `uo[7]` is the DAC output in every phase; the bus uses `uo[6:0]`. A CPU step is two clock cycles, an address phase and a data phase, plus a third, the store phase, when the step stores. All outputs come from flip-flops: `uo_out` is selected by registers, never by the clock.

| Phase | uo[6:0] | What the host does |
|---|---|---|
| Address (first after reset) | `{WR, A[5:0]}` | puts mem[A] on `ui_in` before the next rising clock edge |
| Data | acc[6:0] | reads them |
| Store (only when WR was 1) | acc[7] on uo[0], uo[6:1] = 0 | stores mem[A] = acc |

WR is 1 only in the address phase of a store (STA), where A is the store's target. The carry flag is not on a pin. After reset the CPU is in an address phase with A = 0, and the accumulator, the carry and the DAC are 0.

**Steps per instruction.** NOR, ADD and STA take 2 steps: the fetch, then the operand. JCC takes 1 step when taken and 2 when not taken (the second shows the jump target on the bus and stores nothing). A step that stores takes 3 clocks, every other step 2.

**Loading a program.** The program is whatever the host holds in its 64 bytes. To load one, write the bytes into the host's array and pulse `rst_n`; the CPU starts at address 0. A program can also be changed while it runs, and the host sees every store, so any address it watches works as an output port and any byte it updates works as an input port.

## How to test

On the Tiny Tapeout demo board, with the demo board's MicroPython SDK, the RP2040 is the memory and the clock. Select the project and stop the automatic clock. This loop runs the CPU:

```python
def run(mem, steps):
    for _ in range(steps):
        v = int(tt.uo_out.value)          # address phase: {DAC, WR, A}
        a, wr = v & 0x3F, v & 0x40
        tt.ui_in.value = mem[a]
        tt.clock_project_once()
        acc = int(tt.uo_out.value) & 0x7F # data phase: acc[6:0]
        tt.clock_project_once()
        if wr:
            acc |= (int(tt.uo_out.value) & 1) << 7   # store phase: acc[7]
            mem[a] = acc
            tt.clock_project_once()

def reset():
    tt.clock_project_stop()
    tt.reset_project(True)
    for _ in range(3):
        tt.clock_project_once()
    tt.reset_project(False)
```

### The DAC, with a meter

This program loads the byte at 0x20 into the DAC and stops in a loop at address 4:

```python
mem = [0] * 64
mem[:5] = [0x3E, 0x60, 0xBF, 0xC4, 0xC4]   # NOR allones; ADD 0x20; STA 63; JCC 4; JCC 4
mem[0x20] = 128                            # the DAC value
mem[0x3D], mem[0x3E], mem[0x3F] = 0x00, 0xFF, 0x01
reset()
run(mem, 10)
print(mem[63])                             # 128: the DAC's value

tt.ui_in.value = 0xC4                      # JCC 4, whatever address the CPU shows
tt.clock_project_PWM(10_000_000)           # now the DAC runs at 10 MHz
```

Once the program has stopped, the CPU only fetches `JCC 4` at address 4 and jumps there again; holding `ui_in` at 0xC4 serves it at full speed, so the clock can run free. Connect a 10 kOhm resistor from `uo[7]` to a 100 nF capacitor to ground and measure the capacitor voltage with a high-impedance meter (10 MOhm or more). It settles within a few milliseconds (the time constant is 1 ms) at about V_OH x value / 256, where V_OH is the pin's output high level, 3.3 V on the demo board:

| Value at 0x20 | Expected voltage (V_OH = 3.3 V) |
|---|---|
| 0 | 0 V |
| 16 | 0.206 V |
| 64 | 0.825 V |
| 128 | 1.650 V |
| 192 | 2.475 V |
| 255 | 3.287 V |

The steps between values are 12.9 mV. Measure V_OH itself with 255 and scale by it, since the pin's high level under the meter's load is not exactly 3.3 V. To try another value, stop the clock, `reset()`, change mem[0x20] and run again.

### The DAC, without a meter

After `run(mem, 10)` above, count the ones on `uo[7]` over 256 clocks; the count equals the value:

```python
ones = 0
for _ in range(128):                       # 128 steps of JCC 4, two clocks each
    for _ in range(2):
        tt.ui_in.value = 0xC4
        tt.clock_project_once()
        ones += int(tt.uo_out.value) >> 7
print(ones)                                # 128
```

### A melody

The CPU can play the first line of "Mary Had a Little Lamb" (E D C D E E E, D D D, E G G) on the DAC. Program and song fill the 64 bytes exactly:

```
00: 64 BE 1F 65 A2 5F DE 1F 40 61 80 60 83 1F 3F BF
10: 1F 7E 60 D2 62 60 A2 CD BF 60 D9 60 DB C0 DE FF
20: 01 02 00 00 3C 9D 23 A8 08 B2 23 A8 3C 9D 3C 9D
30: 3C 3A 23 A8 23 A8 23 50 3C 9D 5C 8A 5C 15 00 00
```

| Address | Contents |
|---|---|
| 0x00-0x1E | the program |
| 0x1F-0x21 | the constants 0xFF, 0x01, 0x02 |
| 0x22 | the half-period counter |
| 0x24-0x3D | the song, two bytes a note: 256 minus the delay passes per half period, 256 minus the number of half periods |
| 0x3E | the delay of the note playing |
| 0x3F | the DAC |

How it plays:
- **The square wave.** Each half period the program stores NOT (the DAC byte) to address 63, so the DAC goes between 0 and 255. At 0 the pin is low. At 255 it is high but for one clock in 256. The sound is a square wave.
- **The pitch.** A half period is 6k + 38 clocks for a delay of k passes.
- **The next note.** It is read by adding 2 to the address fields of the two `ADD` instructions at 0x00 and 0x03.
- **Between notes.** The DAC is 0 for 3,147 clocks (7.9 ms at 400 kHz), so repeated notes are heard as separate notes.
- **The end.** After the last note the program reads 0x3E and 0x3F as one more note. The DAC byte is 0 in the gap, and a count of 0 ends the song: the program stops in a loop at 0x1E.

```
00  ADD song      acc = 256 - k (the address field is the song pointer)
01  STA hv
02  NOR allones
03  ADD song+1    acc = 256 - n
04  STA nv
05  ADD allones   carry = (n' != 0)
06  JCC 1E        end of the song
07  NOR allones
08  ADD 00
09  ADD two
0A  STA 00        the next note's first byte
0B  ADD one
0C  STA 03        and its second
0D  NOR allones   half period: acc = 0
0E  NOR 3F        acc = NOT dac
0F  STA 3F        dac = 0 or 255
10  NOR allones
11  ADD hv
12  ADD one       delay: count up to 256
13  JCC 12
14  ADD nv        (acc is 0 here)
15  ADD one
16  STA nv
17  JCC 0D        more half periods
18  STA 3F        dac = 0 (acc is 0): the gap
19  ADD one       256 passes
1A  JCC 19
1B  ADD one       and 256 more
1C  JCC 1B
1D  JCC 00        next note
1E  JCC 1E        the end
```

| Note | Pitch at a 400 kHz clock | Half period | Half periods (quarter / half note) |
|---|---|---|---|
| C3 (130.81 Hz) | 131.06 Hz, +3.3 cents | 1,526 clocks | 78 |
| D3 (146.83 Hz) | 146.63 Hz, -2.4 cents | 1,364 clocks | 88 / 176 |
| E3 (164.81 Hz) | 164.74 Hz, -0.7 cents | 1,214 clocks | 99 / 198 |
| G3 (196.00 Hz) | 195.69 Hz, -2.7 cents | 1,022 clocks | 118 / 235 |

**The clock.** At a 400 kHz clock a quarter note lasts 0.3 s and the line lasts 4.9 s (1,961,965 clocks). Pitch and tempo both scale with the clock: at 200 kHz the same bytes play an octave lower and half as fast. The MicroPython loop above manages a few thousand steps a second, so it is far too slow for sound. The memory has to be served by a program that keeps up with the clock: about 160,000 steps a second at 400 kHz. That can be a C loop on the RP2040 that does what `run()` does, or a PIO (programmable I/O) state machine with DMA (direct memory access) for the lookup. At 125 MHz the RP2040 has about 310 of its cycles per tile clock at 400 kHz. That host loop is not part of this repository and has not been run on a board.

**Listening.** Put a 1 kOhm resistor from `uo[7]` to a 22 nF capacitor to ground (a 7.2 kHz low-pass), then a 10 uF capacitor in series from that node to the input of a small amplifier or powered speaker. Headphones straight on that node through the 10 uF capacitor should be quiet but audible, and a piezo buzzer from `uo[7]` to ground should also play it. None of this has been tried on hardware yet.

**What was checked, in simulation.** cocotb runs the whole song on the RTL and on REDA's gate-level netlist. Every DAC load matches a clock-exact model of the program, and `uo[7]` is compared with the DAC's register model on every clock. `test/melody_wav.py` turns the recorded `uo[7]` stream (1,961,965 clocks) into what the 1 kOhm / 22 nF filter gives, writes [docs/audio/melody.wav](audio/melody.wav) at 48 kHz, and finds each note's pitch with an FFT. The notes read E3 D3 C3 D3 E3 E3 E3 D3 D3 D3 E3 G3 G3, each within 4 cents.

![Spectrogram of the melody](images/melody-spectrogram.png)

*Spectrogram of the filtered `uo[7]` stream of the gate-level run at a 400 kHz clock: the 13 notes, their fundamentals and odd harmonics, and the gaps between them.*

### The CPU

GCD of 48 and 18 with the MCPU instructions only; a at 0x20, b at 0x21, the result ends in b:

```python
mem = [0] * 64
mem[:14] = [0x3E, 0x21, 0x7F, 0x60, 0xC9, 0xA0, 0x7E, 0xCD, 0xC0, 0x3D, 0x7F, 0xA1, 0xC0, 0xCD]
mem[0x20], mem[0x21] = 48, 18
mem[0x3D], mem[0x3E], mem[0x3F] = 0x00, 0xFF, 0x01
reset()
run(mem, 2000)
print(mem[0x21])                           # 6
```

The program ends in a loop at address 13. GCD(48, 18) takes 84 steps and GCD(126, 124) 1,010, as on MCPU8. In MicroPython the loop should manage a few thousand steps per second (an estimate, not measured).

Tests to try, all checked in the cocotb tests on both the RTL and the gate-level netlist. In every test the DAC output is compared on every clock with a model of the DAC's registers.

1. **Reset.** Hold `rst_n` low for three clocks and release it: `uo_out` reads 0x00 (DAC 0, WR 0, address 0). One clock later it reads 0x00.
2. **DAC value.** The DAC program above with 0, 1, 64, 128, 200, 255 and 0x5A: mem[63] ends as the value, and two consecutive windows of 256 clocks each hold exactly that many ones on `uo[7]`.
3. **DAC at 128.** The output alternates on every clock.
4. **Ramp.** A program adds 0x20 to a byte and stores it to 63 until it wraps: the DAC takes 0x20, 0x40, ..., 0xE0, then 0x00.
5. **Reset clears the DAC.** Load 200, reset: `uo[7]` stays 0 for 300 clocks.
6. **GCD** for (126, 124), (48, 18), (200, 75), (13, 7) and (255, 85): b ends as 2, 6, 25, 1 and 85, a ends as 0.
7. **Fibonacci.** `3E 60 B0 61 C6 C5 A2 3E 61 A0 3E 62 A1 C0` with mem[0x20] = 0, mem[0x21] = 1 and the constants: the stores to 0x30 are 0, 1, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144, then the program stops at address 5.
8. **Program load.** Run part of GCD, write the Fibonacci program into the same array, pulse `rst_n`: the Fibonacci sequence comes out.
9. **Each instruction alone**: NOR, ADD with and without carry, STA with WR on the pins and acc[7] in the store phase, JCC taken and not taken.
10. **Melody.** The melody program above with two half periods a note: every DAC load at the clock the model gives. The whole song runs with `MELODY=full` (see above).

## External hardware

The demo board's RP2040 serves the memory. For the DAC, a 10 kOhm resistor and a 100 nF capacitor on `uo[7]`, and a meter. For the melody, a 1 kOhm resistor, a 22 nF and a 10 uF capacitor, and an amplifier, powered speaker or headphones; or a piezo buzzer.

## Results

Designed with REDA on Robutler (https://robutler.ai): synthesis, floorplan, power grid, placement, clock tree, routing,
extraction, timing, DRC and LVS are REDA's own (sky130A, sky130_fd_sc_hd cells), and the GDS is submitted as it came out of
REDA. Tiny Tapeout's precheck is Tiny Tapeout's own.

| Check | Result |
|---|---|
| cocotb tests, RTL | 9 of 9 pass: reset state, GCD of five pairs, program load (GCD, then Fibonacci after a reload and reset), each instruction alone, DAC ones per 256 clocks for seven values, DAC alternation at 128, a ramp program, reset clearing the DAC, the melody program (2 half periods a note); the DAC output checked against a register model on every clock of every test |
| cocotb tests, gate-level netlist of REDA's layout | 9 of 9 pass, the same tests |
| The whole melody (`MELODY=full`), RTL and gate level | pass on both: 1,961,965 clocks, every DAC load as the model gives, the same `uo[7]` stream from RTL and gate level; pitches E3 D3 C3 D3 E3 E3 E3 D3 D3 D3 E3 G3 G3, each within 4 cents |
| cocotb tests, gate level with REDA's SDF delays at ss, tt and ff | 9 of 9 pass at each corner (the whole melody is not run with SDF) |
| Tiny Tapeout precheck (tt-support-tools 21568ef7, local run) | pass, 17 checks, 0 failures, 0 errors (Magic DRC among them) |
| DRC (REDA) | clean, 436 of 436 rule records evaluated |
| LVS (REDA) | match, certified, 2,496 devices |
| Routing | 329 of 329 nets, antenna clean |
| Timing (REDA), 10 ns clock, ss, tt and ff corners, extracted parasitics with crosstalk | met at all three: worst setup +4.278 ns (ss, inputs 2 ns late), worst hold +0.096 ns (ff) |

Timing was run with REDA's timing engine on the routed netlist and its extracted parasitics with crosstalk, at three
corners of the sky130_fd_sc_hd cells, once with the inputs changing at the clock edge and once with them changing 2 ns
after it. One extraction (the kit's nominal wire resistance and capacitance) serves all three corners; the corner sets the
cells' process, supply and temperature. Setup and hold are met at every corner at 10 ns, without a hold-repair step.

| Corner | Setup slack | Hold slack | Setup, inputs 2 ns late | Hold, inputs 2 ns late |
|---|---|---|---|---|
| ss, 100 C, 1.60 V | +5.217 ns | +0.313 ns | +4.278 ns | +0.531 ns |
| tt, 25 C, 1.80 V | +7.642 ns | +0.151 ns | +6.195 ns | +0.269 ns |
| ff, -40 C, 1.95 V | +8.509 ns | +0.096 ns | +6.865 ns | +0.169 ns |

The gate-level tests were also run with the timed cell models and an SDF that REDA wrote for each corner (cell delays,
setup and hold checks, and the wire delays from the extraction, without crosstalk). Icarus applied all of it except the
wire delays between the pins and the first or last cell (0.9 ps at most) and the edge-specific delay arcs of the 14 xor2
and xnor2 cells, which the cell models declare without an edge.

The host gives the inputs a whole clock cycle: `ui_in` is set in the address phase and read at the end of the data phase.

| Area | Value |
|---|---|
| Die (micro tile) | 70.38 x 51.68 um (3,637 um2), core 64.86 x 46.24 um (2,999 um2), 17 rows |
| Standard cells | 302 after synthesis (2,177 um2); 520 placed instances with taps, decaps and fill; logic, flops and clock buffers 2,382 um2, 79.4 % of the core |
| Flip-flops | 43: the CPU's 26 (8 accumulator, 1 carry, 6 program counter, 6 address, 3 state, 1 phase, 1 store phase) and the DAC's 17 (8 value, 8 sum, 1 output) |
| Power grid | met2 VPWR and VGND pairs at each end of the core, four met3 stripes as the power pins |

## Figures

![MCPU8 DAC layout](images/mcpu8dac-layout.png)

*Layout of the micro tile (70.38 x 51.68 um) as REDA made it, in REDA's layout view.*
