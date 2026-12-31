"""A whole song as short Strudel code: real sounds, parts, sections and their order.

python -m audio2strudel.song song.mp3 -o out --engine path/to/@strudel/web/dist
Needs Demucs (pip install demucs) unless --stems points to a folder with
drums.wav, bass.wav, other.wav and vocals.wav. With --engine it also writes
editor.html, a page to play and edit the result.
"""

import argparse
import base64
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from itertools import groupby, pairwise
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile
from scipy.optimize import nnls

from .editor import page
from .musical import HOLD, attacks, band, extract, letter, merge
from .sampling import SR, grid, read

DRUMS = ("kick", "snare", "hat")
NOTES = ("c", "c#", "d", "d#", "e", "f", "f#", "g", "g#", "a", "a#", "b")
BARS = 4
GAINS = (0.1, 0.25, 0.5, 1, 2)
FILTERS = [("", 0)]
FILTERS += [("lpf", f) for f in (200, 300, 450, 700, 1000, 1500, 2200, 3300, 5000)]
FILTERS += [("hpf", f) for f in (100, 200, 400, 800, 1600)]
CUTS = np.unique(np.geomspace(1, 512, 28).astype(int))


def curve(kind, cut):
    """Effect of a filter on the compressed spectrogram bands."""
    hz = np.append(CUTS, 513)
    hz = np.sqrt(hz[:-1] * hz[1:]) * SR / 1024
    if not kind:
        return np.ones(len(hz))
    ratio = hz / cut if kind == "lpf" else cut / hz
    return np.maximum((1 + ratio**4) ** -0.25, 0.03)


CURVES = np.array([curve(*f) for f in FILTERS])
LIKE = 0.75  # Below this similarity a real loop replaces the detected notes.


def fade(x, start=0.002, end=0.03):
    x = x.copy()
    a, b = round(start * SR), min(len(x) // 2, round(end * SR))
    x[:a] *= np.linspace(0, 1, a)[:, None]
    x[-b:] *= np.cos(np.linspace(0, np.pi / 2, b))[:, None] ** 2
    return x


def onset(x, at, reach=0.03):
    """Move to just before the steepest rise around a grid step."""
    lo = max(0, at - round(reach * SR))
    piece = abs(x[lo : at + round(reach * SR)]).max(1)
    env = np.convolve(piece, np.ones(48) / 48, "same")
    rise = env[72:] - env[:-72]
    return max(0, lo + int(np.argmax(rise)) - 24) if len(rise) else at


def pick_hit(x, steps, role, grid):
    """Cut the hit of one drum that is loud and has the least company."""
    others = sum((np.array(steps[r]) > 0).astype(int) for r in DRUMS if r != role)
    everyone = np.flatnonzero(sum((np.array(steps[r]) > 0) for r in DRUMS))
    hits = np.flatnonzero(np.array(steps[role]) == 3)
    best, winner = -1, None
    longest = {"kick": 0.4, "snare": 0.4, "hat": 0.18}[role]
    peaks = np.array([abs(x[grid[i] : grid[i] + 1200]).max(initial=0) for i in hits])
    for i, peak in zip(hits, peaks):
        later = everyone[everyone > i]
        room = (grid[later[0]] - grid[i]) / SR if len(later) else longest
        room = min(room, longest)
        score = peak / peaks.max() + room / longest - 1.5 * (others[i] > 0)
        if winner is None or score > best:
            best, winner = score, (i, room)
    if winner is None:
        return None
    start = onset(x, grid[winner[0]])
    return fade(x[start : start + round(max(winner[1] - 0.012, 0.08) * SR)])


def runs(steps):
    """List (first step, note, length) from held steps."""
    out = []
    for i, v in enumerate(steps):
        if v == HOLD and out and out[-1][0] + out[-1][2] == i:
            out[-1][2] += 1
        elif v not in (0, HOLD):
            out.append([i, v, 1])
    return out


def settle(steps, rise):
    """Join repeated notes unless the recording has a clear new attack."""
    strong = np.percentile(rise[rise > 0], 85) if (rise > 0).any() else 0
    out, now = list(steps), 0
    for i, v in enumerate(steps):
        if v > 0:
            if v == now and i % 16 and rise[i] < 0.6 * strong:
                out[i] = HOLD
            now = v
        elif v == 0:
            now = 0
    return out


def likeness(a, b):
    """Similarity of two spectrograms, from 0 to 1."""

    def picture(x):
        spec = signal.stft(x.mean(1), SR, nperseg=2048, noverlap=1024)[2]
        return abs(spec) ** 0.5

    a, b = picture(a), picture(b)
    return float((a * b).sum() / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def pick_notes(x, steps, grid, used, limit=4):
    """Cut a long, steady example of the notes that sound the most."""
    total = {}
    found = {}
    for i, note, size in runs(steps):
        clip = x[grid[i] : grid[i] + round(size * (grid[1] - grid[0]))]
        if len(clip) < 0.1 * SR:
            continue
        parts = [np.sqrt(np.mean(p**2)) for p in np.array_split(clip, 4)]
        score = min(len(clip) / SR, 1.5) * min(parts) ** 0.5
        total[note] = total.get(note, 0) + size * (note in used)
        if score > found.get(note, (0,))[0]:
            found[note] = (score, i, len(clip))
    keep = sorted((n for n in found if total[n]), key=lambda n: -total[n])[:limit]
    out = {}
    for note in sorted(keep):
        _, i, size = found[note]
        start = onset(x, grid[i])
        out[note] = fade(x[start : start + size])
    return out


def name(note):
    return NOTES[note % 12] + str(note // 12 - 1)


def bars_text(texts):
    """Shorten repeated bars: one bar, two alternating bars or runs of equal bars."""
    if len(set(texts)) == 1:
        return texts[0]
    if texts[: len(texts) // 2] == texts[len(texts) // 2 :]:
        texts = texts[: len(texts) // 2]
    out = []
    for text, group in groupby(texts):
        size = len(list(group))
        text = f"[{text}]" if " " in text else text
        out.append(text + (f"!{size}" if size > 1 else ""))
    return "<" + " ".join(out) + ">"


def drum_text(role, bar):
    step = next(s for s in (4, 2, 1) if not any(v for i, v in enumerate(bar) if i % s))
    hits = [role if v else "~" for v in bar[::step]]
    if len(set(hits)) == 1:
        return hits[0] if hits[0] == "~" else f"{role}*{len(hits)}"
    return " ".join(hits)


def note_text(bar):
    out = []
    for v in bar:
        if v == HOLD and out and out[-1][0] != "~":
            out[-1][1] += 1
        elif v in (0, HOLD):
            if out and out[-1][0] == "~":
                out[-1][1] += 1
            else:
                out.append(["~", 1])
        else:
            out.append([name(v), 1])
    if len(out) == 1:
        return out[0][0]
    return " ".join(t + (f"@{n}" if n > 1 else "") for t, n in out)


def play(out, sound, at, gain=1.0, size=None):
    clip = sound if size is None else fade(sound[:size], 0.0005, 0.02)
    end = min(len(out), at + len(clip))
    if end > at:
        out[at:end] += clip[: end - at] * gain


def shifted(sound, semitones):
    rate = 2 ** (semitones / 12)
    where = np.arange(0, len(sound) - 1, rate)
    return np.stack(
        [np.interp(where, np.arange(len(sound)), c) for c in sound.T], axis=1
    )


def onsets(x):
    """Rise in level 100 times per second."""
    size = SR // 100
    env = abs(x[: len(x) // size * size]).mean(1).reshape(-1, size).mean(1)
    return np.maximum(0, np.diff(np.log(0.005 + env)))


def tempo(x):
    """Tempo that keeps a long song on the grid. Whole numbers win when they fit."""
    bpm, hits = grid(x, None)[0], onsets(x)
    turns = 2j * np.pi * np.arange(len(hits)) / 100
    options = bpm + np.arange(-100, 101) / 100
    score = abs(np.exp(np.outer(options / 30, turns)) @ hits)
    if score[100] > 0.95 * score.max():
        return bpm
    return round(float(options[score.argmax()]), 2)


def beat_phase(x, bpm):
    """Position of the first eighth note, a little before its attack."""
    hits, hop = onsets(x), 3000 / bpm
    turn = hits @ np.exp(2j * np.pi * np.arange(len(hits)) / hop)
    return round((np.angle(turn) / (2 * np.pi) * hop + 0.5) * SR / 100 - 0.014 * SR)


def views(x, starts, hop):
    """Compressed spectrogram of each block: (block, bar, time, band)."""
    size = 1024
    x = np.pad(x.mean(1), (SR, SR + round(BARS * 8 * hop)))
    frames = starts[:, None] + SR + (np.arange(4) * hop / 4).astype(int)
    windows = x[frames[..., None] + np.arange(size)] * np.hanning(size)
    power = abs(np.fft.rfft(windows)) ** 2
    out = np.add.reduceat(power, CUTS, axis=-1) ** 0.25
    return out.reshape(-1, BARS, 32, len(CUTS))


def pitches(x, starts):
    """Notes of every block without its loudness: (block, bar, note)."""
    size = 8192
    mono = np.pad(x.mean(1), (0, size))
    power = abs(np.fft.rfft(mono[starts[:, None] + np.arange(size)] * np.hanning(size)))
    keys = np.arange(33, 89)
    hz = 440 * 2 ** ((keys - 69) / 12)
    where = np.fft.rfftfreq(size, 1 / SR)
    near = np.exp(-(((where[:, None] - hz) / (0.02 * hz + 1)) ** 2))
    notes = np.sqrt(power @ near).reshape(-1, BARS, 8 * len(keys))
    # Remove what all notes share, such as noise and the general timbre.
    notes = np.maximum(0, notes - np.median(notes, axis=2, keepdims=True))
    notes /= np.linalg.norm(notes, axis=2, keepdims=True) + 1e-9
    return notes


def off_key(a, b):
    """Error between the notes of every pair of blocks: (block, block)."""
    return 1 - np.einsum("abn,cbn->ac", a, b) / BARS


def turned(x, shift):
    """Start every block some bars later and wrap around."""
    return np.roll(x, -shift, axis=1)


def first_downbeat(x, parts, hop, offset):
    """Eighth note where four-bar phrases start, from where the song changes."""
    count = int((len(x) - offset) / hop) - 1
    starts = np.maximum(0, np.rint(np.arange(count) * hop + offset)).astype(int)
    levels = []
    for part in parts:
        mono = np.pad(part.mean(1), (0, round(2 * hop)))
        frames = mono[starts[:, None] + np.linspace(0, hop, 2048).astype(int)]
        power = abs(np.fft.rfft(frames * np.hanning(2048))) ** 2
        cuts = np.unique(np.geomspace(1, 1024, 12).astype(int))
        level = np.add.reduceat(power, cuts, axis=1) ** 0.25
        levels.append(level / (level.std() + 1e-9))
    level = np.concatenate(levels, axis=1)
    total = np.cumsum(np.pad(level, ((9, 8), (0, 0)), mode="edge"), axis=0)
    after = total[16 : 16 + count] - total[8 : 8 + count]
    before = total[8 : 8 + count] - total[:count]
    change = np.linalg.norm(after - before, axis=1) ** 2
    # A change that peaks at a step marks a boundary. Gradual changes do not.
    peak = np.maximum(0, change - np.maximum(np.roll(change, 2), np.roll(change, -2)))
    return int(np.argmax([peak[p::32].sum() for p in range(32)]))


def explain(view, model):
    """Error of describing each block with each model, for each filter and bar."""
    cross = np.einsum("abtf,cbtf->acbf", view, model)
    own, other = (np.einsum("abtf,abtf->abf", v, v) for v in (view, model))
    top = np.einsum("of,acbf->acbo", CURVES, cross)
    low = np.einsum("of,cbf->cbo", CURVES**2, other)[None]
    gain = np.maximum(top / (low + 1e-9), 0)
    size = own.sum(2)
    # Judge a quiet bar by the level of its block, not by its own.
    floor = np.maximum(size, 0.25 * size.max(1, keepdims=True)) + 1e-9
    error = (size[:, None, :, None] - top * gain) / floor[:, None, :, None]
    return error, gain**2


def group(view, tune, silent, limit):
    """Point each block to an example, with the filter and volume of each bar."""
    errors, gains = [], []
    for shift in range(BARS):
        error, gain = explain(view, turned(view, shift))
        if tune is not None:
            # Two chords with the same timbre are different material. Repeats of the
            # same notes stay below 0.27 because of noise and separation errors.
            extra = np.maximum(0, off_key(tune, turned(tune, shift)) - 0.27)
            error = error + extra[..., None, None]
        errors.append(error + 0.04 * (shift > 0))
        gains.append(gain)
    order = np.argsort(-(view**2).sum((1, 2, 3)), kind="stable")
    kept, out = [], [None] * len(view)

    def best(i, k):
        shift = min(range(BARS), key=lambda r: bare(i, k, r)[0])
        return (*bare(i, k, shift), shift)

    def bare(i, k, shift):
        """Prefer no filter, then one filter, then one filter for each bar."""
        error, gain = errors[shift], gains[shift]
        steady = error[i, k].mean(0)
        bars = np.arange(BARS)
        one = int(steady.argmin())
        each = error[i, k].argmin(1)
        options = [
            (steady[0], [0] * BARS),
            (steady[one] + 0.03, [one] * BARS),
            (error[i, k][bars, each].mean() + 0.06, list(each)),
        ]
        cost, curves = min(options, key=lambda o: o[0])
        return cost, curves, gain[i, k][bars, curves]

    for i in order:
        if silent[i]:
            continue
        fit = min(kept, key=lambda k: best(i, k)[0], default=None)
        if fit is None or best(i, fit)[0] > limit:
            kept.append(i)
            fit = i
        out[i] = (int(fit), *best(i, fit)[1:])
    return out


def unify(table, seen, limits):
    """Reuse an earlier section when its effects also fit a later block."""

    def miss(part, block, example, curves, gains, shift):
        a = seen[part][block]
        b = (
            turned(seen[part], shift)[example]
            * CURVES[curves][:, None]
            * rounded(gains)[:, None, None]
        )
        return ((a - b) ** 2).sum() / (a**2).sum()

    earlier = {}
    for block in range(len(next(iter(table.values())))):
        now = {p: t[block] for p, t in table.items() if t[block]}
        key = tuple((p, found[0]) for p, found in now.items())
        for old in earlier.setdefault(key, []):
            extra = [
                miss(p, block, *old[p]) - max(miss(p, block, *now[p]), 0.5 * limits[p])
                for p in now
            ]
            if max(extra, default=0) < 0.12:
                for p in now:
                    table[p][block] = old[p]
                break
        else:
            earlier[key].append(now)


def twins(table, seen, tunes, mix, tune, levels):
    """Blocks that sound the same as a whole share every part.

    A separator may split one synth between two parts differently in each repeat.
    """

    def gap(view, a, b):
        x, y = view[a], view[b]
        gain = (x * y).sum() / ((y**2).sum() + 1e-9)
        return ((x - gain * y) ** 2).sum() / ((x**2).sum() + 1e-9)

    def filtered(found):
        return sum(c > 0 for c in found[1]) >= 3

    root = {}
    for b in range(len(mix)):
        alike = [
            (gap(mix, b, a) + max(0, tune[b, a] - 0.27), a)
            for a in range(b)
            if root[a] == a
        ]
        cost, a = min(alike, default=(1, b))
        root[b] = a if cost < 0.1 else b
        if root[b] == b:
            continue
        for part, found in table.items():
            quiet = max(levels[part][a], levels[part][b]) < 0.08
            notes = 0 if tunes[part] is None else tunes[part][b, a]
            same = notes < 0.4 and gap(seen[part], b, a) < 0.35
            if found[a] and found[b]:
                # Keep a filter that lasts the whole block. It is part of the song.
                same = same and filtered(found[a]) == filtered(found[b])
            if quiet or (found[a] and found[b] and same):
                found[b] = found[a]


def rounded(gains):
    """Square root of the volumes that the code will use, to match the spectrogram."""
    return np.sqrt(steps(gains))


def steps(gains):
    def near(value):
        return min(GAINS, key=lambda g: abs(np.log((value + 1e-3) / g)))

    # Small changes in volume are not worth the extra code.
    if max(gains) < 2.5 * min(gains):
        return [near(float(np.median(gains)))] * len(gains)
    return [near(v) for v in gains]


def number(value):
    return f"{value:g}".removeprefix("0") if value < 1 else f"{value:g}"


def effects(curves, gains, shift):
    """Filter and volume as Strudel code, one value for each bar if they change."""

    def text(values):
        if len(set(values)) == 1:
            return number(values[0])
        half = len(values) // 2
        if values[:half] == values[half:]:
            values = values[:half]
        return '"<' + " ".join(map(number, values)) + '>"'

    out = f".early({shift})" if shift else ""
    for kind, off in (("lpf", 12000), ("hpf", 20)):
        cuts = [FILTERS[c][1] if FILTERS[c][0] == kind else off for c in curves]
        if sum(c != off for c in cuts) >= 2:
            out += f".{kind}({text(cuts)})"

    volumes = steps(gains)
    if set(volumes) != {1}:
        out += f".postgain({text(volumes)})"
    return out


def process(x, effect, bar):
    """Approximate the generated effects for the offline preview."""
    x = x.copy()
    shift = re.search(r"\.early\((\d)\)", effect)
    if shift:
        x = np.roll(x, -round(int(shift[1]) * bar), axis=0)
    for kind, value in re.findall(r"\.(lpf|hpf|postgain)\(([^)]*)\)", effect):
        values = [float(v) for v in value.strip('"<>').split()]
        parts = np.zeros_like(x)
        for v in set(values):
            y = x * v
            if kind != "postgain":
                form = "lowpass" if kind == "lpf" else "highpass"
                sos = signal.butter(2, min(v, 11500), form, fs=SR, output="sos")
                y = signal.sosfilt(sos, x, axis=0)
            for b in range(BARS):
                if values[b % len(values)] == v:
                    parts[round(b * bar) : round((b + 1) * bar)] = y[
                        round(b * bar) : round((b + 1) * bar)
                    ]
        x = parts
    return x


def quieter(line, factor):
    return re.sub(
        r"\.gain\(([\d.]+)\)",
        lambda m: f".gain({number(float(f'{float(m[1]) * factor:.2g}'))})",
        line,
    )


def level(x):
    return float(np.sqrt(np.mean(x**2))) if len(x) else 0.0


class Kit:
    """Single hits and bass notes cut from the separated parts."""

    def __init__(self, drums, low, bpm, grid):
        self.hop, self.grid = SR * 15 / bpm, grid
        with ThreadPoolExecutor() as pool:
            beat, tune = (
                found[0]
                for found in pool.map(lambda x: extract(x, bpm, 0), (drums, low))
            )
        pad = np.pad(low.mean(1), (SR, SR + round(16 * self.hop)))
        rise = attacks(band(pad, 40, 1500), grid + SR, 480)[1]
        self.steps = {**beat, "bass": settle(tune["bass"], rise)}
        hits = {r: pick_hit(drums, beat, r, grid) for r in DRUMS}
        used = {v for v in self.steps["bass"] if v > 0}
        self.notes = pick_notes(low, self.steps["bass"], grid, used)
        self.hits = {r: x for r, x in hits.items() if x is not None and x.any()}
        for sounds in (self.hits, self.notes):
            for key, x in sounds.items():
                sounds[key] = x / (abs(x).max() + 1e-9) * 0.9

    def bars(self, role, block):
        span = slice(block * BARS * 16, (block + 1) * BARS * 16)
        return merge(self.steps[role][span], role in DRUMS)

    def drums(self, block, real):
        dry, text = {}, {}
        for role, hit in self.hits.items():
            bars = self.bars(role, block)
            x = np.zeros_like(real)
            for i in np.flatnonzero([v for bar in bars for v in bar]):
                play(x, hit, round(i * self.hop))
            if x.any():
                dry[role] = x
                text[role] = bars_text([drum_text(role, bar) for bar in bars])
        gains = balance(dry, {r: real for r in dry})
        # A single hit should not be louder than the loudest one in the recording.
        most = float(abs(real).max())
        gains = {r: round(min(g, most), 2) for r, g in gains.items() if g >= 0.02}
        made = sum((dry[r] * g for r, g in gains.items()), np.zeros_like(real))
        lines = [f's("{text[r]}").gain({number(g)})' for r, g in gains.items()]
        return lines, made

    def bass(self, block, real):
        bars = self.bars("bass", block)
        x = np.zeros_like(real)
        if not self.notes:
            return [], x
        for i, note, size in runs([v for bar in bars for v in bar]):
            near = min(self.notes, key=lambda n: abs(n - note))
            sound = shifted(self.notes[near], note - near)
            play(x, sound, round(i * self.hop), size=round(size * self.hop))
        if not x.any():
            return [], x
        most = float(abs(real).max())
        gain = round(min(level(real) / level(x), most), 2)
        text = bars_text([note_text(bar) for bar in bars])
        line = f'note("{text}").s("bass").clip(1).release(.02).gain({number(gain)})'
        return [line], x * gain


def build(audio, output, stems, title="Song", bpm=None, limits=None):
    limits = {"beat": 0.2, "bass": 0.22, "synth": 0.22, "voice": 0.15, **(limits or {})}

    def load(stem):
        x = read(stems / f"{stem}.wav")[: len(audio)]
        return np.pad(x, ((0, len(audio) - len(x)), (0, 0)))

    names = ("drums", "bass", "other", "vocals")
    with ThreadPoolExecutor() as pool:
        sources = dict(zip(("beat", "bass", "synth", "voice"), pool.map(load, names)))
    # Leave room for sums that are louder than the limited recording.
    room = 0.75 / float(abs(audio).max())
    audio, sources = audio * room, {k: x * room for k, x in sources.items()}
    pulse = sources["beat"] if sources["beat"].std() > 0.1 * audio.std() else audio
    bpm = bpm or tempo(pulse)
    eighth = SR * 30 / bpm
    offset = beat_phase(pulse, bpm)
    phrase = first_downbeat(audio, list(sources.values()), eighth, offset)
    # Silence before the song, so that it starts inside a complete four-bar block.
    lead = round(((32 - phrase) % 32) * eighth - offset)
    if lead < 0:
        audio = audio[-lead:]
        sources = {k: x[-lead:] for k, x in sources.items()}
        lead = 0
    skip = int(lead // (8 * eighth))
    if (skip + 1) * 8 * eighth - lead < 0.5 * eighth:
        skip += 1
    bar = 8 * eighth
    blocks = int(np.ceil((lead + len(audio)) / (BARS * bar) - 0.02))
    total = round(blocks * BARS * bar) + SR

    def place(x):
        return np.pad(x, ((lead, max(0, total - lead - len(x))), (0, 0)))[:total]

    audio = place(audio)
    sources = {k: place(x) for k, x in sources.items()}
    # A separator always leaves some bleed. Fold a faint voice into the synth.
    if sources["voice"].std() < 0.5 * sources["synth"].std():
        sources["synth"] = sources["synth"] + sources.pop("voice")
    size = round(BARS * bar)
    spans = [
        slice(round(b * BARS * bar), round(b * BARS * bar) + size)
        for b in range(blocks)
    ]
    steps16 = np.rint(np.arange(blocks * BARS * 16) * eighth / 2 + 0.014 * SR).astype(
        int
    )
    starts = np.rint(np.arange(blocks * BARS * 8) * eighth).astype(int)
    kit = Kit(sources["beat"], sources["bass"], bpm, steps16)

    loud = np.array([level(audio[s]) for s in spans])
    levels, tunes, whole = {}, {}, views(audio, starts, eighth)
    table, seen, code, dry, bank, scores = {}, {}, {}, {}, {}, {}
    for part, x in sources.items():
        # Ignore the attack of the next block, which starts slightly early.
        own = np.array([level(x[s][: -round(0.04 * SR)]) for s in spans])
        levels[part] = own / (loud + 1e-9)
        silent = own < np.maximum(0.05 * own.max(), 0.02 * loud)
        seen[part] = views(x, starts, eighth)
        tunes[part] = None if part == "beat" else pitches(x, starts)
        table[part] = group(seen[part], tunes[part], silent, limits[part])
    keys = {p: t if t is None else off_key(t, t) for p, t in tunes.items()}
    everything = pitches(audio, starts)
    twins(table, seen, keys, whole, off_key(everything, everything), levels)
    unify(table, seen, limits)
    for part, x in sources.items():
        examples = [found[0] for found in table[part] if found]
        if part in ("synth", "voice") and examples:
            # These are always loops, so one function plays any of them by number.
            peak = max(float(abs(x[spans[b]]).max()) for b in examples)
            gain = number(round(peak / 0.9, 2))
            code[part] = [f"(n, beats) => loop('{part}' + n, beats).gain({gain})"]
        for k, block in enumerate(dict.fromkeys(examples), 1):
            label, real = f"{part}{k}", x[spans[block]]
            # Exactly four bars. Strudel cuts the whole file into 16 equal slices.
            piece = real
            if part in ("synth", "voice"):
                bank[label] = fade(piece / peak * 0.9, 0.001, 0.005)
                dry[part, block] = (f"{part}({k})", real)
                continue
            lines, made = [], None
            if part in ("beat", "bass"):
                lines, made = getattr(kit, "drums" if part == "beat" else "bass")(
                    block, real
                )
                scores[label] = round(likeness(real, made), 2) if lines else 0
            if not lines or scores[label] < LIKE:
                peak = float(abs(piece).max())
                bank[label] = fade(piece / peak * 0.9, 0.001, 0.005)
                lines, made = (
                    [f'loop("{label}").gain({number(round(peak / 0.9, 2))})'],
                    real,
                )
            code[label], dry[part, block] = lines, (label, made)

    sections, order, preview = {}, [], np.zeros_like(audio)
    for b, span in enumerate(spans):
        items = []
        for part in sources:
            if table[part][b]:
                block, *change = table[part][b]
                effect = effects(*change)
                label, made = dry[part, block]
                items.append(label + effect)
                preview[span] += process(made, effect, bar)
        order.append(
            sections.setdefault(tuple(items), letter(len(sections))) if items else ""
        )
    # Hits are peakier than a mastered song. Lower everything instead of clipping.
    peak = float(np.percentile(abs(preview).max(1), 99.95))
    if peak > 0.95:
        preview *= 0.95 / peak
        code = {
            k: [quieter(v, 0.95 / peak) for v in lines] for k, lines in code.items()
        }
    if any('s("' in line and "loop" not in line for v in code.values() for line in v):
        bank.update({r: x for r, x in kit.hits.items()})
    pitched = any('.s("bass")' in line for v in code.values() for line in v)
    text = program(code, sections, order, skip, bpm, title, lead / SR)
    save(output, text, bank, kit.notes if pitched else {}, preview[lead:], bpm)
    return {
        "bpm": bpm,
        "sections": len(sections),
        "blocks": blocks,
        "order": " ".join(o or "-" for o in order),
        "parts": {p: len({f[0] for f in t if f}) for p, t in table.items()},
        "scores": scores,
        "lines": len(text.splitlines()),
        "seconds": round(sum(map(len, bank.values())) / SR),
    }


def save(output, text, bank, notes, preview, bpm):
    output.mkdir(parents=True)
    (output / "kit").mkdir()

    def url(label, x):
        file = output / "kit" / f"{label}.flac"
        # Parts that are nearly mono need half the space.
        side = level(x[:, 0] - x[:, 1])
        x = x.mean(1, keepdims=True) if side < 0.1 * level(x) else x
        raw = np.rint(np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
        form = f"-f s16le -ar {SR} -ac {x.shape[1]}".split()
        subprocess.run(
            ["ffmpeg", "-v", "error", *form, "-i", "-", str(file)],
            input=raw,
            check=True,
        )
        data = base64.b64encode(file.read_bytes()).decode()
        return f"data:audio/flac;base64,{data}"

    with ThreadPoolExecutor(4) as pool:
        urls = {k: [u] for k, u in zip(bank, pool.map(url, bank, bank.values()))}
    if notes:
        urls["bass"] = {name(n): url(f"bass-{name(n)}", x) for n, x in notes.items()}
    (output / "pattern.strudel").write_text(text, encoding="utf8")
    header = "await samples(" + json.dumps(urls).replace('"', "'") + ")\n"
    (output / "ready.js").write_text(
        text.replace("// SAMPLES\n", header), encoding="utf8"
    )
    (output / "score.json").write_text(json.dumps({"bpm": bpm}), encoding="utf8")
    preview = np.clip(preview, -1, 1)
    wavfile.write(output / "preview.wav", SR, np.rint(preview * 32767).astype("<i2"))


def balance(parts, sources):
    """Levels that give the drums and the bass the energy of the recording by band."""

    def energy(x):
        freq, power = signal.welch(x.mean(1), SR, nperseg=2048)
        edges = [30, 90, 180, 400, 1000, 2500, 6000, 11900]
        return np.array(
            [power[(freq >= a) & (freq < b)].sum() for a, b in pairwise(edges)]
        )

    out = {}
    if "bass" in parts:
        out["bass"] = float(sources["bass"].std() / (parts["bass"].std() + 1e-9))
    roles = [r for r in DRUMS if r in parts]
    if roles:
        goal = energy(sources[roles[0]])
        weight = 1 / (goal + 0.02 * goal.max())
        table = np.array([energy(parts[r]) for r in roles]).T
        found = nnls(table * weight[:, None], goal * weight)[0]
        out.update(zip(roles, map(float, np.sqrt(found))))
    return out


def program(code, sections, order, skip, bpm, title, lead):
    out = [
        f"// {title} · {bpm:g} BPM",
        f"setcpm({bpm:g} / 4)",
        "// SAMPLES",
        "",
        "// Plays a recording of four bars beat by beat. Pass other numbers to reorder it.",
        'const loop = (sound, beats = "<[0 .. 3] [4 .. 7] [8 .. 11] [12 .. 15]>") =>',
        "  s(sound).slice(16, beats).end(1).clip(1).attack(.004).release(.004)",
        "",
        "// Parts",
    ]
    for label, lines in code.items():
        if len(lines) == 1:
            out.append(f"const {label} = {lines[0]}")
        else:
            out += [f"const {label} = stack(", *(f"  {x}," for x in lines), ")"]
    out += ["", "// Sections"]
    for items, label in sections.items():
        out.append(f"const {label} = stack({', '.join(items)})")
    out += ["", "// Song: [bars, section]", "arrange("]
    at = 0
    for label, run in groupby(order):
        bars = len(list(run)) * BARS
        entry = label or "silence"
        seconds = round(max(0, at * 240 / bpm - lead))
        if at == 0 and skip:
            bars -= skip
            entry += f".early({skip})" if label else ""
            at = skip
        at += bars
        if bars:
            stamp = f"{seconds // 60}:{seconds % 60:02}"
            out.append(f"  [{bars}, {entry}], // {stamp}")
    return "\n".join([*out, ")"]) + "\n"


def separate(source, folder):
    """Split a song with Demucs. It takes about 1.5 times the song length on a CPU."""
    if not importlib.util.find_spec("demucs"):
        raise SystemExit("Install Demucs (pip install demucs) or pass --stems FOLDER.")
    command = [sys.executable, "-m", "demucs", "-n", "htdemucs", "-o", folder, source]
    subprocess.run(list(map(str, command)), check=True)
    return next(Path(folder).glob("*/*/drums.wav")).parent


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("audio", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--stems", type=Path, help="Folder with the separated parts")
    parser.add_argument("--bpm", type=float)
    parser.add_argument(
        "--engine", type=Path, help="Strudel folder, to write editor.html"
    )
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"{args.output} already exists")
    audio = read(args.audio)
    title = args.audio.stem
    with tempfile.TemporaryDirectory() as folder:
        stems = args.stems or separate(args.audio, folder)
        report = build(audio, args.output, stems, title, args.bpm)
    if args.engine:
        code = (args.output / "ready.js").read_text(encoding="utf8")
        engine = (args.engine / "index.js").read_text(encoding="utf8")
        html = page(code, engine, title)
        (args.output / "editor.html").write_text(html, encoding="utf8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
