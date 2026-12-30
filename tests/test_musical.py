"""Known synthetic development loops and score invariants."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.io import wavfile

from audio2strudel import convert
from audio2strudel.musical import HOLD, arrange, expand, extract
from audio2strudel.sampling import load_audio


class Musical(unittest.TestCase):
    def test_development_loops(self):
        for name, bpm, kicks in [
            ("pulse", 100, [0, 8, 14]),
            ("glass", 120, [0, 4, 8, 12, 14]),
        ]:
            x, tempo, offset = load_audio(Path("examples") / (name + ".mp3"), bpm)
            patterns, levels, cutoffs = expand(arrange(*extract(x, tempo, offset)))
            for role in patterns:
                self.assertEqual(len(patterns[role]), 64)
                self.assertEqual(len(levels[role]), 4)
            for role, hits in [("kick", kicks), ("snare", [4, 12])]:
                found = [i for i, v in enumerate(patterns[role]) if v]
                self.assertEqual(found, [16 * j + k for j in range(4) for k in hits])
            self.assertTrue(all(patterns["hat"][::2]))
            self.assertEqual(len(cutoffs), 4)
            if name == "glass":
                notes = [62, 69, 74, 65, 72, 69, 77, 74]
                self.assertEqual(patterns["lead"][::2][:8], notes)
            else:
                line = [0, 38, 0, 45, 38, 50, 0, 45]
                self.assertEqual(patterns["bass"][::2][:8], line)
                self.assertEqual(patterns["bass"][3], HOLD)

    def test_sections(self):
        def bars(verse, chorus):
            return (verse * 4 + chorus * 4) * 2 + verse * 2

        groove = [2, 0, 0, 0] * 4
        fill = [2, 0, 0, 0] * 3 + [2, 0, 1, 0]
        riff = [40, HOLD, HOLD, 0, 40, 40, 43, HOLD] * 2
        rest = [0] * 16
        patterns = {r: rest * 18 for r in ("snare", "hat", "lead")}
        patterns["kick"] = bars(groove, rest)
        patterns["bass"] = bars(rest, riff)
        levels = {r: [1.0] * 18 for r in patterns}
        score = arrange(patterns, levels, [1200] * 18)
        self.assertEqual(score["song"], ["A", "B", "A", "B", "C"])
        self.assertNotIn("bass", score["sections"]["A"])
        self.assertEqual(expand(score)[0], patterns)
        # A bar with one extra hit joins the usual groove.
        patterns["kick"][48:64] = fill
        score = arrange(patterns, levels, [1200] * 18)
        self.assertEqual(score["song"], ["A", "B", "A", "B", "C"])
        self.assertEqual(len(score["phrases"]["kick"]), 1)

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
                self.assertEqual(len(expand(score)[2]), 2)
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
