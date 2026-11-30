# The memory host as RP2350 firmware (UF2)

`mcpu8dac-host.uf2` is bare-metal firmware for the RP2350B of the Tiny Tapeout ETR demo board (v3). It selects the
project on the chip's mux, resets the tile, and serves MCPU8 DAC's 64-byte memory at a 400 kHz tile clock, so the CPU
on the chip plays the melody on `uo[7]`. The source is `src/main.rs` (Rust, no_std, no dependencies).

**It has not been run on a board.** It has run on REDA's RP2350 twin with the twin's pins coupled to the tile's RTL in
Icarus; that run and its results are in [../twin/](../twin/).

**Flashing it replaces the board's MicroPython firmware.** To go back, flash the Tiny Tapeout MicroPython UF2 again
(from the releases of github.com/TinyTapeout/tt-micropython-firmware).

## Steps

1. **Configure it for the shuttle.** The firmware selects the project the way the board's MicroPython does
   (`project_mux.py` in tt-micropython-firmware): a micro tile is a subtile, so it needs the project's mux address and
   its subtile address and width. Tiny Tapeout publishes them in the shuttle's project index once the chip exists:

   ```sh
   curl -o ttsky26e.json "https://index.tinytapeout.com/ttsky26e.json?fields=address,subtile_addr,subtile_addr_bits"
   python3 configure.py mcpu8dac-host.uf2 mcpu8dac-host-ttsky26e.uf2 --index ttsky26e.json
   ```

   Or read them on the board's MicroPython before flashing, with the project selected as usual, and pass them by hand:

   ```python
   d = tt.shuttle.tt_um_robutler_mcpu8dac
   print(d.count, d.subtile_address, d.subtile_bits)
   ```

   ```sh
   python3 configure.py mcpu8dac-host.uf2 mcpu8dac-host-ttsky26e.uf2 --count <count> --subtile-addr <addr> --subtile-bits <bits>
   ```

   The UF2 as built is not configured: it blinks the LED fast and plays nothing.
2. **Prepare the board.** Set all `ui_in` DIP switches off, as for any project the RP2350 drives. Wire the listening
   circuit of the datasheet to `uo[7]` (1 kOhm and 22 nF, then 10 uF to an amplifier or powered speaker).
3. **Flash it.** Hold the RP2350's BOOTSEL button while you plug in the USB cable (or while you press the board's
   reset). A drive called `RP2350` appears; copy `mcpu8dac-host-ttsky26e.uf2` onto it. The board restarts into the
   firmware.
4. **Listen.** The LED (GPIO 11) is on while the melody plays (4.9 s). After a second's pause it plays again.

## What it does

The firmware's header comment in `src/main.rs` lists every step and register. In short:

- Clocks: the 12 MHz crystal, PLL_SYS at 150 MHz, clk_sys from it; SysTick counts clk_sys and paces the tile clock to the
  cycle: 375 cycles a clock at 400 kHz.
- Pins as in the board's MicroPython (`gpio_map_dbv3.py`): mux control GPIO 0 to 2, project reset GPIO 14, project clock
  GPIO 16, `ui_in` GPIO 17 to 24 (outputs), `uo_out` GPIO 33 to 40 (inputs), the subtile address on `uio` from GPIO 25.
- The bus loop of the datasheet's `run()`: with the clock low it reads `uo_out` and serves the phase, the clock rises at
  its deadline and falls half a period later. It stops when the CPU fetches the halt address twice in a row.

## Building it

```sh
cargo build --release                 # Rust 1.99.1 with the thumbv8m.main-none-eabihf target; rebuilds byte-identical
python3 elf2uf2.py target/thumbv8m.main-none-eabihf/release/mcpu8dac-host mcpu8dac-host.uf2
```

`elf2uf2.py` writes the flash segments as 256-byte UF2 blocks with the RP2350 Arm Secure family ID (0xe48bff59). The
image carries the IMAGE_DEF block the RP2350 boot ROM looks for in the first 4 KB of flash.
