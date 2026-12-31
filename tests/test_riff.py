import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from audio2strudel.editor import page
from audio2strudel.riff import bars_text, build, drum_text, note_text
from audio2strudel.sampling import SR


class Riff(unittest.TestCase):
    def test_text(self):
        self.assertEqual(drum_text("kick", [3, 0, 0, 0] * 4), "kick*4")
        self.assertEqual(drum_text("snare", [0] * 4 + [3] + [0] * 11), "~ snare ~ ~")
        self.assertEqual(note_text([40, -1, -1, 0, 0, 43]), "e2@3 ~@2 g2")
        self.assertEqual(bars_text(["a b", "c", "a b", "c"]), "<[a b] c>")

    def test_song_becomes_short_code(self):
        beat, bars = SR // 2, 12
        size = 4 * beat * bars
        t = np.arange(beat) / SR
        kick = np.sin(2 * np.pi * (50 * t + 4 * (1 - np.exp(-t * 40)))) * np.exp(
            -t * 14
        )
        note = np.sin(2 * np.pi * 55 * t) * np.minimum(1, (t[-1] - t) * 50)
        chord = sum(np.sin(2 * np.pi * f * t) for f in (440, 550, 660)) / 6
        parts = {
            "drums": np.tile(kick, 4 * bars) * (np.arange(size) >= size // 3),
            "bass": np.tile(note, 4 * bars) * 0.5,
            "other": np.tile(chord, 4 * bars) * 0.5,
            "vocals": np.zeros(size),
        }
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            for name, x in parts.items():
                stereo = np.repeat(x[:, None], 2, 1) * 0.5
                wavfile.write(folder / f"{name}.wav", SR, stereo.astype("f"))
            mix = np.repeat(sum(parts.values())[:, None], 2, 1).astype("f") * 0.5
            build(mix, folder / "out", 120, 0, folder)
            code = (folder / "out/pattern.strudel").read_text()
            ready = (folder / "out/ready.js").read_text()
        self.assertIn('s("kick*4")', code)
        self.assertIn("a1", code)
        self.assertIn("arrange([4, calm], [4, middle], [4, strong])", code)
        self.assertLess(len(code.splitlines()), 60)
        html = page(ready, "engine()</script>", "A & B")
        self.assertIn("A &amp; B", html)
        self.assertEqual(html.count("engine()</script>"), 0)
        bank = html.split('<script id="bank" type="application/json">')[1]
        self.assertIn("kick", json.loads(bank.split("</script>")[0]))


if __name__ == "__main__":
    unittest.main()
