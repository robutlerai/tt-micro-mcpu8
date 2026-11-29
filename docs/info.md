## How it works

MCPU8+ is a complete 8-bit CPU in a micro tile. It is MCPU, the minimal CPU Tim Böscke designed to fit a 32-macrocell CPLD, with four more instructions: an 8-bit accumulator with a carry flag, a 6-bit program counter, and a 64-byte memory that holds both the program and its data. The CPU is on the chip. The memory is outside it, in whatever drives the pins: on the Tiny Tapeout demo board that is the RP2040, which keeps the 64 bytes in an array.

**Instructions.** The four MCPU instructions are one byte each: the top two bits are the opcode, the low six bits a memory address `a`.

| Byte | Instruction | Effect | Carry |
|---|---|---|---|
| `00aaaaaa` | NOR a | acc = NOT (acc OR mem[a]) | unchanged |
| `01aaaaaa` | ADD a | acc = acc + mem[a] | the carry out of bit 7 |
| `10aaaaaa` | STA a | mem[a] = acc (not for a = 63, see below) | unchanged |
| `11aaaaaa` | JCC a | if carry is 0, jump to a; otherwise clear carry and go on | cleared when not taken |

The byte `0xBF`, which would be STA 63, is the prefix X. The byte after it selects one of four more instructions:

| Bytes | Instruction | Effect | Carry |
|---|---|---|---|
| `BF 00aaaaaa` | AND a | acc = acc AND mem[a] | unchanged |
| `BF 01aaaaaa` | XOR a | acc = acc XOR mem[a] | unchanged |
| `BF 80` | RCR | rotate right through carry: acc[7] = carry, carry = acc[0], the other bits move down one | acc[0] |
| `BF 11kkkkkk` | LDI k | acc = k, a 6-bit constant (0 to 63) | unchanged |

For RCR the low six bits of the second byte must be 0; other values are reserved.

**Compatibility with MCPU.** NOR, ADD, STA and JCC behave exactly as in MCPU, and so does the bus. The one difference: a program that executes `STA 63` (the byte 0xBF) now gets the prefix instead of a store. Address 63 can still be read as data and can still be the operand of NOR, ADD or JCC. MCPU programs that never store to address 63 run unchanged, step for step: the GCD program below takes the same number of steps as on MCPU8.

**Idioms.** With the constants 0x00, 0xFF and 0x01 kept in memory: `NOR allones` clears the accumulator, `NOR zero` inverts it, `NOR zero; ADD one` negates, and `JCC` right after a `JCC` that was not taken always jumps. The new instructions add:
- `LDI k` loads a small constant without touching the carry.
- `JCC next` (a JCC to the following address) clears the carry wherever it goes, so `JCC next; RCR` is a logical shift right.
- `STA t; ADD t` is a shift left with the top bit in the carry.
- `AND` and `XOR` mask, test and combine bits without a NOR sequence.

**The bus.** The CPU takes two clock cycles per step, a phase flip-flop alternating an address phase and a data phase. All outputs come from flip-flops: `uo_out` is selected by the phase flip-flop, never by the clock.

| Phase | uo_out | What the host does |
|---|---|---|
| Address (first after reset) | `{WR, C, A[5:0]}` | puts mem[A] on `ui_in` before the next rising clock edge |
| Data | the accumulator | if WR was 1 in the address phase, stores it: mem[A] = uo_out |

WR is 1 only in the address phase of a store (STA), where A is the store's target. C is the carry flag. After reset the CPU is in an address phase with A = 0 and the accumulator and carry at 0.

**Steps per instruction.** One step is one address phase and one data phase:
- NOR, ADD and STA take 2 steps: the fetch, then the operand.
- JCC takes 1 step when taken and 2 when not taken. The second step shows the jump target on the bus and stores nothing.
- RCR and LDI take 2 steps: the prefix, then the second byte.
- AND and XOR take 3 steps: the prefix, the second byte, then the operand.

**Loading a program.** The program is whatever the host holds in its 64 bytes. To load one, write the bytes into the host's array and pulse `rst_n`; the CPU starts at address 0. A program can also be changed while it runs, and the host sees every store, so any address it watches works as an output port and any byte it updates works as an input port.

## How to test

On the Tiny Tapeout demo board, with the demo board's MicroPython SDK, the RP2040 is the memory and the clock. Select the project, stop the automatic clock, then:

```python
mem = [0] * 64
# Popcount: counts the ones in the byte at 0x20 with RCR; the count ends at 0x21
prog = [0xBF, 0xC0, 0xA1, 0xBF, 0xC8, 0xA2, 0x3E, 0x60, 0xBF, 0x80, 0xA0, 0xD0,
        0x3E, 0x61, 0x7F, 0xA1, 0x3E, 0x62, 0x7E, 0xA2, 0x7E, 0xD7, 0xC6, 0xD7]
mem[:len(prog)] = prog
mem[0x20] = 0xA5
mem[0x3D], mem[0x3E], mem[0x3F] = 0x00, 0xFF, 0x01   # zero, all ones, one

tt.clock_project_stop()
tt.reset_project(True)
for _ in range(3):
    tt.clock_project_once()
tt.reset_project(False)

for _ in range(400):
    v = int(tt.uo_out.value)          # address phase: {WR, C, A}
    a, wr = v & 0x3F, v >> 7
    tt.ui_in.value = mem[a]
    tt.clock_project_once()
    acc = int(tt.uo_out.value)        # data phase: the accumulator
    if wr:
        mem[a] = acc
    tt.clock_project_once()

print(mem[0x21])   # 4
```

The program in assembly, with the byte addresses:

```
 0  LDI 0         BF C0
 2  STA n         A1      n = 0
 3  LDI 8         BF C8
 5  STA k         A2      k = 8
 6  NOR allones   3E      loop: acc = 0
 7  ADD x         60      acc = x, carry 0
 8  RCR           BF 80   carry = bit 0 of x, acc = x >> 1
10  STA x         A0
11  JCC 16        D0      bit was 0: skip; bit was 1: carry cleared, go on
12  NOR allones   3E
13  ADD n         61
14  ADD one       7F
15  STA n         A1      n = n + 1
16  NOR allones   3E      skip:
17  ADD k         62
18  ADD allones   7E      k - 1
19  STA k         A2
20  ADD allones   7E      carry = (k != 0)
21  JCC 23        D7      k = 0: done
22  JCC 6         C6      always taken (carry was just cleared)
23  JCC 23        D7      end: loop here
```

The program ends in a loop at address 23, so after enough steps the address phase shows 23 every time. Popcount takes 184 steps for 0x00 and 256 for 0xFF (220 for 0xA5). In MicroPython the loop above should manage a few thousand steps per second (an estimate, not measured). A PIO (the RP2040's programmable I/O) state machine serving the array would be much faster; the chip's own limit is far above either.

Tests to try, all checked in the cocotb tests on both the RTL and the gate-level netlist:

1. **Reset.** Hold `rst_n` low for three clocks and release it: `uo_out` reads 0x00 (address 0, WR 0, C 0). One clock later it reads 0x00 (the accumulator).
2. **Popcount.** The program above for 0x00, 0x01, 0x80, 0xA5, 0xFF, 0x3C and 0x7E: mem[0x21] ends as 0, 1, 1, 4, 8, 4 and 6.
3. **GCD**, with the MCPU instructions only: load `3E 21 7F 60 C9 A0 7E CD C0 3D 7F A1 C0 CD` with a at 0x20, b at 0x21 and the three constants. For (126, 124), (48, 18), (200, 75), (13, 7) and (255, 85), b ends as 2, 6, 25, 1 and 85, a ends as 0, and the program stops in a loop at address 13. GCD(48, 18) takes 84 steps, GCD(126, 124) 1,010, the same as on MCPU8.
4. **Fibonacci**, MCPU instructions only: `3E 60 B0 61 C6 C5 A2 3E 61 A0 3E 62 A1 C0` with mem[0x20] = 0, mem[0x21] = 1 and the constants. The stores to 0x30 are 0, 1, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144, then the program stops at address 5.
5. **Program load.** Run part of the GCD program, write the Fibonacci program into the same array, pulse `rst_n`: the Fibonacci sequence comes out as in test 4.
6. **Checksum.** XOR of five bytes with LDI, XOR and AND, then the high nibble by four RCRs.
7. **Each instruction alone**:
   - NOR, ADD with and without carry, STA with WR on the pins, JCC taken and not taken.
   - AND and XOR keep the carry.
   - Nine RCRs bring the accumulator and carry back to where they started.
   - LDI loads 0, 0x2A and 0x3F and keeps the carry.
   - The prefix byte never stores: WR stays 0 and mem[63] keeps its value.

## External hardware

None besides the demo board: its RP2040 serves the memory. Any microcontroller with 8 outputs, 8 inputs and 2 more outputs for the clock and reset can do the same.

## Results

Designed with REDA on Robutler (https://robutler.ai): synthesis, floorplan, power grid, placement, clock tree, routing,
extraction, timing, DRC and LVS are REDA's own (sky130A, sky130_fd_sc_hd cells), and the GDS is submitted as it came out of
REDA. Tiny Tapeout's precheck is Tiny Tapeout's own.

| Check | Result |
|---|---|
| cocotb tests, RTL | 10 of 10 pass: reset state, GCD of five pairs, program load (GCD, then Fibonacci after a reload and reset), the MCPU instructions alone, AND and XOR, RCR, LDI, the prefix never storing, popcount of seven bytes, an XOR checksum |
| cocotb tests, gate-level netlist of REDA's layout | 10 of 10 pass, the same tests |
| cocotb tests, gate level with REDA's SDF delays at ss, tt and ff | 10 of 10 pass at each corner |
| Tiny Tapeout precheck (tt-support-tools 21568ef7, local run) | pass, 17 checks, 0 failures, 0 errors; Magic DRC count 0 |
| DRC (REDA) | clean, 436 of 436 rule records evaluated |
| LVS (REDA) | match, certified, 2,034 devices |
| Routing | 295 of 295 nets, antenna clean |
| Timing (REDA), 10 ns clock, ss, tt and ff corners, extracted parasitics with crosstalk | met at all three: worst setup +4.017 ns (ss, inputs 2 ns late), worst hold +0.144 ns (ff) |

Timing was run with REDA's timing engine on the routed netlist and its extracted parasitics with crosstalk, at three
corners of the sky130_fd_sc_hd cells, once with the inputs changing at the clock edge and once with them changing 2 ns
after it. One extraction (the kit's nominal wire resistance and capacitance) serves all three corners; the corner sets the
cells' process, supply and temperature. Setup and hold are met at every corner at 10 ns, without a hold-repair step.

| Corner | Setup slack | Hold slack | Setup, inputs 2 ns late | Hold, inputs 2 ns late |
|---|---|---|---|---|
| ss, 100 C, 1.60 V | +4.590 ns | +0.461 ns | +4.017 ns | +0.838 ns |
| tt, 25 C, 1.80 V | +7.313 ns | +0.234 ns | +5.978 ns | +0.434 ns |
| ff, -40 C, 1.95 V | +8.321 ns | +0.144 ns | +6.745 ns | +0.278 ns |

The gate-level tests were also run with the timed cell models and an SDF that REDA wrote for each corner (cell delays,
setup and hold checks, and the wire delays from the extraction, without crosstalk). Icarus applied all of it except the
wire delays between the pins and the first or last cell (1.3 ps at most) and the edge-specific delay arcs of the 5 xor2
and xnor2 cells, which the cell models declare without an edge.

The host gives the inputs a whole clock cycle: `ui_in` is set in the address phase and read at the end of the data phase.

| Area | Value |
|---|---|
| Die (micro tile) | 70.38 x 51.68 um (3,637 um2), core 64.86 x 46.24 um (2,999 um2), 17 rows |
| Standard cells | 268 after synthesis (1,767 um2); 537 placed instances with taps, decaps and fill; logic, flops and clock buffers 1,993 um2, 66.5 % of the core |
| Flip-flops | 26 (8 accumulator, 1 carry, 6 program counter, 6 address, 3 state, 1 phase, 1 prefix) |
| Power grid | met2 VPWR and VGND pairs at each end of the core, four met3 stripes as the power pins |

## Figures

![MCPU8+ layout](images/mcpu8p-layout.png)

*Layout of the micro tile (70.38 x 51.68 um) as REDA made it, in REDA's layout view.*
