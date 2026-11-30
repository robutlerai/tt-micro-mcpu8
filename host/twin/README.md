# The UF2 on REDA's RP2350 twin, coupled to the tile

This is the run that checks `host/uf2/mcpu8dac-host.uf2` before it goes on a board. **Nothing here has run on a board.**

## What ran

- **The MCU.** REDA's RP2350 twin, as an RP2350B, the ETR demo board's package. It ran the UF2 from
  the boot ROM onward: the IMAGE_DEF in flash, the firmware's clock bring-up (crystal, PLL_SYS at 150 MHz), the pads and
  the SIO. The UF2 was configured with placeholder mux values (`configure.py --count 5 --subtile-addr 2 --subtile-bits
  2`): there is no chip mux in this run, so those values only show up as levels and pulses on the twin's pins.
- **The tile.** `tile_pipe.v` in Icarus: the RTL (`src/project.v`), and in a second run the gate-level netlist
  (`gl/tt_um_robutler_mcpu8dac.v` with the sky130_fd_sc_hd functional models and unit delays).
- **The coupling.** A harness in REDA runs the twin in slices of 48 instructions and walks the twin's log of GPIO output
  changes in order. At each rising edge of GPIO 16 (the project clock) it sends the tile rst_n (GPIO 14) and ui_in
  (GPIO 17 to 24, as they were at that edge) over a pipe, reads `uo_out` back, and drives GPIO 33 to 40 with it. The
  firmware reads `uo_out` half a tile clock after the rising edge (187 clk_sys cycles), and a slice is 48 instructions,
  so the firmware always reads the tile's new outputs.

## Results

| | RTL | Gate level |
|---|---|---|
| Stop | the LED went off: the melody ended | the same |
| Tile clocks after reset | 1,961,965, the clock-exact model's count | 1,961,965 |
| `uo[7]` on every clock | equal to the model (`check.py`, `test/melody.py`) | equal to the model, and byte-identical to the RTL run |
| Clock period, in 150 MHz cycles | 372 to 381, mean 375.000 (400.000 kHz) | the same edges, cycle for cycle |
| From the first to the last tile clock | 4.904910 s of twin time | the same |
| Pitches from `uo[7]` (`test/melody_wav.py`) | E3 D3 C3 D3 E3 E3 E3 D3 D3 D3 E3 G3 G3, each within 3.4 cents | the same bitstream |
| Wall time | 382 s | 584 s |

- The spread of the period (372 to 381 cycles, at most 6 cycles or 40 ns from 375) comes from the firmware's polling of
  SysTick: each rising edge lands on the first poll after its deadline. The deadlines themselves are exact, so no error
  adds up: the mean is 375.000 cycles.
- Project select, on the pins (`rtl/events.txt`, times from power-on): uio[0] = 0 and uio[1] = 1 (subtile address 2) at
  once; mux nrst low, then high at 10.0 ms; 5 pulses on inc; ena high at 30.0 ms. Then the tile reset at 40.0 ms. The
  LED is on from 40.0 ms to 4,944.9 ms.

![Spectrogram of the twin's uo\[7\]](twin-spectrogram.png)

## Files

- `tile_pipe.v`: the tile end of the pipe, one line in (`<rst_n> <ui_in hex>`) and one line out (`uo_out` hex) per
  rising edge.
- `check.py <out dir> <test dir>`: compares a run's `uo7.bin` with the model, counts the periods, lists the select pins.
- `rtl/`, `gl/`: each run's `report.txt` (the harness's summary), `check.txt`, `events.txt` (mux control pins, project
  reset and LED, with the cycle of each change), and the SHA-256 of `uo7.bin` (one byte a clock) and `edges.bin` (the
  cycle of every rising edge), which are 2 MB and 16 MB and not kept here. `rtl/melody_pitch.txt` is `melody_wav.py`'s
  table for the run.
- The harness itself is part of REDA (it links the twin's crate).
