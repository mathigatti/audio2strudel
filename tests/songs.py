"""Random labelled 4/4 loops with varied kits, basses and leads for tests/evaluate.py."""

import numpy as np
from scipy import signal

SR = 24000
KICKS = ["x...x...x...x...", "x.....x...x.....", "x..x....x.x.....", "x.........x....."]
SNARES = [
    "....x.......x...",
    "........x.......",
    "....x..x.x..x...",
    "................",
]
HATS = ["x.x.x.x.x.x.x.x.", "..x...x...x...x.", "xxxxxxxxxxxxxxxx", "x.xxx.xxx.xxx.xx"]
SCALE = [0, 2, 3, 5, 7, 8, 10, 12]


def make(seed, bars=8):
    """Return audio, bpm and {role: {(step, midi)}}; drums use midi 0."""
    rng = np.random.default_rng(seed)
    bpm = int(rng.integers(85, 146))
    hop = SR * 15 / bpm
    n = bars * 16
    size = round(n * hop)
    mix = np.zeros((5, size + SR))
    truth = {r: set() for r in ("kick", "snare", "hat", "bass", "lead")}
    shift = rng.integers(0, round(0.03 * SR))

    def put(track, step, y, gain):
        i = max(0, round(step * hop + shift + rng.normal(0, 0.002) * SR))
        y = y[: len(mix[0]) - i]
        mix[track, i : i + len(y)] += y * gain

    def noise(count, freq, kind="highpass"):
        sos = signal.butter(2, freq, kind, fs=SR, output="sos")
        return signal.sosfilt(sos, rng.normal(size=count))

    t = np.arange(round(0.4 * SR)) / SR
    base, sweep, rate = rng.uniform(42, 60), rng.uniform(60, 220), rng.uniform(20, 60)
    phase = 2 * np.pi * (base * t + sweep / rate * (1 - np.exp(-t * rate)))
    kick = np.sin(phase) * np.exp(-t * rng.uniform(7, 20))
    kick += (
        rng.uniform(0, 0.3) * noise(len(t), 1500) * np.exp(-t * rng.uniform(80, 300))
    )
    body, crack, tail = (
        rng.uniform(160, 240),
        rng.uniform(700, 2500),
        rng.uniform(12, 35),
    )
    hat_hz, hat_tail = rng.uniform(5000, 8000), rng.uniform(30, 90)
    bars_of = [rng.integers(4) for _ in range(3)]
    fill = {r: rng.integers(0, 16, 2) for r in ("kick", "snare")}
    accents = rng.uniform(0.45, 1, 16)
    for step in range(n):
        bar, pos = divmod(step, 16)
        for track, (role, options) in enumerate(
            [("kick", KICKS), ("snare", SNARES), ("hat", HATS)]
        ):
            hit = options[bars_of[track]][pos] == "x"
            if bar % 4 == 3 and role in fill and pos in fill[role]:
                hit = True
            if not hit:
                continue
            truth[role].add((step, 0))
            if role == "kick":
                y = kick
            elif role == "snare":
                y = 0.35 * noise(len(t), crack) * np.exp(-t * tail)
                y += 0.4 * np.sin(2 * np.pi * body * t) * np.exp(-t * 30)
            else:
                y = noise(len(t), hat_hz) * np.exp(-t * hat_tail) * accents[pos]
            put(track, step, y, rng.uniform(0.8, 1))

    def line(track, role, low, starts, wave, cutoff):
        riff = [low + int(rng.choice(SCALE)) for _ in starts]
        roots = [0, 0, int(rng.choice([-4, 3, 5])), int(rng.choice([-2, 5]))]
        sos = signal.butter(2, cutoff, fs=SR, output="sos")
        decay = rng.uniform(0, 6)
        for bar in range(bars):
            for k, pos in enumerate(starts):
                end = starts[k + 1] if k + 1 < len(starts) else 16
                midi = riff[k] + roots[bar % 4]
                t = np.arange(round((end - pos) * hop * 0.95)) / SR
                hz = 440 * 2 ** ((midi - 69) / 12)
                y = signal.sosfilt(sos, wave(2 * np.pi * hz * t)) * np.exp(-t * decay)
                y *= np.minimum(1, t / 0.004) * np.minimum(1, (t[-1] - t) / 0.01)
                truth[role].add((bar * 16 + pos, midi))
                put(track, bar * 16 + pos, y, 1)

    waves = [np.sin, signal.sawtooth, signal.square]
    for track, role, low, chance, cut in [
        (3, "bass", rng.integers(31, 41), 0.85, rng.uniform(250, 1500)),
        (4, "lead", rng.integers(57, 68), 0.7, rng.uniform(1500, 5000)),
    ]:
        if rng.random() < chance:
            count = rng.integers(3, 8)
            starts = [0, *sorted(2 * rng.choice(np.arange(1, 8), count - 1, False))]
            line(track, role, int(low), starts, waves[rng.integers(3)], cut)
    for y in mix:
        y /= np.max(abs(y)) + 1e-9
    gains = [1, 0.55, 0.22, 0.45, 0.3] * rng.uniform(0.7, 1.3, 5)
    x = gains @ mix
    impulse = rng.normal(size=SR // 3) * np.exp(-np.arange(SR // 3) / SR * 15)
    impulse /= np.linalg.norm(impulse)
    x += rng.uniform(0, 0.2) * signal.fftconvolve(x, impulse)[: len(x)]
    x = np.tanh(1.3 * x / np.max(abs(x)))[:size]
    return np.repeat(x[:, None], 2, 1).astype("f"), bpm, truth
