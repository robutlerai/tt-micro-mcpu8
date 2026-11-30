# Figure sources

The PNG files in `docs/images` that the datasheet shows are made from these sources.

- `block-diagram.svg`: the block diagram, drawn by hand from `src/project.v`.
- `bus-add.json`, `bus-sta.json`, `bus-jcc.json`: the bus timing diagrams, in WaveDrom format. Render each with
  wavedrom-cli 3.2.0: `wavedrom-cli -i bus-add.json -s bus-add.svg`.
- `render.mjs`: turns each SVG into a PNG at twice its size in headless Chromium (Playwright 1.60.0):
  `node render.mjs <out dir> block-diagram.svg bus-add.svg ...`.
- `waves.py`: draws `wave-reset-rtl.png`, `wave-reset-gl.png`, `wave-dac.png` and `wave-melody.png` from the VCD files of
  one cocotb run of `test_reset_state`, `test_dac_alternates_at_half`, `test_dac_ramp` and `test_host_melody_short`, on
  the RTL and on the gate-level netlist (see its header). It also prints the RTL-against-gate-level checks the datasheet
  quotes. Needs numpy and matplotlib.
