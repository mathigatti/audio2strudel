"""Short Strudel code to play a song live: a few real sounds and three intensities.

python -m audio2strudel.riff song.mp3 -o out --engine path/to/@strudel/web/dist
Needs Demucs (pip install demucs) unless --stems points to a folder with
drums.wav, bass.wav, other.wav and vocals.wav. With --engine it also writes
live.html, a page to play and edit the result with a slider or a camera.
"""

import argparse
import base64
import importlib.util
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile
from scipy.optimize import nnls

from .editor import page
from .live import picture
from .musical import HOLD, attacks, band, extract, merge
from .sampling import SR, load_audio, read

SCENES = ("calm", "middle", "strong")
DRUMS = ("kick", "snare", "hat")
NOTES = ("c", "c#", "d", "d#", "e", "f", "f#", "g", "g#", "a", "a#", "b")
BARS = 4
LIKE = 0.8  # Below this similarity a real loop replaces the detected notes.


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


def choose(views, loud, beat):
    """One typical four-bar block for each third of the range from calm to strong."""
    joined = np.concatenate(
        [v / (np.linalg.norm(v, axis=1).max() + 1e-9) for v in views], axis=1
    )
    blocks = len(joined) // BARS
    flat = joined[: blocks * BARS].reshape(blocks, -1)
    loud = loud[: blocks * BARS].reshape(blocks, BARS)
    level, steady = loud.mean(1), loud.min(1) > 0.25 * loud.mean(1)
    usable = np.flatnonzero((level > 0.15 * level.max()) & steady)
    if len(usable) < 3:
        usable = np.argsort(level)[-3:]
    rank = lambda v: np.argsort(np.argsort(v[usable], kind="stable"))
    push = beat[: blocks * BARS].reshape(blocks, BARS).mean(1)
    order = usable[np.argsort(rank(level) + 2 * rank(push), kind="stable")]
    out = []
    for group in np.array_split(order, min(3, len(order))):
        gaps = np.linalg.norm(flat[group][:, None] - flat[group][None], axis=2)
        out.append(int(group[np.argmin(np.median(gaps, axis=1))]))
    return out


def name(note):
    return NOTES[note % 12] + str(note // 12 - 1)


def bars_text(texts):
    """Shorten repeated bars: one bar, two alternating bars or all four."""
    if len(set(texts)) == 1:
        return texts[0]
    if texts[: len(texts) // 2] == texts[len(texts) // 2 :]:
        texts = texts[: len(texts) // 2]
    return "<" + " ".join(f"[{t}]" if " " in t else t for t in texts) + ">"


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


def build(audio, output, bpm, offset, stems, title="Song"):
    def load(stem):
        x = read(stems / f"{stem}.wav")[: len(audio)]
        return np.pad(x, ((0, len(audio) - len(x)), (0, 0)))

    with ThreadPoolExecutor() as pool:
        drums, low, synth, voice = pool.map(load, ("drums", "bass", "other", "vocals"))
        synth = synth + voice
        beat, tune = (
            found[0]
            for found in pool.map(lambda x: extract(x, bpm, offset), (drums, low))
        )
    hop = SR * 15 / bpm
    count = 16 * max(1, int(np.ceil(len(audio) / (16 * hop) - 1e-6)))
    grid = np.maximum(0, np.rint(np.arange(count) * hop + offset + 0.014 * SR)).astype(
        int
    )
    pad = np.pad(low.mean(1), (SR, SR))
    tune = settle(tune["bass"], attacks(band(pad, 40, 1500), grid + SR, 480)[1])
    starts = np.rint(np.arange(count // 2) * hop * 2 + offset).astype(int)
    views = [picture(x, starts, hop * 2) for x in (drums, low, synth)]
    bars = count // 16
    loud, beats = (
        np.array(
            [
                np.sqrt(np.mean(x[grid[16 * b] :][: round(16 * hop)] ** 2))
                for b in range(bars)
            ]
        )
        for x in (audio, drums)
    )
    blocks = choose(views, loud, beats)
    steps = {**beat, "bass": tune}

    def part(role, block):
        chosen = steps[role][block * BARS * 16 : (block + 1) * BARS * 16]
        return merge(chosen, role in DRUMS)

    used = {v for b in blocks for bar in part("bass", b) for v in bar if v > 0}
    kit = {r: pick_hit(drums, beat, r, grid) for r in DRUMS}
    kit = {r: x / (abs(x).max() + 1e-9) * 0.9 for r, x in kit.items() if x is not None}
    notes = {
        n: x / (abs(x).max() + 1e-9) * 0.9
        for n, x in pick_notes(low, tune, grid, used).items()
    }
    size = round(BARS * 16 * hop)
    scores = {}
    loops, scenes, previews = {"synth": [], "drums": [], "bassline": []}, [], []

    def add_loop(label, x, first, scene, mix):
        # A little of what follows lets the last slice fade out naturally.
        piece = x[first : first + size + round(0.05 * SR)]
        peak = abs(piece).max()
        if peak > 0.01:
            scene[label] = (len(loops[label]), round(float(peak / 0.9), 2))
            loops[label].append(fade(piece / peak * 0.9, 0.001))
            mix[: len(piece)] += piece[: len(mix)]

    for block in blocks:
        first = grid[block * BARS * 16]
        window = slice(first, first + size)
        sources = {"kick": drums, "snare": drums, "hat": drums, "bass": low}
        scene, mix = {}, np.zeros((size, 2))
        add_loop("synth", synth, first, scene, mix)
        level = {}
        for role in (*DRUMS, "bass"):
            pattern = part(role, block)
            dry = np.zeros((size, 2))
            flat = [v for bar in pattern for v in bar]
            if role == "bass":
                if not notes:
                    continue
                for i, note, length in runs(flat):
                    near = min(notes, key=lambda n: abs(n - note))
                    sound = shifted(notes[near], note - near)
                    play(dry, sound, round(i * hop), size=round(length * hop))
            elif role in kit:
                for i in np.flatnonzero(flat):
                    play(dry, kit[role], round(i * hop))
            if dry.any():
                level[role] = dry
                text = drum_text if role != "bass" else lambda _, bar: note_text(bar)
                scene[role] = [bars_text([text(role, bar) for bar in pattern]), 1]
        for role, gain in balance(
            level, {r: sources[r][window] for r in level}
        ).items():
            if gain < 0.02:
                del scene[role]
                continue
            scene[role][1] = round(gain, 2)
        for label, roles, x in (("drums", DRUMS, drums), ("bassline", ("bass",), low)):
            real = x[window]
            if real.std() < 0.04 * audio[window].std():
                continue
            made = sum(level[r] * scene[r][1] for r in roles if r in scene)
            score = likeness(real, made[: len(real)]) if np.any(made) else 0
            scores[f"{SCENES[len(scenes)]} {label}"] = round(score, 2)
            if score >= LIKE:
                mix += made
                continue
            for role in roles:
                scene.pop(role, None)
            add_loop(label, x, first, scene, mix)
        scenes.append(scene)
        previews.append(mix)
    output.mkdir(parents=True)
    (output / "kit").mkdir()

    def url(label, x):
        file = output / "kit" / f"{label}.wav"
        wavfile.write(file, SR, np.rint(np.clip(x, -1, 1) * 32767).astype("<i2"))
        data = base64.b64encode(file.read_bytes()).decode()
        return f"data:audio/wav;base64,{data}"

    bank = {r: [url(r, x)] for r, x in kit.items()}
    if notes:
        bank["bass"] = {name(n): url(f"bass-{name(n)}", x) for n, x in notes.items()}
    for label, sounds in loops.items():
        if sounds:
            bank[label] = [url(f"{label}{i}", x) for i, x in enumerate(sounds)]
    text = program(scenes, bpm, title)
    (output / "pattern.strudel").write_text(text, encoding="utf8")
    header = "await samples(" + json.dumps(bank).replace('"', "'") + ")\n"
    (output / "ready.js").write_text(
        text.replace("// SAMPLES\n", header), encoding="utf8"
    )
    for scene, x in zip(SCENES, previews):
        wavfile.write(
            output / f"{scene}.wav",
            SR,
            np.rint(np.clip(x, -1, 1) * 32767).astype("<i2"),
        )
    return {
        "blocks": blocks,
        "notes": [name(n) for n in notes],
        "scores": scores,
        "text": text,
    }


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


def program(scenes, bpm, title):
    names = SCENES[: len(scenes)]
    order = "<[0 .. 3] [4 .. 7] [8 .. 11] [12 .. 15]>"
    out = [
        f"// {title} · {bpm:g} BPM",
        f"setcpm({bpm:g} / 4)",
        f"const tempo = [{round(bpm * 0.75)}, {round(bpm * 1.15)}] // BPM at energy 0 and 1",
        "",
        "// Energy goes from 0 to 1. The slider or the camera moves it while you play.",
        "const energy = signal(() => globalThis.energy ?? .5)",
        "",
        "// SAMPLES",
        "",
        "// Real loops cut into 16 slices, one per beat. Reorder the numbers to change them.",
        "const loop = (sound, slices) => s(sound).slice(16, slices).end(1).clip(1).release(.03)",
    ]
    for label, scene in zip(names, scenes):
        out += ["", f"const {label} = stack("]
        for role, (text, gain) in scene.items():
            if role in ("synth", "drums", "bassline"):
                line = f'loop("{role}:{text}", "{order}")'
            elif role == "bass":
                line = f'note("{text}").s("bass").clip(1).release(.02)'
            else:
                line = f's("{text}")'
            out.append(f"  {line}.gain({gain:g}),")
        out.append(")")
    return "\n".join(out) + PLAYER.replace("SCENES", ", ".join(names))


PLAYER = """

// Each bar plays the scene for the current energy.
const byEnergy = (...scenes) => {
  const bars = {}
  return new Pattern(state => {
    const bar = state.span.begin.floor().valueOf()
    bars[bar] ??= Math.min(scenes.length - 1, Math.floor((globalThis.energy ?? .5) * scenes.length))
    return scenes[bars[bar]].query(state)
  }).splitQueries()
}

byEnergy(SCENES)
  .lpf(energy.rangex(900, 12000))
"""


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
        "--engine", type=Path, help="Strudel folder, to write live.html"
    )
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"{args.output} already exists")
    audio, bpm, offset = load_audio(args.audio, args.bpm)
    title = args.audio.stem
    with tempfile.TemporaryDirectory() as folder:
        stems = args.stems or separate(args.audio, folder)
        report = build(audio, args.output, bpm, offset, stems, title)
    if args.engine:
        code = (args.output / "ready.js").read_text(encoding="utf8")
        engine = (args.engine / "index.js").read_text(encoding="utf8")
        html = page(code, engine, title)
        (args.output / "live.html").write_text(html, encoding="utf8")
    print(f"{bpm:g} BPM", report["scores"], args.output)


if __name__ == "__main__":
    main()
