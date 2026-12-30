"""Optional: score musical mode per instrument.

python tests/evaluate.py                       random labelled loops
python tests/evaluate.py --seeds 1000 1040     loops not used for tuning
python tests/evaluate.py --audio DIR --labels DIR
Each NAME.wav needs NAME.json with bpm, meter and events: t in seconds, inst
(kick, snare, hihat, bass or lead) and hz for pitched notes. Hits must land on the
same sixteenth-note step. Pitched attacks must also match the MIDI note.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from songs import make

from audio2strudel.musical import ROLES, arrange, expand, extract
from audio2strudel.sampling import grid, load_audio

NAMES = {"hihat": "hat", "hh": "hat"}


def labelled(path, label):
    meta = json.loads(label.read_text())
    truth = {r: set() for r in ROLES}
    for e in meta["events"]:
        role = NAMES.get(e["inst"], e["inst"])
        if role in truth:
            pitch = round(69 + 12 * np.log2(e["hz"] / 440)) if e.get("hz") else 0
            truth[role].add((round(e["t"] * meta["bpm"] / 15), pitch))
    return *load_audio(path, meta["bpm"]), truth


def score(job):
    if isinstance(job, int):
        audio, bpm, truth = make(job)
        audio, bpm, offset = audio, *grid(audio, bpm)
        name = f"seed-{job}"
    else:
        name = job[0].stem
        audio, bpm, offset, truth = labelled(*job)
    patterns = expand(arrange(*extract(audio, bpm, offset)))[0]
    counts = {}
    for role in ROLES:
        steps = patterns[role]
        pitched = role in ("bass", "lead")
        found = {(i, v if pitched else 0) for i, v in enumerate(steps) if v > 0}
        counts[role] = (len(found & truth[role]), len(found), len(truth[role]))
    return name, counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", nargs=2, type=int, default=(0, 40))
    parser.add_argument("--audio", type=Path)
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--show", action="store_true", help="One line per file")
    args = parser.parse_args()
    if args.audio:
        pairs = [
            (f, args.labels / (f.stem + ".json")) for f in args.audio.glob("*.wav")
        ]
        jobs = [p for p in sorted(pairs) if json.loads(p[1].read_text())["meter"] == 4]
    else:
        jobs = list(range(*args.seeds))
    with ProcessPoolExecutor(6) as pool:
        results = list(pool.map(score, jobs))
    total = {r: np.zeros(3, int) for r in ROLES}
    for name, counts in results:
        for role, c in counts.items():
            total[role] += c
        if args.show:
            print(name, *(f"{r} {a}/{b}/{c}" for r, (a, b, c) in counts.items()))
    print(f"{len(results)} files · matched / found / labelled")
    for role, (hit, found, want) in total.items():
        f1 = 2 * hit / max(1, found + want)
        print(
            f"{role:6}{hit:6}/{found:5}/{want:5}  precision {hit / max(1, found):.2f}"
            f"  recall {hit / max(1, want):.2f}  F1 {f1:.2f}"
        )


if __name__ == "__main__":
    main()
