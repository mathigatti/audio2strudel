"""Rebuild the two original test loops and their previews from the repository root."""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.io import wavfile

from audio2strudel import convert

sr = 24000


def loop(bpm, bright):
    rng = np.random.default_rng(8)
    size = round(sr * 30 / bpm)
    t = np.arange(size) / sr
    pieces = []
    for i in range(32):
        j = i % 8
        noise = rng.normal(size=size)
        phase = 2 * np.pi * (49 * t + 2.3 * (1 - np.exp(-t * 55)))
        kick = 0.83 * np.sin(phase) * np.exp(-18 * t)
        hat = 0.08 * np.diff(noise, prepend=0) * np.exp(-t * 45)
        snare = (0.15 * noise + 0.26 * np.sin(2 * np.pi * 192 * t)) * np.exp(-t * 22)
        x = hat * (1 if j % 2 else 0.33)
        if j in (0, 4, 7) or (bright and j in (2, 6)):
            x += kick
        if j in (2, 6):
            x += snare
        root = [38, 41, 33, 36][i // 8]
        pitch = root + (
            [24, 31, 36, 27, 34, 31, 39, 36][j]
            if bright
            else [0, 0, 12, 7, 0, 12, 0, 7][j]
        )
        ph = 2 * np.pi * 440 * 2 ** ((pitch - 69) / 12) * t
        if bright:
            x += (
                0.34
                * np.sin(ph + 2.2 * np.exp(-t * 24) * np.sin(3 * ph))
                * np.exp(-t * 11)
            )
        elif j in (1, 3, 4, 5, 7):
            x += (
                0.47
                * np.tanh(1.45 * np.sin(ph) + 0.45 * np.sin(2 * ph))
                * np.exp(-t * 6)
            )
        pieces.append(x * np.clip((size / sr - t) * 160, 0, 1))
    return np.concatenate(pieces)


def encode(src, dest):
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", src, "-b:a", "96k", dest], check=True
    )


if __name__ == "__main__":
    for name, bpm in [("pulse", 100), ("glass", 120)]:
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            audio = loop(bpm, name == "glass")
            wavfile.write(
                folder / "loop.wav",
                sr,
                (audio / np.max(abs(audio)) * 29000).astype("<i2"),
            )
            src = Path("examples") / (name + ".mp3")
            encode(folder / "loop.wav", src)
            out = convert(src, folder / "out", bpm=bpm, budget=(4, 8, 4)).parent
            encode(out / "preview.wav", src.with_name(name + "-preview.mp3"))
            src.with_suffix(".strudel").write_text(
                (out / "pattern.strudel").read_text()
            )
