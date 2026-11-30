# SPDX-FileCopyrightText: © 2026 Robutler
# SPDX-License-Identifier: Apache-2.0
#
# configure.py <in.uf2> <out.uf2> --count N [--subtile-addr A --subtile-bits B] [--hz HZ] [--repeat 0|1]
# configure.py <in.uf2> <out.uf2> --index <shuttle.json> [--project tt_um_robutler_mcpu8dac]
#
# Patches the firmware's CONFIG block (magic "MCPU8CFG") in a UF2: the project's mux address (the number of inc
# pulses), the micro tile's subtile address and its width, the tile clock and whether to repeat. The mux and subtile
# addresses are those of Tiny Tapeout's project index for the shuttle, the same file the board's MicroPython reads:
# https://index.tinytapeout.com/<shuttle>.json?fields=address,subtile_addr,subtile_addr_bits
# (fetch it with a browser or curl and pass it with --index). UF2 blocks carry no checksum, so the patch is in place.
import argparse
import json
import struct

MAGIC = b"MCPU8CFG"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inp")
    ap.add_argument("out")
    ap.add_argument("--count", type=int)
    ap.add_argument("--subtile-addr", type=int, default=0)
    ap.add_argument("--subtile-bits", type=int, default=0)
    ap.add_argument("--index", help="the shuttle's project index JSON")
    ap.add_argument("--project", default="tt_um_robutler_mcpu8dac")
    ap.add_argument("--hz", type=int, default=400_000)
    ap.add_argument("--repeat", type=int, default=1)
    a = ap.parse_args()
    if a.index:
        with open(a.index) as f:
            idx = json.load(f)
        projects = idx.get("projects", idx)
        found = [p for p in projects if p.get("macro") == a.project or p.get("name") == a.project]
        if len(found) != 1:
            raise SystemExit(f"{a.project}: {len(found)} matches in {a.index}; pass --count and --subtile-* by hand")
        p = found[0]
        a.count, a.subtile_addr, a.subtile_bits = int(p["address"]), int(p.get("subtile_addr", 0)), int(p.get("subtile_addr_bits", 0))
    if a.count is None:
        raise SystemExit("give --count (and --subtile-addr, --subtile-bits for a micro tile) or --index")
    if not 0 <= a.subtile_bits <= 7 or a.subtile_addr < 0 or a.subtile_addr >> a.subtile_bits:
        raise SystemExit("the subtile address must fit in --subtile-bits (at most 7)")
    if 150_000_000 % a.hz or 150_000_000 // a.hz < 4:
        raise SystemExit("150 MHz must be a whole multiple of --hz, at least 4 times")
    with open(a.inp, "rb") as f:
        b = bytearray(f.read())
    hits = [i for i in range(0, len(b), 512) if MAGIC in b[i + 32:i + 32 + 256]]
    if len(hits) != 1:
        raise SystemExit(f"{len(hits)} UF2 blocks hold the CONFIG magic; expected 1")
    o = hits[0] + 32 + b[hits[0] + 32:hits[0] + 32 + 256].index(MAGIC) + 8
    if o + 20 > hits[0] + 32 + 256:
        raise SystemExit("the CONFIG block crosses a UF2 block")
    b[o:o + 20] = struct.pack("<5I", a.count, a.subtile_addr, a.subtile_bits, a.hz, a.repeat)
    with open(a.out, "wb") as f:
        f.write(b)
    print(f"{a.out}: mux count {a.count}, subtile {a.subtile_addr} ({a.subtile_bits} bits), {a.hz} Hz, repeat {a.repeat}")


if __name__ == "__main__":
    main()
