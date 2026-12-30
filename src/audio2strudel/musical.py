"""Editable sixteenth-note sketches for steady 4/4 mixes."""

import json
from itertools import groupby
import numpy as np
from scipy import signal
from scipy.io import wavfile

from .sampling import SR

ROLES = ("kick", "snare", "hat", "bass", "lead")
N = 8192


def spectrum(frame):
    window = np.hanning(len(frame))
    return abs(np.fft.rfft(frame * window, N)) * 2 / window.sum()


def peak(mag, lo, hi):
    left = round(lo * N / SR)
    k = left + np.argmax(mag[left : round(hi * N / SR)])
    a, b, c = mag[k - 1 : k + 2]
    shift = np.clip(0.5 * (a - c) / (a - 2 * b + c - 1e-12), -0.5, 0.5)
    return (k + shift) * SR / N, b


def extract(audio, bpm, offset):
    hop = SR * 15 / bpm
    n = 16 * max(1, int(np.ceil(len(audio) / (16 * hop) - 1e-6)))
    # Undo the sample-bank crossfade lead and the energy detector's one-frame lag.
    phase = round((offset + 0.019 * SR + hop / 2) % hop - hop / 2)
    if abs(phase) < 0.01 * SR:
        phase = 0
    mono = audio.mean(1)
    if np.max(abs(mono)) < np.max(abs(audio)) * 0.1:
        mono = audio[:, 0]
    mono = mono / np.max(abs(mono))
    pad = SR
    x = np.pad(mono, (pad, pad))
    rows = []
    attacks = np.zeros((n, 300))
    for i in range(n):
        start = round(i * hop) + pad + phase
        if start >= len(mono) + pad:
            rows.append([0] * 11)
            continue
        attacks[i] = x[start : start + 300]
        length = min(3600, round(hop))
        attack = spectrum(x[start : start + min(1000, length)])
        tail = spectrum(x[start + length // 3 : start + length])
        f0, lo = peak(attack, 32, 132)
        f1, low = peak(tail, 31, 175)
        f2, high = peak(tail, 175, 1650)
        mid = np.median(attack[350:1400])
        air = np.median(attack[1850:3400])
        # A pitch sweep or fast loss of low energy is evidence for a kick.
        impact = lo if f0 > f1 * 1.24 or lo > low * 2.1 else lo * 0.18
        brightness = np.sqrt(
            np.sum(tail[350:1800] ** 2) / (np.sum(tail[60:1800] ** 2) + 1e-9)
        )
        rows.append(
            [
                impact,
                mid,
                air,
                low,
                high,
                f0,
                f1,
                f2,
                lo,
                brightness,
                peak(attack, 145, 250)[1],
            ]
        )
    data = np.array(rows)
    raw = data[:, :5]
    ref = np.maximum(np.percentile(raw, 96, axis=0), raw.max(axis=0) * 0.45)
    scale = np.maximum(ref, [0.09, 0.002, 0.002, 0.06, 0.04])
    # Match a recurring onset even when a simultaneous bass note obscures the sweep.
    seeds = (data[:, 5] > 1.4 * data[:, 6]) & (raw[:, 0] > 0.55 * scale[0])
    if np.count_nonzero(seeds) >= 3:
        template = np.median(attacks[seeds], axis=0)
        energy = template @ template
        if energy > 0.3 * np.median(np.sum(attacks[seeds] ** 2, axis=1)):
            matches = attacks @ template / (energy + 1e-9)
            raw[matches > 0.78, 0] = np.maximum(raw[matches > 0.78, 0], scale[0])
    patterns = {k: [] for k in ROLES}
    for i, row in enumerate(data):
        impact, mid, air, low, high, _, f1, f2, lo, _, body = row
        k, s, h, b, lead_strength = raw[i] / scale
        prev = raw[i - 1] if i else np.zeros(5)
        kick = k > 0.45 and impact > prev[0] * 1.15
        snare = s > 0.43 and mid > prev[1] * 1.35 and (body > 0.035 or mid > air * 0.75)
        hat = h > 0.27 and air > prev[2] * 1.3 and (not snare or air > mid * 1.6)
        for role, hit, v in [("kick", kick, k), ("snare", snare, s), ("hat", hat, h)]:
            patterns[role].append((2 if v > 0.73 else 1) if hit else 0)
        bass = b > 0.23 and not (kick and f1 < 61 and low < lo * 0.55)
        lead = (
            lead_strength > 0.22
            and not (snare and f2 < 255)
            and (not bass or high > low * 0.32)
        )
        for role, hit, hz in [("bass", bass, f1), ("lead", lead, f2)]:
            patterns[role].append(round(69 + 12 * np.log2(hz / 440)) if hit else 0)
    bars = n // 16
    cutoff = [
        int(v)
        for v in np.clip(
            np.round(np.percentile(data[:, 9].reshape(bars, 16), 70, axis=1) * 12) * 500
            + 700,
            700,
            6700,
        )
    ]
    levels = {}
    for j, role in enumerate(ROLES):
        values = np.where(patterns[role], raw[:, j], 0).reshape(bars, 16).max(1)
        levels[role] = np.where(
            values > 0, np.clip(np.rint(values / scale[j] * 4), 1, 5) / 4, 0
        ).tolist()
    return patterns, levels, cutoff


def tokens(bar, drum):
    out = []
    for value, group in groupby(bar):
        length = len(list(group))
        if value and drum:
            out.extend(["1" if value == 2 else "0.6"] * length)
        else:
            out.append(
                (str(value) if value else "~") + (f"@{length}" if length > 1 else "")
            )
    return " ".join(out)


def compact(patterns):
    result = {}
    for role, steps in patterns.items():
        phrases = {}
        order = []
        for start in range(0, len(steps), 16):
            phrase = tokens(steps[start : start + 16], role in ROLES[:3])
            order.append(phrases.setdefault(phrase, len(phrases)))
        result[role] = dict(phrases=list(phrases), order=order)
    return result


def code(score, bpm):
    lines = [
        f"setcpm({bpm} / 4)",
        "// Mixer: set a level to 0 to mute that part.",
        "const mix = {kick: .78, snare: .44, hat: .16, bass: .46, lead: .23}",
        "// One cutoff per bar for the melodic voices.",
        "const cutoff = " + json.dumps(score["cutoff"]),
    ]
    for name, part in score["parts"].items():
        lines.extend(
            [
                "",
                f"// {name} · "
                + ("accent levels" if name in ROLES[:3] else "MIDI notes"),
                "const " + name + " = [",
            ]
        )
        lines.extend("  '" + p + "'," for p in part["phrases"])
        lines.extend(
            [
                "]",
                "const " + name + "Bars = " + json.dumps(part["order"]),
                "const " + name + "Levels = " + json.dumps(score["levels"][name]),
            ]
        )
    lines.append("""
const playBars = (phrases, order, levels, level, voice) =>
  slowcat(...order.map((id, i) =>
    voice(mini(phrases[id]), cutoff[i]).mul(gain(level * levels[i]))
  ))
const drum = p => gain(p)
stack(
  playBars(kick, kickBars, kickLevels, mix.kick, p =>
    drum(p).freq(49).s('sine').penv(22).pdecay(.055).psustain(0).attack(.001).decay(.18).sustain(0).clip(2)),
  playBars(snare, snareBars, snareLevels, mix.snare, p => stack(
    drum(p).freq(192).s('sine').decay(.085).sustain(0),
    drum(p).s('white').hpf(800).decay(.14).sustain(0))),
  playBars(hat, hatBars, hatLevels, mix.hat, p =>
    drum(p).s('white').hpf(6800).decay(.065).sustain(0)),
  playBars(bass, bassBars, bassLevels, mix.bass, (p, cut) =>
    note(p).s('triangle').lpf(cut).attack(.006).release(.025)),
  playBars(lead, leadBars, leadLevels, mix.lead, (p, cut) =>
    note(p).s('sawtooth').lpf(cut).attack(.01).release(.04))
)""")
    return "\n".join(lines) + "\n"


def render(patterns, levels, cutoff, bpm, length, path):
    """Approximate the five patches using only the transcribed notes and controls."""
    hop = SR * 15 / bpm
    out = np.zeros(length)
    rng = np.random.default_rng(88)
    for role, volume in zip(ROLES, [0.78, 0.44, 0.16, 0.46, 0.23]):
        steps = patterns[role]
        for i, value in enumerate(steps):
            if not value:
                continue
            drum = role in ROLES[:3]
            if not drum and i % 16 and steps[i - 1] == value:
                continue
            start = round(i * hop)
            if start >= length:
                break
            amp = volume * levels[role][i // 16]
            if drum:
                amp *= 1 if value == 2 else 0.6
                dur = min(
                    {"kick": 0.18, "snare": 0.14, "hat": 0.065}[role],
                    hop / SR * (2 if role == "kick" else 1),
                )
            else:
                end = i + 1
                while end % 16 and steps[end] == value:
                    end += 1
                release = 0.025 if role == "bass" else 0.04
                dur = (end - i) * hop / SR + release
            t = np.arange(min(length - start, round(dur * SR))) / SR
            if role == "kick":
                hz = 49 * 2 ** (22 / 12 * np.maximum(0, 1 - t / 0.055))
                y = (
                    np.sin(2 * np.pi * np.cumsum(hz) / SR)
                    * np.maximum(0, 1 - t / 0.18)
                    * np.minimum(1, t / 0.001)
                )
            elif drum:
                filt = signal.butter(
                    2, 800 if role == "snare" else 6800, "highpass", fs=SR, output="sos"
                )
                y = signal.sosfilt(filt, rng.uniform(-1, 1, len(t))) * (1 - t / dur)
                if role == "snare":
                    y += np.sin(2 * np.pi * 192 * t) * np.maximum(0, 1 - t / 0.085)
            else:
                hz = 440 * 2 ** ((value - 69) / 12)
                y = signal.sawtooth(
                    2 * np.pi * hz * t, width=0.5 if role == "bass" else 1
                )
                y = signal.sosfilt(
                    signal.butter(2, cutoff[i // 16], fs=SR, output="sos"), y
                )
                y *= np.minimum(
                    1, t / (0.006 if role == "bass" else 0.01)
                ) * np.minimum(1, (dur - t) / release)
            out[start : start + len(t)] += amp * y
    out = np.tanh(out)
    out[-120:] *= np.linspace(1, 0, 120)
    wavfile.write(
        path, SR, np.rint(np.repeat(out[:, None], 2, axis=1) * 32767).astype("<i2")
    )


def transcribe(audio, output, bpm, offset):
    patterns, levels, cutoff = extract(audio, bpm, offset)
    score = dict(
        bpm=bpm, stepsPerBar=16, parts=compact(patterns), levels=levels, cutoff=cutoff
    )
    if not any(map(any, patterns.values())):
        raise ValueError("No musical parts detected. Try --mode synth or samples.")
    output.mkdir(parents=True)
    (output / "score.json").write_text(json.dumps(score, indent=2), encoding="utf8")
    (output / "ready.js").write_text(code(score, bpm), encoding="utf8")
    render(patterns, levels, cutoff, bpm, len(audio), output / "preview.wav")
