## How it works

MCPU8 is a complete 8-bit CPU in a micro tile. It is MCPU, the minimal CPU Tim Böscke designed to fit a 32-macrocell CPLD: four instructions, an 8-bit accumulator with a carry flag, a 6-bit program counter, and a 64-byte memory that holds both the program and its data. The CPU is on the chip. The memory is outside it, in whatever drives the pins: on the Tiny Tapeout demo board that is the RP2040, which keeps the 64 bytes in an array.

**Instructions.** Each instruction is one byte: the top two bits are the opcode, the low six bits a memory address `a`.

| Byte | Instruction | Effect |
|---|---|---|
| `00aaaaaa` | NOR a | acc = NOT (acc OR mem[a]) |
| `01aaaaaa` | ADD a | acc = acc + mem[a]; carry = the carry out of bit 7 |
| `10aaaaaa` | STA a | mem[a] = acc |
| `11aaaaaa` | JCC a | if carry is 0, jump to a; otherwise clear carry and go on |

The other operations come from short sequences. With the constants 0x00, 0xFF and 0x01 kept in memory: `NOR allones` clears the accumulator, `NOR zero` inverts it, `NOR allones; ADD x` loads x, `NOR zero; ADD one` negates, and `JCC` right after a `JCC` that was not taken always jumps. Subtraction, comparison, loops, multiplication and table lookups follow from these.

**The bus.** The CPU takes two clock cycles per step, a phase flip-flop alternating an address phase and a data phase. All outputs come from flip-flops: `uo_out` is selected by the phase flip-flop, never by the clock.

| Phase | uo_out | What the host does |
|---|---|---|
| Address (first after reset) | `{WR, C, A[5:0]}` | puts mem[A] on `ui_in` before the next rising clock edge |
| Data | the accumulator | if WR was 1 in the address phase, stores it: mem[A] = uo_out |

WR is 1 only in the address phase of a store (STA), where A is the store's target. C is the carry flag. After reset the CPU is in an address phase with A = 0 and the accumulator and carry at 0. One CPU step is: fetch (the instruction's address phase and data phase), then for NOR, ADD and STA one more step for the operand, or for a JCC that is not taken one more step to clear the carry.

**Loading a program.** The program is whatever the host holds in its 64 bytes. To load one, write the bytes into the host's array and pulse `rst_n`; the CPU starts at address 0. A program can also be changed while it runs, and the host sees every store, so any address it watches works as an output port and any byte it updates works as an input port.

## How to test

On the Tiny Tapeout demo board, with the demo board's MicroPython SDK, the RP2040 is the memory and the clock. Select the project, stop the automatic clock, then:

```python
mem = [0] * 64
# GCD of 48 and 18 by repeated subtraction; a at 0x20, b at 0x21, the result ends in b
prog = [0x3E, 0x21, 0x7F, 0x60, 0xC9, 0xA0, 0x7E, 0xCD, 0xC0, 0x3D, 0x7F, 0xA1, 0xC0, 0xCD]
mem[:len(prog)] = prog
mem[0x20], mem[0x21] = 48, 18
mem[0x3D], mem[0x3E], mem[0x3F] = 0x00, 0xFF, 0x01   # zero, all ones, one

tt.clock_project_stop()
tt.reset_project(True)
for _ in range(3):
    tt.clock_project_once()
tt.reset_project(False)

for _ in range(2000):
    v = int(tt.uo_out.value)          # address phase: {WR, C, A}
    a, wr = v & 0x3F, v >> 7
    tt.ui_in.value = mem[a]
    tt.clock_project_once()
    acc = int(tt.uo_out.value)        # data phase: the accumulator
    if wr:
        mem[a] = acc
    tt.clock_project_once()

print(mem[0x21])   # 6
```

The program ends in a loop at address 13 (`JCC 13`), so after enough steps the address phase shows 13 every time. GCD(48, 18) takes 84 steps; GCD(126, 124) takes 1,010. In MicroPython the loop above should manage a few thousand steps per second (an estimate, not measured). A PIO (the RP2040's programmable I/O) state machine serving the array would be much faster; the chip's own limit is far above either.

Tests to try, all checked in the cocotb tests on both the RTL and the gate-level netlist:

1. **Reset.** Hold `rst_n` low for three clocks and release it: `uo_out` reads 0x00 (address 0, WR 0, C 0). One clock later it reads 0x00 (the accumulator).
2. **GCD.** The program above with (126, 124), (48, 18), (200, 75), (13, 7) and (255, 85): b ends as 2, 6, 25, 1 and 85, and a ends as 0.
3. **Fibonacci.** Load this program, set mem[0x20] = 0 and mem[0x21] = 1 and the three constants, and record every store to address 0x30: `3E 60 B0 61 C6 C5 A2 3E 61 A0 3E 62 A1 C0`. The stores are 0, 1, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144, then the program stops in a loop at address 5 because the next sum overflows eight bits.
4. **Program load.** Run part of the GCD program, write the Fibonacci program into the same array, pulse `rst_n`: the Fibonacci sequence comes out as in test 3.

## External hardware

None besides the demo board: its RP2040 serves the memory. Any microcontroller with 8 outputs, 8 inputs and 2 more outputs for the clock and reset can do the same.

## Results

Designed with REDA on Robutler (https://robutler.ai): synthesis, floorplan, power grid, placement, clock tree, routing,
extraction, timing, DRC and LVS are REDA's own (sky130A, sky130_fd_sc_hd cells), and the GDS is submitted as it came out of
REDA. Tiny Tapeout's precheck is Tiny Tapeout's own.

| Check | Result |
|---|---|
| cocotb tests, RTL | 4 of 4 pass (reset state; GCD of five pairs; program load: GCD partly run, then Fibonacci after a reload and reset; each instruction alone, including JCC taken and not taken and the WR flag of a store) |
| cocotb tests, gate-level netlist of REDA's layout | 4 of 4 pass, the same tests |
| cocotb tests, gate level with REDA's SDF delays at ss, tt and ff | 4 of 4 pass at each corner |
| Tiny Tapeout precheck (tt-support-tools 21568ef7, local run) | pass, 17 checks, 0 failures, 0 errors; Magic DRC count 0 |
| DRC (REDA) | clean, 436 of 436 rule records evaluated |
| LVS (REDA) | match, certified, 1,594 devices |
| Routing | 223 of 223 nets, top layer met3, antenna clean |
| Timing (REDA), 10 ns clock, ss, tt and ff corners, extracted parasitics with crosstalk | met at all three: worst setup +4.177 ns (ss, inputs 2 ns late), worst hold +0.111 ns (ff) |

Timing was run with REDA's timing engine on the routed netlist and its extracted parasitics with crosstalk, at three
corners of the sky130_fd_sc_hd cells, once with the inputs changing at the clock edge and once with them changing 2 ns
after it. One extraction (the kit's nominal wire resistance and capacitance) serves all three corners; the corner sets the
cells' process, supply and temperature. Setup and hold are met at every corner at 10 ns, without a hold-repair step.

| Corner | Setup slack | Hold slack | Setup, inputs 2 ns late | Hold, inputs 2 ns late |
|---|---|---|---|---|
| ss, 100 C, 1.60 V | +5.421 ns | +0.332 ns | +4.177 ns | +0.835 ns |
| tt, 25 C, 1.80 V | +7.725 ns | +0.168 ns | +6.112 ns | +0.427 ns |
| ff, -40 C, 1.95 V | +8.563 ns | +0.111 ns | +6.809 ns | +0.275 ns |

The gate-level tests were also run with the timed cell models and an SDF that REDA wrote for each corner (cell delays,
setup and hold checks, and the wire delays from the extraction, without crosstalk). Icarus applied all of it except the
wire delays between the pins and the first or last cell (1.2 ps at most) and the edge-specific delay arcs of the 9 xor2 and xnor2 cells, which
the cell models declare without an edge.

The host gives the inputs a whole clock cycle: `ui_in` is set in the address phase and read at the end of the data phase.

| Area | Value |
|---|---|
| Die (micro tile) | 70.38 x 51.68 um (3,637 um2), core 64.86 x 46.24 um (2,999 um2), 17 rows |
| Standard cells | 202 after synthesis (1,381 um2); 486 placed instances with taps, decaps and fill; logic, flops and clock buffers 1,518 um2, 50.6 % of the core |
| Flip-flops | 25 (8 accumulator, 1 carry, 6 program counter, 6 address, 3 state, 1 phase) |
| Power grid | met2 VPWR and VGND pairs at each end of the core, four met3 stripes as the power pins |

## Figures

![MCPU8 layout](images/mcpu8-layout.png)

*Layout of the micro tile (70.38 x 51.68 um) as REDA made it, in REDA's layout view.*
