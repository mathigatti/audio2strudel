"""Build sampled, spectral or musical Strudel arrangements locally."""

import argparse
import subprocess
from pathlib import Path

from .sampling import arrange, load_audio

MODES = {
    "samples": ("samples",),
    "synth": ("synth",),
    "musical": ("musical",),
    "both": ("samples", "synth"),
    "all": ("samples", "synth", "musical"),
}


def convert(
    source,
    output="out",
    *,
    bpm=None,
    budget=(72, 112, 56),
    mode="samples",
    compare=False,
    width=1.0,
    ambience=1.0,
):
    """Return ready.js for a single arrangement, or the directory for multiple modes."""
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
    if mode not in MODES:
        raise ValueError("Choose one of " + ", ".join(MODES))
    if not 0 <= width <= 1 or not 0 <= ambience <= 1:
        raise ValueError("Width and ambience must be between 0 and 1")
    if src.suffix.lower() in (".mid", ".midi"):
        if compare or mode != "samples":
            raise ValueError(
                "MIDI produces note patterns only. Omit --mode and --compare"
            )
        from .midi import read_midi, strudel

        tempo, length, events = read_midi(src, bpm)
        if not events:
            raise ValueError("MIDI contains no complete notes")
        code = strudel(tempo, max(length, max(i + d for i, d, *_ in events)), events, 4)
        dst.mkdir(parents=True)
        (dst / "ready.js").write_text(code, encoding="utf8")
        return dst / "ready.js"

    audio, tempo, offset = load_audio(src.resolve(), bpm)
    versions = []
    multiple = len(MODES[mode]) > 1
    for variant in MODES[mode]:
        folder = dst / variant if multiple else dst
        if variant == "samples":
            arrange(audio, folder, tempo, offset, budget)
        elif variant == "musical":
            from .musical import transcribe

            transcribe(audio, folder, tempo, offset)
        else:
            from .synth import synthesize

            synthesize(audio, folder, tempo, width, ambience)
        versions.append((variant.capitalize(), folder / "preview.wav"))
    if compare:
        from .compare import compare as write_comparison

        write_comparison(src.resolve(), versions, dst)
    return dst if multiple else dst / "ready.js"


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
    parser.add_argument("--mode", choices=list(MODES), default="samples")
    parser.add_argument(
        "--compare",
        action="store_true",
        help="Embed original and previews in compare.html",
    )
    parser.add_argument(
        "--width", type=float, default=1.0, help="Synth stereo spread (0 to 1)"
    )
    parser.add_argument(
        "--ambience", type=float, default=1.0, help="Synth reverb send (0 to 1)"
    )
    args = parser.parse_args()
    try:
        print(convert(**vars(args)))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
