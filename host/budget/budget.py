# Cycle budget of serve() in ../mcpu8dac_host.py, path by path, from listing_v7em.txt. That listing was made with
#   mpy-cross -march=armv7emsp -o h_v7em.mpy mcpu8dac_host.py     (mpy-cross 1.29.0 from PyPI)
#   python -I thumbdis.py h_v7em.mpy > listing_v7em.txt            (capstone 5.0.9)
# serve() starts at offset 308 (push {r1-r7, lr}); the lines before it are not code. The addresses below are that
# listing's: the loop top is 512 (0x200), the falling edge's store 520, the rising edge's store 886.
# Model (an upper bound, not a measurement): every instruction 2 cycles, +2 for each taken branch, +10 for each read of
# TIMER0 (an APB peripheral); SIO is core-local and single-cycle on the RP2350.
import subprocess, sys, re
out = open('listing_v7em.txt').read()
ins = {}
for line in out.splitlines()[1:]:
    m = re.match(r'\s*(\d+)\s+(\S+)\s+(\S+)\s*(.*)', line)
    if m: ins[int(m.group(1))] = (m.group(3), m.group(4))
addrs = sorted(ins)
def seg(a, b, taken=0):
    """instructions with a <= address <= b, plus the number of taken branches on this path"""
    xs = [x for x in addrs if a <= x <= b]
    timer = sum(1 for x in xs if ins[x] == ('ldr', 'r0, [r0, #0x28]'))
    return len(xs), timer, taken
def cycles(parts):
    n = sum(p[0] for p in parts); t = sum(p[1] for p in parts); br = sum(p[2] for p in parts)
    return n, t, br, 2 * n + 2 * br + 10 * t
# One whole tile clock, from the loop top (512) back to it, with one pass of the rising-edge wait (no extra polls).
common_tail = [seg(772, 808, 1), seg(832, 848), seg(850, 870, 1), seg(878, 886), seg(888, 914, 1)]
paths = {
    'address phase': [seg(512, 556), seg(560, 592, 1), seg(624, 674, 1)] + common_tail,
    'data phase before a store phase': [seg(512, 556, 1), seg(678, 694), seg(698, 714), seg(718, 722, 1), seg(730, 730, 1)] + common_tail,
    'data phase, no store': [seg(512, 556, 1), seg(678, 694), seg(698, 714, 1), seg(726, 730, 1)] + common_tail,
    'store phase': [seg(512, 556, 1), seg(678, 694, 1), seg(734, 770)] + common_tail,
}
print('one tile clock, loop top to loop top, excluding extra polls of the timer while waiting:')
for k, p in paths.items():
    n, t, br, c = cycles(p)
    print(f'  {k}: {n} instructions, {t} timer read, {br} taken branches, at most {c} cycles')
n, t, br, c = cycles([seg(888, 914, 1), seg(512, 520)])
print(f'clock high, from the rising store (886) to the falling store (520): {n} instructions, at least {n} cycles')
