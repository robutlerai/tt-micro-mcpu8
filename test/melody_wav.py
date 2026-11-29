# melody_wav.py [melody_pdm.bin] [clock Hz]: turns the DAC bitstream that test_melody_full recorded (uo[7], one byte per
# clock) into what an RC filter and a speaker would give: a low-pass, a WAV at 48 kHz, a spectrogram, and the pitch of
# each note, which must read E D C D E E E D D D E G G. Needs numpy and matplotlib (pip install numpy matplotlib).
import sys, wave
import numpy as np

src = sys.argv[1] if len(sys.argv) > 1 else "melody_pdm.bin"
clock = float(sys.argv[2]) if len(sys.argv) > 2 else 400_000.0
x = np.frombuffer(open(src, "rb").read(), dtype=np.uint8).astype(np.float64)

# RC low-pass, 1 kOhm and 22 nF (7.2 kHz), as a one-pole filter at the clock rate; then 48 kHz by interpolation
a = np.exp(-1.0 / (clock * 1e3 * 22e-9))
y = np.empty_like(x)
acc = 0.0
for i in range(0, len(x), 65536):  # chunked one-pole filter
    seg = x[i:i + 65536]
    out = np.empty_like(seg)
    for j, v in enumerate(seg):
        acc = a * acc + (1 - a) * v
        out[j] = acc
    y[i:i + 65536] = out
t = np.arange(len(y)) / clock
fs = 48_000
tt = np.arange(0, t[-1], 1 / fs)
audio = np.interp(tt, t, y)
audio = audio - audio.mean()  # the coupling capacitor
pcm = np.int16(np.clip(audio / (np.abs(audio).max() + 1e-12) * 0.8 * 32767, -32768, 32767))
with wave.open("melody.wav", "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(fs); w.writeframes(pcm.tobytes())

# notes: runs of the 1-bit stream that toggle, split at the gaps (no edge for more than 6 ms: a low half period is
# at most 3.8 ms, the gap between notes 7.9 ms)
edges = np.flatnonzero(np.diff(x) != 0)
NAMES = {"C3": 130.81, "D3": 146.83, "E3": 164.81, "G3": 196.00}
notes, start, prev = [], edges[0], edges[0]
for e in list(edges[1:]) + [None]:
    if e is None or e - prev > 0.006 * clock:
        # the pitch: the FFT peak of the filtered audio over the note, between 100 and 260 Hz
        a0, a1 = int(start / clock * fs), int(prev / clock * fs)
        spec = np.abs(np.fft.rfft(audio[a0:a1] * np.hanning(a1 - a0), 8 * (a1 - a0)))
        f = np.fft.rfftfreq(8 * (a1 - a0), 1 / fs)
        band = (f > 100) & (f < 260)
        fpk = f[band][np.argmax(spec[band])]
        name = min(NAMES, key=lambda k: abs(np.log2(fpk / NAMES[k])))
        notes.append((start / clock, (prev - start) / clock, fpk, name))
        if e is not None:
            start = e
    if e is not None:
        prev = e
want = "E3 D3 C3 D3 E3 E3 E3 D3 D3 D3 E3 G3 G3".split()
got = [n[3] for n in notes]
with open("melody_pitch.txt", "w") as f:
    f.write(f"{src}: {len(x)} clocks at {clock:.0f} Hz = {len(x) / clock:.3f} s; WAV melody.wav at {fs} Hz\n")
    f.write("note  start s  length s  FFT peak Hz  nearest  cents off\n")
    for i, (s0, d, fpk, name) in enumerate(notes):
        f.write(f"{i + 1:4}  {s0:7.3f}  {d:8.3f}  {fpk:11.2f}  {name:7}  {1200 * np.log2(fpk / NAMES[name]):+6.1f}\n")
    f.write(f"sequence {' '.join(got)}\nwant     {' '.join(want)}\nMATCH {got == want}\n")
print(open("melody_pitch.txt").read())

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
fig, ax = plt.subplots(figsize=(10, 3.6), dpi=110)
ax.specgram(audio, NFFT=8192, Fs=fs, noverlap=6144, cmap="magma", vmin=-120)
ax.set_ylim(0, 1200)
for s0, d, fpk, name in notes:
    ax.text(s0 + d / 2, 1120, name[0], ha="center", va="center", color="white", fontsize=10)
ax.set_xlabel("time (s)"); ax.set_ylabel("frequency (Hz)")
ax.set_title("Mary had a little lamb on the DAC: uo[7] after a 1 kOhm / 22 nF RC (fundamentals and odd harmonics)", fontsize=9)
fig.tight_layout(); fig.savefig("melody-spectrogram.png")
sys.exit(0 if got == want else 1)
