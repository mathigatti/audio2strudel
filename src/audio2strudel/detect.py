"""Find drum hits, a bass line and a lead on a sixteenth-note grid."""

from collections import Counter

import numpy as np
from scipy import signal

from .sampling import SR

ROLES = ("kick", "snare", "hat", "bass", "lead")
DRUMS = ROLES[:3]
HOLD = -1  # A pitched step that continues the previous note.
FRAME = 60
NFFT = 16384


def downmix(audio):
    mono = audio.mean(1)
    if np.max(abs(mono)) < np.max(abs(audio)) * 0.1:
        mono = audio[:, 0]
    return mono / (np.max(abs(mono)) + 1e-9)


def band(x, lo, hi):
    return signal.sosfiltfilt(
        signal.butter(3, (lo, hi), "bandpass", fs=SR, output="sos"), x
    )


def attacks(x, starts, smooth):
    """Peak level just after each step and its rise over the level just before."""
    env = np.sqrt(np.maximum(0, signal.oaconvolve(x * x, np.hanning(smooth), "same")))
    env = env[::FRAME] / np.sqrt(smooth / 2)
    frames = np.rint(starts / FRAME).astype(int)
    around = env[np.clip(frames[:, None] + np.arange(-16, 17), 0, len(env) - 1)]
    best = around[:, 12:29].max(1)
    return best, best - around[:, :13].min(1)


def reference(values):
    return max(np.percentile(values, 97), values.max() * 0.4) + 1e-9


def context(evidence, limit):
    """Nudge doubtful steps toward what the four bars on each side play there."""
    bars = (evidence > limit).reshape(-1, 16).astype(float)
    reach = np.ones((9, 1))
    count = signal.convolve2d(np.ones_like(bars), reach, "same") - 1
    votes = signal.convolve2d(bars, reach, "same") - bars
    usual = np.where(count > 0, votes / np.maximum(count, 1), 0.5)
    return evidence + 0.4 * limit * (usual.ravel() - 0.5)


def noise(x, starts, lo, hi):
    """Median spectral level just after each step and its rise."""
    freq = np.fft.rfftfreq(1024, 1 / SR)
    bins = (freq >= lo) & (freq < hi)

    def level(shift):
        frames = x[starts[:, None] + shift + np.arange(360)] * np.hanning(360)
        return np.median(abs(np.fft.rfft(frames, 1024))[:, bins], axis=1)

    after = np.max([level(s) for s in (0, 120, 240, 360)], axis=0)
    before = np.minimum(level(-600), level(-480))
    return after, after - before, level(960) - before


def nearby(values):
    """Reference level around each step, so quiet passages keep their notes."""
    bars = range(len(values) // 16)
    local = [reference(values[max(0, 16 * b - 64) : 16 * b + 80]) for b in bars]
    return np.repeat(np.maximum(local, 0.3 * reference(values)), 16)


def find_kicks(low, starts, rise):
    """Seed with the strongest low attacks, then match their average waveform."""
    size, lags = round(0.06 * SR), np.arange(-240, 481, 24)
    seeds = np.flatnonzero(rise > 0.6 * reference(rise))
    hits = np.zeros(len(starts))
    where = starts.copy()
    if not len(seeds):
        return hits, where
    cut = lambda i, n: low[starts[i] + lags[:, None] + np.arange(n)]
    first = low[starts[seeds, None] + np.arange(size)]
    # The most typical seed avoids averaging bass notes into the first template.
    unit = first / (np.linalg.norm(first, axis=1, keepdims=True) + 1e-9)
    template = first[np.argmax(np.median(unit @ unit.T, axis=1))]
    for _ in range(3):
        energy = template @ template + 1e-9
        for i in range(len(starts)):
            options = cut(i, size)
            fit = options @ template / energy
            k = np.argmax(fit)
            alike = fit[k] * np.sqrt(energy) / (np.linalg.norm(options[k]) + 1e-9)
            hits[i] = fit[k] if alike > 0.72 else 0
            where[i] = starts[i] + lags[k]
        good = hits > 0.6
        if good.sum() < 2:
            break
        template = np.median(low[where[good, None] + np.arange(size)], axis=0)
    return hits, where


def remove(low, hits, where):
    """Subtract the typical kick so that its tail does not pass for a bass note."""
    good = np.flatnonzero(hits)
    if len(good) < 4:
        return low
    size = round(0.12 * SR)
    clips = low[where[good, None] + np.arange(size)] / hits[good, None]
    shape = np.median(clips, axis=0) * np.minimum(1, np.arange(size, 0, -1) / 1200)
    low = low.copy()
    for i in good:
        low[where[i] : where[i] + size] -= hits[i] * shape
    return low


def spectra(x, starts, hop):
    """Tonal peaks in a window over each step, with the noise floor removed."""
    size = round(max(0.14 * SR, hop * 1.3))
    left = starts + round(hop * 0.55) - size // 2
    window = np.hanning(size)
    frames = x[left[:, None] + np.arange(size)] * window
    mag = abs(np.fft.rfft(frames, NFFT)) * 2 / window.sum()
    floor = np.stack([np.median(p, 1) for p in np.array_split(mag, 24, axis=1)], 1)
    floor = np.repeat(floor, int(np.ceil(mag.shape[1] / 24)), 1)[:, : mag.shape[1]]
    return np.maximum(0, mag - 1.5 * floor)


def salience(mag, notes):
    """Harmonic strength of each candidate note at every step."""
    hz = 440 * 2 ** ((notes - 69) / 12)
    bins = np.rint(np.outer(np.arange(1, 6), hz) * NFFT / SR).astype(int)
    parts = mag[:, np.minimum(bins, mag.shape[1] - 1)]
    total = np.tensordot(parts, 0.7 ** np.arange(5), (1, 0))
    # Without its fundamental, a candidate is probably an octave or more too low.
    return total * np.minimum(1, 5 * parts[:, 0] / (parts.max(1) + 1e-9))


def track(strength, notes, threshold=0.25, change=0.15, floor=0):
    """Best path through one note or silence per step, penalizing note changes."""
    ref = np.maximum(floor, nearby(strength.max(1)))[:, None]
    score = np.column_stack([np.full(len(strength), threshold), strength / ref])
    total = score[0]
    back = []
    for row in score[1:]:
        jump = np.argmax(total)
        stay = total >= total[jump] - change
        back.append(np.where(stay, np.arange(len(total)), jump))
        total = row + np.where(stay, total, total[jump] - change)
    path = [int(np.argmax(total))]
    for b in reversed(back):
        path.append(int(b[path[-1]]))
    path = path[::-1]
    # Let a decaying note ring below the level needed to start one.
    for i in range(1, len(path)):
        if not path[i] and score[i, path[i - 1]] > threshold / 2 and path[i - 1]:
            path[i] = path[i - 1]
    return np.array([0, *notes])[path]


def notes_with_attacks(path, rise, level):
    """Mark held steps, keeping repeated notes that have a clear new attack."""
    again = rise > 0.7 * level
    return [
        int(v) if not v or i % 16 == 0 or path[i - 1] != v or again[i] else HOLD
        for i, v in enumerate(path)
    ]


def extract(audio, bpm, offset):
    hop = SR * 15 / bpm
    n = 16 * max(1, int(np.ceil(len(audio) / (16 * hop) - 1e-6)))
    # Undo the sample-bank crossfade lead and the energy detector's one-frame lag.
    phase = round((offset + 0.019 * SR + hop / 2) % hop - hop / 2)
    if abs(phase) < 0.01 * SR:
        phase = 0
    x = np.pad(downmix(audio), (SR, SR + round(16 * hop)))
    starts = np.rint(np.arange(n) * hop).astype(int) + SR + phase

    low = band(x, 30, 180)
    fit, where = find_kicks(low, starts, attacks(low, starts, 480)[1])
    # The start of a pitch sweep rises faster in this range than a bass note.
    punch = attacks(band(x, 70, 250), starts, 240)[1]
    punch /= reference(punch)
    doubt = context(punch + 0.1 * (fit > 0.3), 0.55)
    kick = np.where((doubt > 0.55) & (punch > 0.2), punch, 0)

    air, air_rise = attacks(band(x, 6500, 11500), starts, 240)
    hat = air_rise / reference(air_rise)
    hat[(context(hat, 0.15) < 0.15) | (air_rise < 0.35 * air)] = 0
    # Medians over many bins respond to noise bursts and ignore steady tones.
    crack, crack_rise, ring = noise(x, starts, 1500, 6000)
    ratio = noise(x, starts, 900, 4000)[1] / (noise(x, starts, 6500, 11500)[1] + 1e-9)
    snare = crack_rise / reference(crack_rise)
    snare[(context(snare, 0.6) < 0.6) | (ratio < 0.5)] = 0
    # The click of a kick is as bright as a snare but does not ring.
    snare[(crack_rise < 0.5 * crack) | (ring < 0.15 * crack_rise)] = 0

    clean = x - low + remove(low, np.where(kick, fit, 0), where)
    mag = spectra(clean, starts, hop)
    lows, highs = np.arange(28, 56), np.arange(53, 90)
    bass_strength = salience(mag, lows)
    bass_path = track(bass_strength, lows)
    lead_strength = salience(mag, highs)
    # Bass harmonics and the snare body often look like melody.
    above = highs - bass_path[:, None]
    lead_strength[np.isin(above, (12, 19, 24, 28, 31, 34, 36))] *= 0.8
    lead_strength[above == 0] = 0
    lead_strength[(snare > 0)[:, None] & (highs < 60)] *= 0.5
    lead_path = track(lead_strength, highs, floor=0.2 * nearby(bass_strength.max(1)))
    _, bass_rise = attacks(band(clean, 40, 400), starts, 480)
    _, lead_rise = attacks(band(clean, 200, 2500), starts, 360)
    bass = notes_with_attacks(bass_path, bass_rise, nearby(bass_rise))
    lead = notes_with_attacks(lead_path, lead_rise, nearby(lead_rise))
    patterns = {"kick": kick, "snare": snare, "hat": hat, "bass": bass, "lead": lead}
    raw = {
        "kick": kick,
        "snare": snare,
        "hat": hat,
        "bass": np.where(bass_path, bass_strength.max(1), 0),
        "lead": np.where(lead_path, lead_strength.max(1), 0),
    }
    levels = {}
    for role, values in raw.items():
        top = values.reshape(-1, 16).max(1)
        ref = np.percentile(top[top > 0], 80) if top.any() else 1
        levels[role] = np.where(
            top > 0, np.clip(np.rint(top / ref * 4), 1, 5) / 4, 0
        ).tolist()
        if role in DRUMS:
            share = values / (np.repeat(top, 16) + 1e-9)
            patterns[role] = np.digitize(share, [1e-6, 0.4, 0.7]).tolist()
    bright = np.percentile(brightness(x, starts, hop).reshape(-1, 16), 70, axis=1)
    cutoff = np.clip(np.rint(bright * 12) * 500 + 700, 700, 6700).astype(int).tolist()
    return patterns, levels, cutoff


def brightness(x, starts, hop):
    """Share of the tonal energy above 1 kHz, late in each step."""
    size = round(hop * 0.6)
    frames = x[starts[:, None] + round(hop * 0.4) + np.arange(size)]
    power = abs(np.fft.rfft(frames * np.hanning(size), 8192)) ** 2
    freq = np.fft.rfftfreq(8192, 1 / SR)
    high = power[:, (freq > 1000) & (freq < 5300)].sum(1)
    return np.sqrt(high / (power[:, (freq > 180) & (freq < 5300)].sum(1) + 1e-9))


def sounding(bar, drum):
    """Hits of a drum bar, or the pitch held at every step of a melodic one."""
    if drum:
        return {i for i, v in enumerate(bar) if v}
    out, note = set(), 0
    for i, v in enumerate(bar):
        note = note if v == HOLD else v
        if note:
            out.add((i, note))
    return out


def similar(a, b):
    return len(a & b) / len(a | b) if a or b else 1.0


def merge(steps, drum):
    """Replace each bar by the most common one that is nearly the same."""
    bars = [tuple(steps[i : i + 16]) for i in range(0, len(steps), 16)]
    kept, target = [], {}
    for bar, _ in Counter(bars).most_common():
        sound = sounding(bar, drum)
        best = max(kept, key=lambda k: similar(sound, k[1]), default=None)
        if best and similar(sound, best[1]) >= 0.75:
            target[bar] = best[0]
        else:
            kept.append((bar, sound))
            target[bar] = bar
    return [list(target[bar]) for bar in bars]


def letter(i):
    return (letter(i // 26 - 1) if i > 25 else "") + chr(65 + i % 26)
