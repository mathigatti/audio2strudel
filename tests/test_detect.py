"""Known synthetic development loops."""

import unittest
from pathlib import Path

from audio2strudel.detect import HOLD, extract
from audio2strudel.sampling import load_audio


class Detect(unittest.TestCase):
    def test_development_loops(self):
        for name, bpm, kicks in [
            ("pulse", 100, [0, 8, 14]),
            ("glass", 120, [0, 4, 8, 12, 14]),
        ]:
            x, tempo, offset = load_audio(Path("examples") / (name + ".mp3"), bpm)
            patterns, levels, cutoffs = extract(x, tempo, offset)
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
