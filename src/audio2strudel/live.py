"""Playable arrangement: sounds cut from separated stems, named sections."""

import base64
import json
from collections import Counter

import numpy as np
from scipy import signal
from scipy.io import wavfile

from .musical import letter
from .sampling import SR, atoms, read

# name: (sample budget, feature band)
LAYERS = {
    "kick": (24, 0),
    "snare": (40, 1),
    "hat": (24, 2),
    "bass": (56, 3),
    "synth": (110, 4),
    "voice": (60, 4),
}
STEP = 8


def layers(stems, length):
    """Split the drum stem by range; keep the others whole."""

    def load(name):
        x = read(stems / f"{name}.wav")[:length]
        return np.pad(x, ((0, length - len(x)), (0, 0)))

    def low(x, hz):
        sos = signal.butter(4, hz, fs=SR, output="sos")
        return signal.sosfiltfilt(sos, x, axis=0).astype("f")

    drums = load("drums")
    kick, body = low(drums, 150), low(drums, 5000)
    out = {
        "kick": kick,
        "snare": body - kick,
        "hat": drums - body,
        "bass": load("bass"),
        "synth": load("other"),
        "voice": load("vocals"),
    }
    # A separator always leaves some bleed. Fold a nearly silent voice into the synth.
    if out["voice"].std() < 0.2 * out["synth"].std():
        out["synth"] = out["synth"] + out.pop("voice")
    return out


def picture(x, starts, hop):
    """Compressed spectrogram of every bar, to decide which bars sound alike."""
    size = 1024
    x = np.pad(x.mean(1), (SR, SR + round(STEP * hop)))
    frames = starts[:, None] + SR + (np.arange(6) * hop / 6).astype(int)
    windows = x[frames[..., None] + np.arange(size)] * np.hanning(size)
    power = abs(np.fft.rfft(windows)) ** 2
    cuts = np.unique(np.geomspace(1, size // 2, 28).astype(int))
    return (np.add.reduceat(power, cuts, axis=-1) ** 0.25).reshape(
        len(starts) // STEP, -1
    )


def repeats(views, size, limit):
    """Point every group of bars to an earlier group that sounds alike in all parts."""
    bars = len(views[0])
    source = list(range(bars))
    kept = []
    for start in range(0, bars - size + 1, size):

        def gap(k):
            gaps = []
            for view in views:
                a, b = view[start : start + size], view[k : k + size]
                loud = np.median(np.linalg.norm(view, axis=1)) * np.sqrt(size)
                gaps.append(
                    np.linalg.norm(a - b) / max(np.linalg.norm(a), 0.3 * loud, 1e-9)
                )
            return max(gaps)

        best = min(kept, key=gap, default=None)
        if best is not None and gap(best) < limit:
            source[start : start + size] = range(best, best + size)
        else:
            kept.append(start)
    return source


def reuse(view, limit):
    """Point every bar to the first bar that sounds nearly the same."""
    same, kept = [], []
    loud = np.median(np.linalg.norm(view, axis=1)) + 1e-9
    for i, row in enumerate(view):
        gaps = [
            np.linalg.norm(row - view[k]) / max(np.linalg.norm(row), 0.3 * loud)
            for k in kept
        ]
        if gaps and min(gaps) < limit:
            same.append(kept[int(np.argmin(gaps))])
        else:
            kept.append(i)
            same.append(i)
    return same


def build(audio, output, bpm, offset, stems, limit=0.25, size=4, alike=0.45, scale=1):
    hop = SR * 30 / bpm
    bars = max(1, int(np.ceil(len(audio) / (STEP * hop) - 0.001)))
    starts = np.rint(np.arange(STEP * bars) * hop + offset).astype(int)
    active = starts < len(audio)
    parts, bank, preview = {}, {}, np.zeros_like(audio)
    split = layers(stems, len(audio))
    views = {name: picture(x, starts, hop) for name, x in split.items()}
    group = repeats(list(views.values()), size, alike)
    for name, x in split.items():
        budget, kind = LAYERS[name]
        samples, notes, gains = atoms(
            x, starts, hop, kind, round(budget * scale), active
        )
        if not samples:
            continue
        close = reuse(views[name], limit)
        same = [close[g] for g in group]
        lines, order = [], []
        for bar, source in enumerate(same):
            pick = slice(source * STEP, source * STEP + STEP)
            line = " ".join(
                "~" if n < 0 else f"{n}:{g:.2g}"
                for n, g in zip(notes[pick], gains[pick])
            )
            if line not in lines:
                lines.append(line)
            order.append(lines.index(line))
            for k in range(STEP):
                n, at = notes[source * STEP + k], starts[bar * STEP + k]
                if n < 0:
                    continue
                lo, hi = max(at, 0), min(len(audio), at + len(samples[n]))
                if hi > lo:
                    gain = float(f"{gains[source * STEP + k]:.2g}")
                    preview[lo:hi] += samples[n][lo - at : hi - at] * gain
        parts[name] = (lines, order)
        bank[name] = samples
    names, sections, song = {}, {}, []
    for start in range(0, bars, size):
        key = tuple(tuple(parts[p][1][start : start + size]) for p in parts)
        if key not in names:
            names[key] = letter(len(names))
            sections[names[key]] = dict(zip(parts, map(list, key)))
        song.append(names[key])
    output.mkdir(parents=True)
    (output / "kit").mkdir()
    urls = {}
    for name, samples in bank.items():
        urls["a2s" + name] = []
        for j, sound in enumerate(samples):
            file = output / "kit" / f"{name}{j:03}.wav"
            wavfile.write(file, SR, np.rint(sound * 32767).astype("<i2"))
            data = base64.b64encode(file.read_bytes()).decode()
            urls["a2s" + name].append(f"data:audio/wav;base64,{data}")
    text = program(parts, sections, song, bpm)
    (output / "pattern.strudel").write_text(text, encoding="utf8")
    header = "await samples(" + json.dumps(urls).replace('"', "'") + ")\n"
    (output / "ready.js").write_text(
        text.replace("// SAMPLES\n", header), encoding="utf8"
    )
    (output / "score.json").write_text(json.dumps({"bpm": bpm}), encoding="utf8")
    preview *= 0.95 / max(float(abs(preview).max()), 0.95)
    wavfile.write(output / "preview.wav", SR, np.rint(preview * 32767).astype("<i2"))
    return {
        "lines": {p: len(v[0]) for p, v in parts.items()},
        "sections": len(sections),
        "song": song,
        "code": len(text),
        "bank_seconds": sum(len(s) for b in bank.values() for s in b) / SR,
        "top": Counter(song).most_common(3),
    }


def program(parts, sections, song, bpm):
    out = [f"setcpm({bpm:g} / 4)", "// Set a level to 0 to mute that part."]
    out.append("const mix = {" + ", ".join(f"{p}: 1" for p in parts) + "}")
    out += ["", "// Reorder, repeat or remove sections.", "const song = ["]
    for i in range(0, len(song), 8):
        out.append("  " + ", ".join(f"'{n}'" for n in song[i : i + 8]) + ",")
    out += [
        "]",
        "// Effects per section, for example  A: p => p.lpf(500)",
        "const fx = {",
        "}",
    ]
    out += [
        "// Effects per part, for example  bass: p => p.lpf(300)",
        "const partFx = {",
        "}",
    ]
    out += [
        "",
        "// Which line each part plays in every bar of a section.",
        "const sections = {",
    ]
    for name, section in sections.items():
        out.append(
            f"  {name}: {{" + ", ".join(f"{p}: {v}" for p, v in section.items()) + "},"
        )
    out += [
        "}",
        "",
        "// One bar per line, eight steps, sample:volume.",
        "const lines = {",
    ]
    for name, (lines, _) in parts.items():
        out += [f"  {name}: [", *(f"    '{t}'," for t in lines), "  ],"]
    out.append("}")
    return "\n".join(out) + "\n\n// SAMPLES\n" + PLAYER


PLAYER = """const same = p => p
const playLine = (part, line) => {
  const steps = mini(line)
  return n(steps.fmap(v => [].concat(v)[0])).s('a2s' + part)
    .gain(steps.fmap(v => [].concat(v)[1] * mix[part]))
}
slowcat(...song.flatMap(name => sections[name][Object.keys(lines)[0]].map((_, bar) =>
  (fx[name] || same)(stack(...Object.keys(lines).map(part =>
    (partFx[part] || same)(playLine(part, lines[part][sections[name][part][bar]]))
  )))
)))
"""
