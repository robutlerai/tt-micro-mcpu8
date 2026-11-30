![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg)

# MCPU8 DAC: 8-bit CPU with a sigma-delta DAC

A Tiny Tapeout micro tile holding a complete 8-bit CPU: MCPU by Tim Böscke, with four instructions (NOR, ADD, STA, JCC), an 8-bit accumulator with carry and a 6-bit program counter. Its 64-byte memory is served over the pins by the demo board's microcontroller, so loading a program is writing 64 bytes and pulsing reset. A store to address 63 sets a first-order sigma-delta DAC whose pulse-density output has its own pin, uo[7]; one resistor and one capacitor turn it into a voltage. The datasheet has a block diagram, bus timing diagrams, waveforms from simulation, a MicroPython host loop, a DAC test with expected voltages, and expected results.

**It plays a tune.** A 64-byte program plays the first line of "Mary Had a Little Lamb" on the DAC: with a 1 kOhm resistor and a 22 nF capacitor on uo[7] and a small amplifier or a piezo buzzer, you hear it. The CPU computes the whole tune (note sequence, pitch and timing); the board only serves its 64 bytes. To play it at speed, [host/mcpu8dac_host.py](host/mcpu8dac_host.py) serves the memory at a paced 400 kHz clock on the current demo board; it is checked in simulation against the RTL and the gate-level netlist and has not yet been run on a board. Listen to the simulated output in [docs/audio/melody.wav](docs/audio/melody.wav) (the whole song, from the gate-level netlist) and see its [spectrogram](docs/images/melody-spectrogram.png).

**Where it comes from.** MCPU is Tim Böscke's minimal CPU for a 32-macrocell CPLD, and he taped out a 6-bit version on Tiny Tapeout in 2022 ([cpldcpu/tinytapeout_mcpu6bit](https://github.com/cpldcpu/tinytapeout_mcpu6bit)). This tile is our 8-bit version for the micro tile's pins, with the sigma-delta DAC, the store phase that carries bit 7, and the melody program added by us.

Designed with REDA on Robutler (https://robutler.ai). The layout is REDA's own and is submitted as a custom GDS. Setup and hold are met at 10 ns at the ss, tt and ff corners in
REDA's timing (extracted parasitics with crosstalk), and the gate-level tests pass with REDA's SDF delays at each corner.

- Datasheet: [docs/info.md](docs/info.md)
- Design: [src/project.v](src/project.v)
- Tests (cocotb, RTL and gate level): [test/](test/)
- Fast hosts for the demo board, a MicroPython one and RP2350 firmware (UF2) checked on REDA's RP2350 twin; neither run on a board yet: [host/](host/)
- Figure sources (block diagram, WaveDrom timing, waveform plots): [docs/figures/](docs/figures/)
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
