"""Build sample-based Strudel arrangements locally."""

import argparse
import subprocess
from pathlib import Path

from .sampling import arrange


def convert(source, output="out", *, bpm=None, budget=(72, 112, 56)):
    """Write an arrangement into a new directory and return its ready.js path."""
    src = Path(source)
    dst = Path(output)
    if not src.is_file():
        raise FileNotFoundError(src)
    if dst.exists():
        raise FileExistsError(f"Choose a new output directory: {dst}")
    if bpm is not None and not 20 <= bpm <= 400:
        raise ValueError("BPM must be between 20 and 400")
    if len(budget) != 3 or any(not isinstance(n, int) or n < 1 for n in budget):
        raise ValueError("Use three positive sample counts")
    if src.suffix.lower() in (".mid", ".midi"):
        from .midi import read_midi, strudel

        tempo, length, events = read_midi(src, bpm)
        if not events:
            raise ValueError("MIDI contains no complete notes")
        code = strudel(tempo, max(length, max(i + d for i, d, *_ in events)), events, 4)
        dst.mkdir(parents=True)
        (dst / "ready.js").write_text(code, encoding="utf8")
    else:
        arrange(src.resolve(), dst, bpm, budget)
    return dst / "ready.js"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="Local recording or MIDI file")
    parser.add_argument(
        "output", nargs="?", default="out", help="New directory (default: out)"
    )
    parser.add_argument("--bpm", type=float, help="Override tempo detection")
    parser.add_argument(
        "--budget",
        nargs=3,
        type=int,
        default=(72, 112, 56),
        metavar=("LOW", "MID", "HIGH"),
        help="Max samples per frequency band",
    )
    args = parser.parse_args()
    try:
        print(convert(**vars(args)))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
