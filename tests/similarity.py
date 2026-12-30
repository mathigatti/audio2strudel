"""Optional: compare the musical preview with real recordings, without labels.

python tests/similarity.py song.mp3:100 other.mp3:126
Each entry is a file and its BPM. Only the first 40 seconds are used.
bass and mid compare pitch classes per step (35-200 Hz, 200-2000 Hz). shape
correlates the level of seven bands over time. balance is the mean absolute
difference in dB between the band levels, lower is better.
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from audio2strudel.musical import transcribe
from audio2strudel.sampling import SR, load_audio

EDGES = [30, 90, 180, 400, 1000, 2500, 6000, 11000]


def describe(x, hop):
    x = x[: len(x) // hop * hop].reshape(-1, hop) / x.std()
    power = abs(np.fft.rfft(x * np.hanning(hop), 16384)) ** 2
    freq = np.fft.rfftfreq(16384, 1 / SR)
    bands = [power[:, (freq >= a) & (freq < b)].sum(1) for a, b in pairwise(EDGES)]

    def chroma(lo, hi):
        keep = (freq > lo) & (freq < hi)
        pitch = np.rint(12 * np.log2(freq[keep] / 440)).astype(int) % 12
        part = power[:, keep]
        return np.sqrt(np.stack([part[:, pitch == k].sum(1) for k in range(12)], 1))

    return np.array(bands), chroma(35, 200), chroma(200, 2000)


def cosine(a, b):
    dot = (a * b).sum(1) / (
        np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1) + 1e-9
    )
    return np.average(dot, weights=(a * a).sum(1))


def compare(entry):
    path, _, bpm = entry.rpartition(":")
    audio, bpm, offset = load_audio(path, float(bpm))
    audio = audio[: round(40 * SR)]
    with TemporaryDirectory() as tmp:
        transcribe(audio, Path(tmp) / "out", bpm, offset)
        preview = load_audio(Path(tmp) / "out" / "preview.wav", bpm)[0]
    hop = round(SR * 15 / bpm)
    a, b = (describe(x.mean(1), hop) for x in (audio, preview[: len(audio)]))
    floor = a[0].mean(1, keepdims=True) * 0.01
    la, lb = (10 * np.log10(v[0] + floor) for v in (a, b))
    shape = np.mean(
        [np.corrcoef(p, q + 1e-6 * np.arange(len(q)))[0, 1] for p, q in zip(la, lb)]
    )
    balance = np.mean(abs(10 * np.log10(b[0].mean(1) / a[0].mean(1) + 1e-6)))
    return path, cosine(a[1], b[1]), cosine(a[2], b[2]), shape, balance


if __name__ == "__main__":
    with ProcessPoolExecutor(6) as pool:
        rows = list(pool.map(compare, sys.argv[1:]))
    print("   bass    mid  shape  balance")
    for path, *values in [*rows, ("mean", *np.mean([r[1:] for r in rows], 0))]:
        print("".join(f"{v:7.3f}" for v in values), "", "/".join(Path(path).parts[-2:]))
