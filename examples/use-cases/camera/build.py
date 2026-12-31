"""Page where a slider or a camera drives the scenes, tempo and filter of a song.

python examples/use-cases/camera/build.py out/ready.js --scenes K,F,J --engine STRUDEL -o camera.html
"""

import argparse
import re
from pathlib import Path

from audio2strudel.editor import page

HEAD = """const tempo = [{slow}, {fast}] // BPM at energy 0 and 1

// Energy goes from 0 to 1. The slider or the camera moves it while you play.
const energy = signal(() => globalThis.energy ?? .5)
"""
PLAYER = """// Each bar plays the scene for the current energy.
const byEnergy = (...scenes) => {{
  const bars = {{}}
  return new Pattern(state => {{
    const bar = state.span.begin.floor().valueOf()
    bars[bar] ??= Math.min(scenes.length - 1, Math.floor((globalThis.energy ?? .5) * scenes.length))
    return scenes[bars[bar]].query(state)
  }}).splitQueries()
}}

byEnergy({scenes})
  .lpf(energy.rangex(900, 12000))
"""


def with_energy(code, scenes):
    """Replace the fixed arrangement written by audio2strudel.song."""
    bpm = float(re.search(r"setcpm\(([\d.]+) / 4\)\n", code)[1])
    body = code[: code.rindex("// Song:")]
    head = HEAD.format(slow=round(bpm * 0.75), fast=round(bpm * 1.15))
    start = body.index("\n", body.index("setcpm(")) + 1
    return body[:start] + head + body[start:] + PLAYER.format(scenes=", ".join(scenes))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("code", type=Path, help="ready.js from audio2strudel.song")
    parser.add_argument(
        "--scenes", required=True, help="Sections from calm to strong, like K,F,J"
    )
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--title", default="Song")
    args = parser.parse_args()
    code = with_energy(args.code.read_text(encoding="utf8"), args.scenes.split(","))
    engine = (args.engine / "index.js").read_text(encoding="utf8")
    template = Path(__file__).with_name("template.html")
    html = page(code, engine, args.title, template)
    args.output.write_text(html, encoding="utf8")


if __name__ == "__main__":
    main()
