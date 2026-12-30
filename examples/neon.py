"""Eight-bar synth-pop adaptation of Scott Joplin's The Entertainer.
Score: John Stark, 1902, https://www.loc.gov/item/2023864238/
Run from the project root after pip install . All timbres are synthesized here.
"""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy import signal
from scipy.io import wavfile

from audio2strudel import convert

SR = 24000
STEP = SR // 8
N = 128 * STEP
rng = np.random.default_rng(1902)
mix = np.zeros((N, 2))
tau = np.pi * 2


def tone(note, step, duration, level, kind, pan=0):
    start = round(step * STEP)
    t = np.arange(int(STEP * duration)) / SR
    hz = 440 * 2 ** ((note - 69) / 12)
    p = tau * hz * t
    env = np.minimum(t * 220, 1) * np.clip((duration / 8 - t) * 32, 0, 1)
    if kind == "bass":
        sound = np.tanh(1.6 * np.sin(p) + 0.6 * np.sin(2 * p) + 0.35 * np.sin(3 * p))
    elif kind == "pad":
        sound = sum(np.sin(p * h) * np.cos(p * h * 0.004) / h for h in range(1, 7))
        env *= np.minimum(t * 22, 1) * np.exp(-1.9 * t)
    else:
        sound = (
            np.sin(p + 1.8 * np.exp(-22 * t) * np.sin(2 * p))
            + 0.33 * np.sin(2.004 * p)
            + 0.17 * np.sin(3 * p)
        )
        env *= 0.44 + 0.56 * np.exp(-10 * t)
    length = min(len(t), N - start)
    mix[start : start + length] += (
        level * (sound * env)[:length, None] * np.array([1 - pan, 1 + pan])
    )


def drums(i):
    start = i * STEP
    t = np.arange(3 * STEP) / SR
    noise = rng.standard_normal(len(t))
    kick = 0.87 * np.sin(tau * (49 * t + 2.9 * (1 - np.exp(-t * 45)))) * np.exp(-14 * t)
    clap = signal.sosfilt(
        signal.butter(2, [950, 7600], fs=SR, btype="bandpass", output="sos"), noise
    )
    clap *= sum(np.exp(-29 * np.maximum(t - d, 0)) * (t > d) for d in (0, 0.008, 0.017))
    hat = np.diff(noise, prepend=0) * np.exp(-(28 if i % 4 else 75) * t)
    a = 0.048 * hat
    if i % 4 == 0:
        a += kick
    if i % 8 == 4:
        a += 0.16 * clap + 0.25 * np.sin(tau * 198 * t) * np.exp(-22 * t)
    if i in (58, 60, 62, 63, 122, 124, 126):
        a += 0.085 * clap
    length = min(N - start, len(t))
    mix[start : start + length] += a[:length, None]


# A short, syncopated statement of the opening theme, followed by an octave lift.
riff = [
    (0, 62),
    (1, 63),
    (2, 64),
    (4, 72),
    (7, 64),
    (10, 72),
    (13, 64),
    (16, 72),
    (21, 72),
    (22, 74),
    (23, 75),
    (24, 76),
    (26, 72),
    (28, 74),
    (30, 76),
    (32, 71),
    (35, 74),
    (38, 72),
    (43, 67),
    (44, 69),
    (46, 71),
    (48, 72),
    (51, 69),
    (54, 71),
    (57, 67),
]
for off in (0, 64):
    for j, (i, key) in enumerate(riff):
        dur = min(4.9, (riff[j + 1][0] if j + 1 < len(riff) else 63) - i)
        tone(key, i + off, dur, 0.39, "bell")
        if off:
            tone(key + 12, i + off, dur, 0.12, "bell", 0.22)
for delay, side in [(9, 0), (6, 1)]:
    lag = delay * STEP // 2
    mix[lag:, side] += 0.18 * mix[:-lag, side].copy()
for bar, (root, keys) in enumerate(
    [
        (36, [52, 55, 60, 64]),
        (33, [52, 57, 60, 64]),
        (31, [50, 55, 59, 62]),
        (29, [53, 57, 60, 67]),
    ]
    * 2
):
    for k, key in enumerate(keys):
        tone(key, bar * 16, 15.9, 0.10, "pad", (k - 1.5) * 0.37)
        if bar >= 4:
            for beat in range(4):
                tone(
                    key + 12,
                    bar * 16 + beat * 4 + 2,
                    1.65,
                    0.079,
                    "pad",
                    (0.5 - k % 2) * 0.6,
                )
    for tick in (0, 6, 10, 14) if bar < 4 else (0, 3, 6, 8, 10, 14):
        tone(root + (12 if tick == 14 else 0), bar * 16 + tick, 2.65, 0.38, "bass")
t = np.arange(N) / SR
mix *= np.minimum(1, 0.36 + (t % 0.5) * 4)[:, None]
for i in range(128):
    if i % 2 == 0 or i == 63:
        drums(i)
mix = np.tanh(1.14 * mix)
mix[-900:] *= np.linspace(1, 0, 900)[:, None]


def encode(path, dest):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", path, "-b:a", "128k", dest], check=True
    )


with TemporaryDirectory() as tmp:
    folder = Path(tmp)
    wavfile.write(folder / "source.wav", SR, (mix * 31000).astype("<i2"))
    src = Path("examples/neon.mp3")
    encode(folder / "source.wav", src)
    out = convert(src, folder / "out", bpm=120, budget=(12, 32, 12)).parent
    encode(out / "preview.wav", src.with_name("neon-preview.mp3"))
    src.with_suffix(".strudel").write_text((out / "pattern.strudel").read_text())
