"""Known synthetic development loops and score invariants."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.io import wavfile

from audio2strudel import convert
from audio2strudel.musical import compact, extract
from audio2strudel.sampling import load_audio


def expand(part, drum):
    result = []
    for index in part["order"]:
        for token in part["phrases"][index].split():
            value, _, length = token.partition("@")
            number = (
                0
                if value == "~"
                else (2 if value == "1" else 1)
                if drum
                else int(value)
            )
            result.extend([number] * int(length or "1"))
    return result


class Musical(unittest.TestCase):
    def test_development_loops(self):
        for name, bpm, kicks in [
            ("pulse", 100, [0, 8, 14]),
            ("glass", 120, [0, 4, 8, 12, 14]),
        ]:
            x, tempo, offset = load_audio(Path("examples") / (name + ".mp3"), bpm)
            patterns, levels, cutoffs = extract(x, tempo, offset)
            parts = compact(patterns)
            for role, values in patterns.items():
                self.assertEqual(
                    expand(parts[role], role in ("kick", "snare", "hat")), values
                )
                self.assertEqual(len(levels[role]), 4)
            for role, hits in [("kick", kicks), ("snare", [4, 12])]:
                found = [i for i, v in enumerate(patterns[role]) if v]
                self.assertEqual(found, [16 * j + k for j in range(4) for k in hits])
                self.assertLess(len(parts[role]["phrases"]), 4)
            self.assertEqual(len(cutoffs), 4)
            if name == "glass":
                self.assertEqual(
                    patterns["lead"][::2][:8], [62, 69, 74, 65, 72, 69, 77, 74]
                )
            else:
                self.assertEqual(patterns["bass"][2:4], [38, 38])

    def test_partial_bar_and_repeatability(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "tone.wav"
            t = np.arange(50123) / 24000
            x = np.sin(2 * np.pi * 110 * t) * 0.5
            wavfile.write(src, 24000, np.column_stack((x, -x)).astype("f"))
            for folder in ("first", "second"):
                dst = root / folder
                code = convert(src, dst, mode="musical", bpm=127.5).read_text()
                self.assertIn("const mix", code)
                self.assertNotIn("data:audio", code)
                score = json.loads((dst / "score.json").read_text())
                self.assertEqual(len(score["cutoff"]), 2)
                sr, y = wavfile.read(dst / "preview.wav")
                self.assertEqual((sr, len(y)), (24000, len(t)))
                self.assertGreater(np.max(abs(y)), 1000)
            for name in ("preview.wav", "score.json", "ready.js"):
                self.assertEqual(
                    (root / "first" / name).read_bytes(),
                    (root / "second" / name).read_bytes(),
                )

    def test_all_modes(self):
        with TemporaryDirectory() as tmp:
            out = convert(
                "examples/glass.mp3",
                Path(tmp) / "all",
                mode="all",
                compare=True,
                bpm=120,
                budget=(2, 2, 2),
            )
            html = (out / "compare.html").read_text()
            labels = json.loads(html.split("const tracks=")[1].split(";")[0])
            self.assertEqual(list(labels), ["Original", "Samples", "Synth", "Musical"])
            for folder in ("samples", "synth", "musical"):
                self.assertTrue((out / folder / "ready.js").is_file())
