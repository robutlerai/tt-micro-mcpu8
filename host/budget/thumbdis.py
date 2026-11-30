# Find the viper function's Thumb code in an .mpy and disassemble it (capstone). Heuristic: start at a push with lr.
import sys, capstone
b = open(sys.argv[1], 'rb').read()
mode = capstone.CS_MODE_THUMB | (capstone.CS_MODE_MCLASS if 'v7' in sys.argv[1] else 0)
md = capstone.Cs(capstone.CS_ARCH_ARM, mode)
best = None
for k in range(0, len(b) - 4):
    ins = list(md.disasm(b[k:], k))
    if not ins or ins[0].mnemonic not in ('push', 'push.w', 'stmdb'):
        continue
    n = sum(i.size for i in ins)
    if best is None or n > best[0]:
        best = (n, k, ins)
n, k, ins = best
print(f"start {k}, {len(ins)} instructions, {n} bytes")
for i in ins:
    print(f"{i.address:5d}  {i.bytes.hex():10s} {i.mnemonic} {i.op_str}")
