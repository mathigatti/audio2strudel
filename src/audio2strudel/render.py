"""Offline approximation of the generated synth voices, independent of Node."""

import numpy as np
from scipy import signal
from scipy.io import wavfile

from .sampling import SR


def render(events, hop, length, width, ambience, path):
    rng = np.random.default_rng(82)
    out = np.zeros((length, 2), dtype="f")
    send = np.zeros(length, dtype="f")
    bands = [(450, 1200), (1200, 2800), (2800, 5700), (5700, 11000)]
    filters = [
        signal.butter(2, band, "bandpass", fs=SR, output="sos") for band in bands
    ]

    def mix(z, pan, room):
        angle = pan * np.pi / 2
        out[start : start + len(z)] += z[:, None] * [np.cos(angle), np.sin(angle)]
        send[start : start + len(z)] += z * room * ambience

    for i, frame in enumerate(events):
        start = round(i * hop)
        if start >= length:
            break
        for hz, gain, ticks in frame:
            dur = ticks * hop / SR
            bass = hz < 130
            if hz <= 0:
                attack, decay, sustain, release = 0.002, 0.036, 0.64, 0.013
            else:
                attack, decay, sustain, release = (
                    (0.009 if bass else 0.005),
                    0.068,
                    0.95,
                    (0.014 if bass else 0.032),
                )
            t = np.arange(min(length - start, round((dur + release) * SR))) / SR
            env = np.minimum(1, t / attack) * (
                sustain + (1 - sustain) * np.clip(1 - (t - attack) / decay, 0, 1)
            )
            env *= np.clip(1 - (t - dur) / release, 0, 1) * gain
            if hz <= 0:
                for side in (-1, 1):
                    noise = signal.sosfilt(filters[-hz], rng.uniform(-1, 1, len(t)))
                    mix(
                        noise * env * 1.12 * 0.707,
                        0.5 + side * (0.32 if hz == 0 else 0.44) * width,
                        0.23,
                    )
            else:
                spread = (
                    0 if bass else 0.28 if hz < 350 else 0.43 if hz < 900 else 0.485
                )
                pan = 0.5 + spread * np.tanh(2 * np.sin(hz * 0.038)) * width
                body = 1 if bass else 1.02 if hz < 350 else 1.11
                mix(
                    np.sin(2 * np.pi * hz * t) * env * body,
                    pan,
                    0 if bass else 0.14 if hz < 350 else 0.31,
                )
    if ambience:
        for channel in out.T:
            impulse = rng.normal(size=SR) * np.exp(-np.arange(SR) / SR * 5.5)
            impulse[:450] = 0
            impulse = (impulse / np.linalg.norm(impulse)).astype("f")
            channel += signal.fftconvolve(send, impulse)[:length]
    out = np.tanh(out * 1.25)
    out[-500:] *= np.linspace(1, 0, 500)[:, None]
    wavfile.write(path, SR, np.rint(out * 32767).astype("<i2"))
