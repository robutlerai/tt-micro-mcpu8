# The fast host

Two hosts serve the tile's memory at a 400 kHz clock. `mcpu8dac_host.py` (below) runs on the board's MicroPython. [uf2/](uf2/) is RP2350 firmware that replaces MicroPython; it has run on REDA's RP2350 twin coupled to the tile ([twin/](twin/)). Neither has run on a board.

`mcpu8dac_host.py` serves MCPU8 DAC's 64-byte memory from the Tiny Tapeout demo board (TTDB v3, RP2350B) fast enough
for the melody: a 400 kHz tile clock, every clock paced off the RP2350's microsecond timer. It is MicroPython; its loop is
a viper function, which MicroPython compiles to machine code.

**It has not been run on a board.** What has been checked, and where:

- `test/test.py`, tests `test_host_gcd` and `test_host_melody_short` (and `test_host_melody_full` with `MELODY=full`):
  this file runs under CPython against the RTL and the gate-level netlist, with the RP2350 registers it uses modelled
  in the test. The tile's output matches the clock-exact model on every clock, every rising clock edge comes after its
  deadline by less than 1 us plus one 40 ns register access, and the latest edge the program reports is 0.5 us.
- `budget/`: the cycle budget, counted from the Thumb-2 code that mpy-cross makes of `serve()`. The longest path through
  one tile clock is 124 instructions; at 2 cycles an instruction, plus extra for taken branches and the timer read, that
  is at most 268 cycles. One clock at 400 kHz is 375 cycles of the RP2350's default 150 MHz.

Copy the file to the board (for example `mpremote cp mcpu8dac_host.py :`), then at the REPL:

```python
import mcpu8dac_host as h
# select the project first, as for any other project
mem, clocks, late_us = h.play(mem)    # mem: the 64 bytes, for example the melody image in docs/info.md
```
