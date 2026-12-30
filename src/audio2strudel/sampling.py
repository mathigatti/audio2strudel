"""Loop-based resampling for recordings supplied by the user, with stable 4/4 tempo."""

import base64
import json
import subprocess as sp

import numpy as np
from scipy import signal
from scipy.io import wavfile
from scipy.spatial.distance import cdist

SR = 24000

names = ["low", "body", "air"]


def read(path):
    raw = sp.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            path,
            "-ar",
            str(SR),
            "-ac",
            "2",
            "-f",
            "f32le",
            "-",
        ]
    )
    return np.frombuffer(raw, "<f4").reshape(-1, 2)


def grid(x, bpm):
    # Weight tempo candidates by agreement over many bars to avoid accumulated drift.
    z = x[: len(x) // 120 * 120].mean(axis=1).reshape(-1, 120)
    energy = np.sqrt((z * z).mean(axis=1))
    hits = np.maximum(0, np.diff(np.log(0.005 + energy)))
    if not bpm:
        ac = signal.correlate(hits - hits.mean(), hits - hits.mean())[len(hits) - 1 :]
        candidates = np.arange(75, 151)
        score = sum(
            np.interp(12000 * k / candidates, np.arange(len(ac)), ac)
            for k in (1, 2, 4, 8, 16)
        )
        bpm = int(candidates[np.argmax(score)])
    hop = SR * 30 / bpm
    phase = np.rint(np.arange(len(hits)) * 120 / hop * 60).astype(int) % 60
    accents = np.bincount(phase, weights=hits, minlength=60)
    offset = ((np.argmax(accents) + 30) % 60 - 30) * hop / 60
    # Start the crossfade before the dominant transient.
    return bpm, round(offset - 0.014 * SR)


def split(x):
    def lowpass(f):
        return signal.sosfiltfilt(
            signal.butter(5, f, fs=SR, output="sos"), x, axis=0
        ).astype("f")

    a, b = lowpass(170), lowpass(2150)
    return [a, b - a, x - b]


def features(frames, band):
    mono = frames.mean(axis=2)
    length = mono.shape[1]
    # Fine frequency resolution preserves tuning, shorter windows distinguish attacks.
    lo, hi = [(16, 330), (100, 3500), (1450, 11950), (30, 3500), (100, 11950)][band]

    def spectrum(n, groups):
        w = length // n
        y = mono[:, : n * w].reshape(len(mono), n, w)
        spec = abs(np.fft.rfft(y * np.hanning(w)))
        bins = np.fft.rfftfreq(w, 1 / SR)
        cuts = np.unique(np.searchsorted(bins, np.geomspace(lo, hi, groups + 1)))
        power = np.add.reduceat(spec**2, cuts, axis=2)[:, :, :-1]
        return np.maximum(0, power).reshape(len(mono), -1) ** 0.32

    def unit(m):
        return m / (np.linalg.norm(m, axis=1, keepdims=True) + 1e-10)

    env = np.sqrt(
        np.mean(mono[:, : length // 16 * 16].reshape(len(mono), 16, -1) ** 2, axis=2)
    )
    return np.c_[unit(spectrum(1, 210)), 0.82 * unit(spectrum(4, 70)), 0.68 * unit(env)]


def dictionary(features, rms, budget):
    # Weighted k-medoids. Each atom is a real, short, band-limited sound.
    distances = cdist(features, features, "sqeuclidean")
    weights = (rms / (rms.max() + 1e-8)) ** 0.38
    chosen = [int(np.argmax(weights))]
    best = distances[:, chosen[0]]
    for _ in range(1, min(budget, len(rms))):
        j = int(np.argmax(weights * best))
        if best[j] < 0.0001:
            break
        chosen.append(j)
        best = np.minimum(best, distances[:, j])
    for _ in range(6):
        clusters = distances[:, chosen].argmin(axis=1)
        updated = []
        for i, c in enumerate(chosen):
            ids = np.where(clusters == i)[0]
            if len(ids):
                loss = distances[np.ix_(ids, ids)] @ weights[ids]
                c = ids[loss.argmin()]
            updated.append(c)
        if chosen == updated:
            break
        chosen = updated
    return np.array(chosen), distances[:, chosen]


def atoms(x, starts, hop, band, budget, active):
    fade = round(SR * [0.024, 0.032, 0.012, 0.03, 0.024][band])
    size = round(hop) + fade
    padded = np.pad(x, ((size, size * 10), (0, 0)))
    audio = np.stack([padded[size + i : size + i + size] for i in starts])
    level = np.sqrt(np.mean(audio**2, axis=(1, 2)))
    ids = np.where(active & (level > max(level.max() * 0.002, 0.000018)))[0]
    notes = np.full(len(starts), -1, int)
    gains = np.zeros(len(starts))
    bank = []
    if not len(ids):
        return bank, notes, gains
    centers, dist = dictionary(
        features(audio[ids, : round(hop)], band), level[ids], budget
    )
    centers = ids[centers]
    choice = dist.argmin(1)
    # Avoid phase discontinuities by selecting a compatible attack from near ties.
    prev = None
    for j, i in enumerate(ids):
        candidates = np.where(dist[j] < dist[j, choice[j]] + 0.034)[0]
        if prev is not None and ids[j - 1] + 1 == i and len(candidates) > 1:
            tails = audio[centers[candidates], :fade:6].mean(2)
            head = audio[prev, -fade::6].mean(1)
            corr = (
                tails
                @ head
                / (np.linalg.norm(tails, axis=1) * np.linalg.norm(head) + 1e-8)
            )
            choice[j] = candidates[np.argmin(dist[j, candidates] - 0.023 * corr)]
        prev = centers[choice[j]]
    notes[ids] = choice
    ramp = np.sin(np.linspace(0, np.pi / 2, fade)) ** 2
    for j, c in enumerate(centers):
        block = audio[c].copy()
        block[:fade] *= ramp[:, None]
        block[-fade:] *= 1 - ramp[:, None]
        scale = 0.89 / max(abs(block).max(), 1e-7)
        bank.append(block * scale)
        used = ids[choice == j]
        gains[used] = level[used] / level[c] / scale
    return bank, notes, gains


def pattern(name, notes, gains):
    def bars(tokens):
        return (
            "<"
            + "\n    ".join(
                "[" + " ".join(tokens[i : i + 8]) + "]"
                for i in range(0, len(tokens), 8)
            )
            + ">"
        )

    part = bars(["~" if v < 0 else f"{name}:{v}" for v in notes])
    vel = bars([str(round(float(v), 5)) for v in gains])
    return f"  s(`{part}`).gain(`{vel}`)"


def load_audio(source, bpm):
    x = read(source)
    if len(x) < SR // 2 or not np.isfinite(x).all() or np.max(abs(x)) < 0.0001:
        raise ValueError("Use at least half a second of audible material")
    bpm, offset = grid(x, bpm)
    return x, bpm, offset


def arrange(x, output, bpm, offset, budget):
    hop = SR * 30 / bpm
    # Keep exact loops at their original bar count even with an early attack.
    bars = max(1, int(np.ceil(len(x) / (8 * hop) - 0.001)))
    starts = np.rint(np.arange(8 * bars) * hop + offset).astype(int)
    active = starts < len(x)
    parts = []
    bank = {}
    preview = np.zeros_like(x)
    for i, layer in enumerate(split(x)):
        samples, notes, gains = atoms(layer, starts, hop, i, budget[i], active)
        if not samples:
            continue
        name = "ab" + names[i]
        parts.append(pattern(name, notes, gains))
        bank[name] = samples
        for start, index, gain in zip(starts, notes, gains):
            if index < 0:
                continue
            sound = samples[index]
            lo, hi = max(start, 0), min(len(x), start + len(sound))
            preview[lo:hi] += sound[lo - start : hi - start] * round(float(gain), 5)
    if not bank:
        raise ValueError("No usable samples found")
    output.mkdir(parents=True)
    kit = output / "kit"
    kit.mkdir()
    urls = {}
    for name, samples in bank.items():
        urls[name] = []
        for j, sound in enumerate(samples):
            file = kit / f"{name}{j:03}.wav"
            wavfile.write(file, SR, np.rint(sound * 32767).astype("<i2"))
            urls[name].append(
                "data:audio/wav;base64,"
                + base64.b64encode(file.read_bytes()).decode()
            )
    code = f"setcpm({bpm:g} / 4)\nstack(\n" + ",\n".join(parts) + "\n)\n"
    (output / "pattern.strudel").write_text(code, encoding="utf8")
    # Single quotes keep the REPL from parsing data URLs as mini-notation.
    header = "await samples(" + json.dumps(urls).replace('"', "'") + ")\n"
    (output / "ready.js").write_text(header + code, encoding="utf8")
    preview *= 0.95 / max(float(abs(preview).max()), 0.95)
    wavfile.write(output / "preview.wav", SR, np.rint(preview * 32767).astype("<i2"))
