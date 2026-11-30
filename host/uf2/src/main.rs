// SPDX-FileCopyrightText: © 2026 Robutler
// SPDX-License-Identifier: Apache-2.0
//
// mcpu8dac-host: bare-metal firmware for the RP2350B of the Tiny Tapeout ETR demo board (v3) that serves MCPU8 DAC's
// 64-byte memory and drives its clock, so the CPU on the chip plays the melody at a 400 kHz tile clock.
//
// NOT YET RUN ON A BOARD. It has run on REDA's RP2350 twin (reda-mcu-rp2350), with the twin's pins coupled to the tile's
// RTL in Icarus (host/twin/). Flashing this UF2 replaces the board's MicroPython firmware; to go back, flash the Tiny
// Tapeout MicroPython UF2 again.
//
// What it does, in order:
// 1. Clocks: the 12 MHz crystal, PLL_SYS at 150 MHz (refdiv 1, fbdiv 125, postdiv 5 and 2, the pico-sdk's setting),
//    clk_sys from PLL_SYS, clk_ref from the crystal, TIMER0's tick at 1 MHz. SysTick counts clk_sys and paces the tile.
// 2. Pins, as the board's MicroPython sets them for ASIC_RP_CONTROL (tt-micropython-firmware, gpio_map_dbv3.py): the mux
//    control pins (GPIO 0 ena, 1 nrst, 2 inc), the project reset (GPIO 14), the project clock (GPIO 16) and ui_in
//    (GPIO 17 to 24) as outputs; uo_out (GPIO 33 to 40) as inputs; the LED (GPIO 11) on while the melody plays.
// 3. Project select, as project_mux.py does it: the subtile address on uio[0..bits] (GPIO 25 and up) for a micro tile,
//    then the mux reset (nrst low 10 ms, high 10 ms), `count` pulses on inc (1 ms high, 1 ms low), and ena high. The
//    count and the subtile address come from the CONFIG block below, which host/uf2/configure.py patches in the UF2
//    once Tiny Tapeout publishes the shuttle's project index. Unset, the firmware does not play: the LED blinks fast.
// 4. Tile reset (rst_n low for three clocks, then released to the board's pull-up), then the bus loop. With the clock
//    low the firmware reads uo_out and does that phase's work (address phase: put mem[A] on ui_in; store phase: write
//    the accumulator to mem[A]); then the clock rises at its deadline on SysTick and falls half a period later. It
//    stops when the CPU shows the same address in two address phases in a row (the melody's halt loop at 0x1E).
// 5. The LED goes off; after a second the melody plays again if CONFIG.repeat is set.
#![no_std]
#![no_main]

use core::ptr::{read_volatile as rd, write_volatile as wr};

core::arch::global_asm!(
    r#"
    .section .vectors, "ax"
    .global __vectors
__vectors:
    .word __stack_top
    .word reset
    .rept 14
    .word fault
    .endr

    .section .image_def, "a"
    .balign 4
    .word 0xffffded3                // PICOBIN block start
    .word 0x10210142                // IMAGE_DEF: EXE, Secure, Arm, RP2350
    .word 0x000001ff                // LAST item
    .word 0                         // link: this block itself
    .word 0xab123579                // block end
"#
);

/// The configuration block. configure.py finds it by its magic and patches it in the UF2.
#[repr(C)]
pub struct Config {
    magic: [u8; 8],
    /// The project's mux address (the number of inc pulses); 0xffff_ffff while unset.
    mux_count: u32,
    /// The micro tile's subtile address on uio[0..subtile_bits].
    subtile_addr: u32,
    subtile_bits: u32,
    /// The tile clock in Hz: 150 MHz must be a whole multiple of it, at least 4 times.
    tile_hz: u32,
    /// Play again after a second when not 0.
    repeat: u32,
}

#[used]
#[no_mangle]
#[link_section = ".config"]
pub static CONFIG: Config = Config {
    magic: *b"MCPU8CFG",
    mux_count: 0xffff_ffff,
    subtile_addr: 0,
    subtile_bits: 0,
    tile_hz: 400_000,
    repeat: 1,
};

/// The melody (docs/info.md, "A melody"): program and song, 64 bytes.
static MELODY: [u8; 64] = [
    0x64, 0xBE, 0x1F, 0x65, 0xA2, 0x5F, 0xDE, 0x1F, 0x40, 0x61, 0x80, 0x60, 0x83, 0x1F, 0x3F, 0xBF, //
    0x1F, 0x7E, 0x60, 0xD2, 0x62, 0x60, 0xA2, 0xCD, 0xBF, 0x60, 0xD9, 0x60, 0xDB, 0xC0, 0xDE, 0xFF, //
    0x01, 0x02, 0x00, 0x00, 0x3C, 0x9D, 0x23, 0xA8, 0x08, 0xB2, 0x23, 0xA8, 0x3C, 0x9D, 0x3C, 0x9D, //
    0x3C, 0x3A, 0x23, 0xA8, 0x23, 0xA8, 0x23, 0x50, 0x3C, 0x9D, 0x5C, 0x8A, 0x5C, 0x15, 0x00, 0x00,
];
const HALT: u32 = 0x1E;

// Registers (RP2350 datasheet; pico-sdk src/rp2350/hardware_regs).
const RESETS: u32 = 0x4002_0000;
const CLOCKS: u32 = 0x4001_0000;
const XOSC: u32 = 0x4004_8000;
const PLL_SYS: u32 = 0x4005_0000;
const TICKS: u32 = 0x4010_8000;
const IO_BANK0: u32 = 0x4002_8000;
const PADS_BANK0: u32 = 0x4003_8000;
const SIO: u32 = 0xd000_0000;
const SYST_CSR: u32 = 0xe000_e010;
const SYST_RVR: u32 = 0xe000_e014;
const SYST_CVR: u32 = 0xe000_e018;

const GPIO_HI_IN: u32 = SIO + 0x008;
const OUT_SET: u32 = SIO + 0x018;
const OUT_HI_SET: u32 = SIO + 0x01c;
const OUT_CLR: u32 = SIO + 0x020;
const OUT_HI_CLR: u32 = SIO + 0x024;
const OE_SET: u32 = SIO + 0x038;
const OE_HI_SET: u32 = SIO + 0x03c;
const OE_CLR: u32 = SIO + 0x040;

// Pins of the ETR demo board v3 (gpio_map_dbv3.py).
const CTRL_ENA: u32 = 0;
const CTRL_NRST: u32 = 1;
const CTRL_INC: u32 = 2;
const LED: u32 = 11;
const PROJ_NRST: u32 = 14;
const PROJ_CLK: u32 = 16;
const UI0: u32 = 17;
const UIO0: u32 = 25;
const UO0: u32 = 33;

const SYS_HZ: u32 = 150_000_000;

#[inline(always)]
fn r(a: u32) -> u32 {
    unsafe { rd(a as *const u32) }
}
#[inline(always)]
fn w(a: u32, v: u32) {
    unsafe { wr(a as *mut u32, v) }
}
fn clr_bits(a: u32, v: u32) {
    w(a + 0x3000, v)
}
fn unreset(bits: u32) {
    clr_bits(RESETS, bits);
    while r(RESETS + 8) & bits != bits {}
}

/// clk_sys cycles from SysTick (24 bits, counting down), extended to 32 bits by polling at least every 2^24 cycles.
struct Time {
    last: u32,
    now: u32,
}
impl Time {
    fn start() -> Time {
        w(SYST_RVR, 0x00ff_ffff);
        w(SYST_CVR, 0);
        w(SYST_CSR, 0b101); // ENABLE, CLKSOURCE = the processor clock
        Time { last: r(SYST_CVR), now: 0 }
    }
    #[inline(always)]
    fn tick(&mut self) -> u32 {
        let c = r(SYST_CVR);
        self.now = self.now.wrapping_add(self.last.wrapping_sub(c) & 0x00ff_ffff);
        self.last = c;
        self.now
    }
    /// Waits until cycle `t`; returns how late it noticed, in cycles.
    #[inline(always)]
    fn until(&mut self, t: u32) -> u32 {
        loop {
            let d = self.tick().wrapping_sub(t);
            if (d as i32) >= 0 {
                return d;
            }
        }
    }
    fn delay_ms(&mut self, ms: u32) {
        let t = self.tick().wrapping_add(ms * (SYS_HZ / 1000));
        self.until(t);
    }
}

fn clocks() {
    // The crystal: 1-15 MHz range, startup delay as the pico-sdk sets it for 12 MHz.
    w(XOSC + 0x0c, 47);
    w(XOSC, (0xfab << 12) | 0xaa0);
    while r(XOSC + 0x04) & (1 << 31) == 0 {}
    // clk_ref from the crystal, clk_sys from clk_ref while PLL_SYS starts.
    w(CLOCKS + 0x30, 2);
    while r(CLOCKS + 0x38) & 4 == 0 {}
    w(CLOCKS + 0x3c, 0);
    while r(CLOCKS + 0x44) & 1 == 0 {}
    // PLL_SYS: 12 MHz / 1 * 125 = 1500 MHz VCO, / 5 / 2 = 150 MHz.
    unreset(1 << 14);
    w(PLL_SYS, 1); // CS.REFDIV
    w(PLL_SYS + 0x08, 125); // FBDIV_INT
    clr_bits(PLL_SYS + 0x04, (1 << 0) | (1 << 5)); // PWR: PD, VCOPD off
    while r(PLL_SYS) & (1 << 31) == 0 {} // CS.LOCK
    w(PLL_SYS + 0x0c, (5 << 16) | (2 << 12)); // PRIM: POSTDIV1 5, POSTDIV2 2
    clr_bits(PLL_SYS + 0x04, 1 << 3); // PWR: POSTDIVPD off
    // clk_sys: AUXSRC = PLL_SYS, then SRC = the aux mux.
    w(CLOCKS + 0x3c, 0);
    w(CLOCKS + 0x3c, 1);
    while r(CLOCKS + 0x44) & 2 == 0 {}
    w(CLOCKS + 0x48, 1 << 11); // clk_peri: ENABLE, AUXSRC clk_sys
    // TIMER0's tick: 12 clk_ref cycles a microsecond.
    w(TICKS + 0x1c, 12);
    w(TICKS + 0x18, 1);
}

fn pin_sio(p: u32, out: bool, pull_up: bool) {
    // Pads: IE, 4 mA, Schmitt, a pull-down (or a pull-up), ISO clear.
    w(PADS_BANK0 + 4 + 4 * p, 0x52 | if pull_up { 0x08 } else { 0x04 });
    w(IO_BANK0 + 8 * p + 4, 5); // FUNCSEL SIO
    if out {
        if p < 32 {
            w(OE_SET, 1 << p)
        } else {
            w(OE_HI_SET, 1 << (p - 32))
        }
    }
}
fn out(p: u32, v: bool) {
    match (p < 32, v) {
        (true, true) => w(OUT_SET, 1 << p),
        (true, false) => w(OUT_CLR, 1 << p),
        (false, true) => w(OUT_HI_SET, 1 << (p - 32)),
        (false, false) => w(OUT_HI_CLR, 1 << (p - 32)),
    }
}

fn pins() {
    unreset((1 << 6) | (1 << 9) | (1 << 23)); // IO_BANK0, PADS_BANK0, TIMER0
    for p in [CTRL_ENA, CTRL_NRST, CTRL_INC, LED, PROJ_CLK] {
        out(p, false);
        pin_sio(p, true, false);
    }
    for i in 0..8 {
        out(UI0 + i, false);
        pin_sio(UI0 + i, true, false);
        pin_sio(UO0 + i, false, false);
    }
    // The project reset: an input, as the board's MicroPython leaves it; the board pulls it high.
    pin_sio(PROJ_NRST, false, true);
}

/// Selects the project on the chip's mux, as tt-micropython-firmware's project_mux.py does.
fn select(t: &mut Time, count: u32, sub_addr: u32, sub_bits: u32) {
    for i in 0..sub_bits {
        out(UIO0 + i, sub_addr >> i & 1 != 0);
        pin_sio(UIO0 + i, true, false);
    }
    out(CTRL_INC, false);
    out(CTRL_NRST, false);
    out(CTRL_ENA, false);
    t.delay_ms(10);
    out(CTRL_NRST, true);
    t.delay_ms(10);
    for _ in 0..count {
        out(CTRL_INC, true);
        t.delay_ms(1);
        out(CTRL_INC, false);
        t.delay_ms(1);
    }
    out(CTRL_ENA, true);
    t.delay_ms(10);
}

/// One full tile clock with nothing to serve (reset): rising edge, then falling edge half a period later.
fn idle_clock(t: &mut Time, period: u32) {
    let t0 = t.tick();
    out(PROJ_CLK, true);
    t.until(t0.wrapping_add(period / 2));
    out(PROJ_CLK, false);
    t.until(t0.wrapping_add(period));
}

/// Resets the tile: rst_n low for three clocks, then released (an input again, pulled high by the board).
fn tile_reset(t: &mut Time, period: u32) {
    out(PROJ_NRST, false);
    w(OE_SET, 1 << PROJ_NRST);
    for _ in 0..3 {
        idle_clock(t, period);
    }
    w(OE_CLR, 1 << PROJ_NRST);
}

/// The bus loop. Returns the clocks run and the latest rising edge after its deadline, in cycles.
fn serve(t: &mut Time, mem: &mut [u8; 64], period: u32) -> (u32, u32) {
    let half = period / 2;
    let ui_mask = 0xff << UI0;
    let (mut ph, mut a, mut prev, mut wr_, mut acc) = (0u8, 0u32, u32::MAX, false, 0u32);
    let (mut n, mut late) = (0u32, 0u32);
    let mut due = t.tick().wrapping_add(period);
    loop {
        // uo_out as the last rising edge set it (after reset: the first address phase), read with the clock low
        let v = (r(GPIO_HI_IN) >> (UO0 - 32)) & 0xff;
        match ph {
            0 => {
                a = v & 0x3f;
                if a == HALT && prev == HALT {
                    return (n, late);
                }
                prev = a;
                wr_ = v & 0x40 != 0;
                w(OUT_CLR, ui_mask);
                w(OUT_SET, u32::from(mem[a as usize]) << UI0);
                ph = 1;
            }
            1 => {
                acc = v & 0x7f;
                ph = if wr_ { 2 } else { 0 };
            }
            _ => {
                mem[a as usize] = (acc | (v & 1) << 7) as u8;
                ph = 0;
            }
        }
        // the rising edge at its deadline, the falling edge half a period later
        let d = t.until(due);
        w(OUT_SET, 1 << PROJ_CLK);
        late = late.max(d);
        n += 1;
        t.until(due.wrapping_add(half));
        w(OUT_CLR, 1 << PROJ_CLK);
        due = due.wrapping_add(period);
    }
}

#[no_mangle]
pub extern "C" fn reset() -> ! {
    clocks();
    let mut t = Time::start();
    pins();
    let cfg = &CONFIG as *const Config;
    let count = unsafe { rd(&raw const (*cfg).mux_count) };
    let sub_addr = unsafe { rd(&raw const (*cfg).subtile_addr) };
    let sub_bits = unsafe { rd(&raw const (*cfg).subtile_bits) };
    let hz = unsafe { rd(&raw const (*cfg).tile_hz) };
    let repeat = unsafe { rd(&raw const (*cfg).repeat) };
    if count == 0xffff_ffff || sub_bits > 7 || hz == 0 || SYS_HZ % hz != 0 || SYS_HZ / hz < 4 {
        // Not configured (or a tile clock this loop cannot make): blink fast, play nothing.
        loop {
            out(LED, true);
            t.delay_ms(100);
            out(LED, false);
            t.delay_ms(100);
        }
    }
    let period = SYS_HZ / hz;
    select(&mut t, count, sub_addr, sub_bits);
    loop {
        let mut mem = MELODY;
        tile_reset(&mut t, period);
        out(LED, true);
        let (_clocks, _late) = serve(&mut t, &mut mem, period);
        out(LED, false);
        if repeat == 0 {
            loop {
                core::hint::spin_loop();
            }
        }
        t.delay_ms(1000);
    }
}

#[no_mangle]
pub extern "C" fn fault() -> ! {
    loop {}
}

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    loop {}
}
