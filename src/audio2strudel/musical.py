"""Editable sixteenth-note sketches for steady 4/4 mixes."""

import json
from collections import Counter
from itertools import pairwise

import numpy as np
from scipy import optimize, signal
from scipy.io import wavfile

from .sampling import SR

ROLES = ("kick", "snare", "hat", "bass", "lead")
DRUMS = ROLES[:3]
ACCENTS = ("0", "0.3", "0.6", "1")
USUAL = (0.78, 0.44, 0.16, 0.46, 0.23)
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


def tokens(bar, drum):
    out = []
    for value in bar:
        if drum and value:
            out.append([ACCENTS[value], 1])
        elif out and (value == HOLD or (not value and out[-1][0] == "~")):
            out[-1][1] += 1
        else:
            out.append([str(value) if value else "~", 1])
    return " ".join(v + (f"@{n}" if n > 1 else "") for v, n in out)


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


def arrange(patterns, levels, cutoff, size=4):
    """Name the repeated sections and list them in playing order."""
    bars = {r: merge(patterns[r], r in DRUMS) for r in ROLES}
    phrases = {r: [] for r in ROLES}
    sections, song, seen = {}, [], []
    for start in range(0, len(cutoff), size):
        part = slice(start, start + size)
        sound = {
            r: {
                (i, h)
                for i, b in enumerate(bars[r][part])
                for h in sounding(b, r in DRUMS)
            }
            for r in ROLES
        }
        count = len(cutoff[part])
        for name, length, other in seen:
            match = [similar(sound[r], other[r]) for r in ROLES if sound[r] or other[r]]
            if (
                length == count
                and min(match, default=1) >= 0.5
                and np.mean(match or 1) >= 0.85
            ):
                break
        else:
            name = letter(len(seen))
            seen.append((name, count, sound))
            section = {}
            for r in ROLES:
                if not sound[r]:
                    continue
                texts = [tokens(b, r in DRUMS) for b in bars[r][part]]
                phrases[r] += [t for t in dict.fromkeys(texts) if t not in phrases[r]]
                loud = [v for v in levels[r][part] if v]
                section[r] = {
                    "bars": [phrases[r].index(t) for t in texts],
                    "level": float(np.rint(np.mean(loud or [1]) * 20) / 20),
                }
            section["cutoff"] = cutoff[part]
            sections[name] = section
        song.append(name)
    return {"phrases": phrases, "sections": sections, "song": song}


def expand(score):
    """Return the step patterns, levels and cutoffs that a score plays."""
    patterns = {r: [] for r in ROLES}
    levels = {r: [] for r in ROLES}
    cutoff = []
    for name in score["song"]:
        section = score["sections"][name]
        cutoff += section["cutoff"]
        for r in ROLES:
            part = section.get(r)
            for i in range(len(section["cutoff"])):
                levels[r].append(part["level"] if part else 0)
                if not part:
                    patterns[r] += [0] * 16
                    continue
                for token in score["phrases"][r][part["bars"][i]].split():
                    value, _, length = token.partition("@")
                    if value == "~":
                        step = 0
                    elif r in DRUMS:
                        step = ACCENTS.index(value)
                    else:
                        step = int(value)
                    hold = HOLD if step and r not in DRUMS else step
                    patterns[r] += [step] + [hold] * (int(length or 1) - 1)
    return patterns, levels, cutoff


def code(score, bpm):
    mix = ", ".join(f"{role}: {level:g}" for role, level in score["mix"].items())
    lines = [
        f"setcpm({bpm:g} / 4)",
        "// Mixer: set a level to 0 to mute that part.",
        "const mix = {" + mix + "}",
        "",
        "// The song: reorder, repeat or remove sections.",
        "const song = [",
    ]
    song = score["song"]
    for i in range(0, len(song), 8):
        lines.append("  " + ", ".join(f"'{n}'" for n in song[i : i + 8]) + ",")
    lines.extend(
        [
            "]",
            "// Effects per section, for example",
            "// A: p => p.lpf(500)   or   B: p => p.hpf(400).room(.4)",
            "const fx = {",
            "}",
        ]
    )
    for name, phrases in score["phrases"].items():
        kind = "accents" if name in DRUMS else "MIDI notes"
        lines.extend(
            ["", f"// {name} · one bar per line · {kind}", f"const {name} = ["]
        )
        lines.extend("  '" + p + "'," for p in phrases)
        lines.append("]")
    lines.extend(
        [
            "",
            "// Each part: line numbers from its list above, one per bar, then its level.",
            "const sections = {",
        ]
    )
    for name, section in score["sections"].items():
        lines.append(f"  {name}: {{")
        for role in ROLES:
            if role in section:
                part = section[role]
                lines.append(f"    {role}: [{part['bars']}, {part['level']:g}],")
        lines.extend([f"    cutoff: {section['cutoff']},", "  },"])
    lines.extend(["}", PLAYER])
    return "\n".join(lines) + "\n"


PLAYER = """
const drum = p => gain(p)
const voices = {
  kick: p => drum(mini(p)).freq(49).s('sine').penv(22).pdecay(.055).psustain(0)
    .attack(.001).decay(.18).sustain(0).clip(2),
  snare: p => stack(
    drum(mini(p)).freq(192).s('sine').decay(.085).sustain(0),
    drum(mini(p)).s('white').hpf(800).decay(.14).sustain(0)),
  hat: p => drum(mini(p)).s('white').hpf(6800).decay(.065).sustain(0),
  bass: (p, cut) => note(mini(p)).s('triangle').lpf(cut).attack(.006).release(.025),
  lead: (p, cut) => note(mini(p)).s('sawtooth').lpf(cut).attack(.01).release(.04),
}
const lines = {kick, snare, hat, bass, lead}
const playBar = (section, i) => stack(...Object.keys(voices).filter(k => section[k]).map(k =>
  voices[k](lines[k][section[k][0][i]], section.cutoff[i]).mul(gain(mix[k] * section[k][1]))
))
slowcat(...song.flatMap(name => sections[name].cutoff.map((_, i) =>
  (fx[name] || (p => p))(playBar(sections[name], i))
)))"""


def stem(role, steps, levels, cutoff, hop, length):
    """Approximate one patch from the transcribed notes and controls."""
    out = np.zeros(length)
    rng = np.random.default_rng(88)
    for i, value in enumerate(steps):
        start = round(i * hop)
        if start >= length:
            break
        if value in (0, HOLD):
            continue
        amp = levels[i // 16]
        if role in DRUMS:
            amp *= float(ACCENTS[value])
            dur = min(
                {"kick": 0.18, "snare": 0.14, "hat": 0.065}[role],
                hop / SR * (2 if role == "kick" else 1),
            )
        else:
            end = i + 1
            while end % 16 and steps[end] == HOLD:
                end += 1
            release = 0.025 if role == "bass" else 0.04
            dur = (end - i) * hop / SR + release
        t = np.arange(min(length - start, round(dur * SR))) / SR
        if role == "kick":
            hz = 49 * 2 ** (22 / 12 * np.maximum(0, 1 - t / 0.055))
            y = np.sin(2 * np.pi * np.cumsum(hz) / SR)
            y *= np.maximum(0, 1 - t / 0.18) * np.minimum(1, t / 0.001)
        elif role in DRUMS:
            cut = 800 if role == "snare" else 6800
            sos = signal.butter(2, cut, "highpass", fs=SR, output="sos")
            y = signal.sosfilt(sos, rng.uniform(-1, 1, len(t))) * (1 - t / dur)
            if role == "snare":
                y += np.sin(2 * np.pi * 192 * t) * np.maximum(0, 1 - t / 0.085)
        else:
            hz = 440 * 2 ** ((value - 69) / 12)
            y = signal.sawtooth(2 * np.pi * hz * t, 0.5 if role == "bass" else 1)
            sos = signal.butter(2, cutoff[i // 16], fs=SR, output="sos")
            y = signal.sosfilt(sos, y)
            y *= np.minimum(1, t / (0.006 if role == "bass" else 0.01))
            y *= np.minimum(1, (dur - t) / release)
        out[start : start + len(t)] += amp * y
    # Relative loudness measured in a browser recording of each part.
    return out * {"snare": 0.88, "hat": 0.78, "lead": 0.87}.get(role, 1)


def balance(mono, stems):
    """Choose part levels whose sum has the recording's energy in each band."""
    edges = [30, 90, 180, 400, 1000, 2500, 6000, 11000]

    def energy(x):
        freq, power = signal.welch(x, SR, nperseg=2048)
        return np.array(
            [power[(freq >= a) & (freq < b)].sum() for a, b in pairwise(edges)]
        )

    target = energy(mono)
    parts = np.array([energy(y) for y in stems])
    active = parts.sum(1) > 0
    usual = np.log(USUAL)

    def error(logs):
        total = np.exp(2 * logs[:-1]) @ parts + 1e-3 * target * np.exp(-2 * logs[-1])
        spectrum = np.log(total / target + 1e-9) + 2 * logs[-1]
        # Without evidence for a change, stay near a mix that works in general.
        return np.concatenate([spectrum, logs[:-1] - usual])

    fit = optimize.least_squares(error, [*usual, 0]).x[:-1]
    gains = np.where(active, np.exp(fit), 0)
    gains *= 0.8 / gains.max()
    return [round(float(max(g, 0.03)), 2) for g in gains]


def transcribe(audio, output, bpm, offset):
    detected = extract(audio, bpm, offset)
    if not any(map(any, detected[0].values())):
        raise ValueError("No musical parts detected. Try --mode synth or samples.")
    arrangement = arrange(*detected)
    patterns, levels, cutoff = expand(arrangement)
    hop = SR * 15 / bpm
    stems = [stem(r, patterns[r], levels[r], cutoff, hop, len(audio)) for r in ROLES]
    mix = balance(downmix(audio), stems)
    score = {
        "bpm": bpm,
        "stepsPerBar": 16,
        "mix": dict(zip(ROLES, mix)),
        **arrangement,
    }
    output.mkdir(parents=True)
    (output / "score.json").write_text(json.dumps(score, indent=2), encoding="utf8")
    (output / "ready.js").write_text(code(score, bpm), encoding="utf8")
    out = np.tanh(np.array(mix) @ np.array(stems))
    out[-120:] *= np.linspace(1, 0, 120)
    wavfile.write(
        output / "preview.wav",
        SR,
        np.rint(np.repeat(out[:, None], 2, axis=1) * 32767).astype("<i2"),
    )
