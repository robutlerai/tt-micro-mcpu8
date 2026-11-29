![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg)

# MCPU8 DAC: 8-bit CPU with a sigma-delta DAC

A Tiny Tapeout micro tile holding a complete 8-bit CPU: MCPU by Tim Böscke, with four instructions (NOR, ADD, STA, JCC), an 8-bit accumulator with carry and a 6-bit program counter. Its 64-byte memory is served over the pins by the demo board's RP2040, so loading a program is writing 64 bytes and pulsing reset. A store to address 63 sets a first-order sigma-delta DAC whose pulse-density output has its own pin, uo[7]; one resistor and one capacitor turn it into a voltage. The datasheet has the bus, a MicroPython host loop, a DAC test with expected voltages, and expected results.

Designed with REDA on Robutler (https://robutler.ai). The layout is REDA's own and is submitted as a custom GDS. Setup and hold are met at 10 ns at the ss, tt and ff corners in
REDA's timing (extracted parasitics with crosstalk), and the gate-level tests pass with REDA's SDF delays at each corner.

- Datasheet: [docs/info.md](docs/info.md)
- Design: [src/project.v](src/project.v)
- Tests (cocotb, RTL and gate level): [test/](test/)
- Credits and licences: [NOTICE](NOTICE)

Tile size: micro (clk, rst_n, ui_in and uo_out only). Shuttle: Tiny Tapeout SKY 26e.

## Running the tests

```sh
cd test
pip install -r requirements.txt
make            # RTL
```

The gate-level test runs locally on REDA's netlist: `cp ../gl/tt_um_robutler_mcpu8dac.v gate_level_netlist.v && make GATES=yes` (needs `PDK_ROOT` with sky130A).

## About Tiny Tapeout

Tiny Tapeout makes it easy and cheap to get small digital and analog designs manufactured on a real chip. See https://tinytapeout.com.
