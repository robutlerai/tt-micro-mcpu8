# SPDX-FileCopyrightText: © 2026 Robutler
# SPDX-License-Identifier: Apache-2.0
#
# elf2uf2.py <firmware.elf> <out.uf2>: the ELF's loadable segments in flash (0x10000000 and up) as a UF2 for the
# RP2350's boot ROM: 256-byte payloads, the family ID of an Arm Secure RP2350 image (0xe48bff59).
import struct
import sys

FAMILY_RP2350_ARM_S = 0xE48BFF59
FLASH = 0x10000000


def segments(elf):
    assert elf[:4] == b"\x7fELF" and elf[4] == 1 and elf[5] == 1, "a 32-bit little-endian ELF"
    phoff, = struct.unpack_from("<I", elf, 28)
    phentsize, phnum = struct.unpack_from("<HH", elf, 42)
    for i in range(phnum):
        p_type, p_offset, _vaddr, p_paddr, p_filesz = struct.unpack_from("<5I", elf, phoff + i * phentsize)
        if p_type == 1 and p_filesz:
            yield p_paddr, elf[p_offset:p_offset + p_filesz]


def image(elf):
    data = {}
    for addr, seg in segments(elf):
        assert addr >= FLASH, f"segment at {addr:#x} is not in flash"
        for i, b in enumerate(seg):
            data[addr + i] = b
    pages = sorted({a & ~0xFF for a in data})
    return [(p, bytes(data.get(p + i, 0) for i in range(256))) for p in pages]


def uf2(pages):
    out = bytearray()
    for n, (addr, payload) in enumerate(pages):
        head = struct.pack("<8I", 0x0A324655, 0x9E5D5157, 0x00002000, addr, 256, n, len(pages), FAMILY_RP2350_ARM_S)
        out += head + payload + bytes(476 - 256) + struct.pack("<I", 0x0AB16F30)
    return bytes(out)


if __name__ == "__main__":
    with open(sys.argv[1], "rb") as f:
        pages = image(f.read())
    with open(sys.argv[2], "wb") as f:
        f.write(uf2(pages))
    print(f"{sys.argv[2]}: {len(pages)} blocks, flash {pages[0][0]:#x} to {pages[-1][0] + 255:#x}")
