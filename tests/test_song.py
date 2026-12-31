import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile

from audio2strudel.editor import page
from audio2strudel.sampling import SR
from audio2strudel.song import bars_text, build, drum_text, note_text


class Song(unittest.TestCase):
    def test_text(self):
        self.assertEqual(drum_text("kick", [3, 0, 0, 0] * 4), "kick*4")
        self.assertEqual(drum_text("snare", [0] * 4 + [3] + [0] * 11), "~ snare ~ ~")
        self.assertEqual(note_text([40, -1, -1, 0, 0, 43]), "e2@3 ~@2 g2")
        self.assertEqual(bars_text(["a b", "c", "a b", "c"]), "<[a b] c>")
        self.assertEqual(bars_text(["a b"] * 3 + ["c"]), "<[a b]!3 c>")

    def test_song_becomes_short_code(self):
        beat, bars = SR // 2, 32
        size = 4 * beat * bars
        t = np.arange(beat) / SR
        kick = np.sin(2 * np.pi * (50 * t + 4 * (1 - np.exp(-t * 40)))) * np.exp(
            -t * 14
        )
        note = np.sin(2 * np.pi * 55 * t) * np.minimum(1, (t[-1] - t) * 50)

        def chord(*notes):
            return sum(signal.sawtooth(2 * np.pi * f * t) for f in notes) / 8

        def fill(*sounds):
            """One sound, or silence, for each group of four bars."""
            return np.concatenate([np.tile(x * np.ones(beat), 16) for x in sounds])

        a, b = chord(440, 550, 660), chord(392, 494, 587)
        dull = signal.sosfilt(
            signal.butter(2, 700, fs=SR, output="sos"), np.tile(a, 16)
        )
        other = fill(a, a, b, a, a, a, b, 0)
        other[4 * 16 * beat : 5 * 16 * beat] = dull
        parts = {
            "drums": fill(0, kick, kick, kick, 0, kick, kick, 0),
            "bass": fill(note, note, note, note, note, note, note, note) * 0.5,
            "other": other * 0.5,
            "vocals": np.zeros(size),
        }
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            for name, x in parts.items():
                stereo = np.repeat(x[:, None], 2, 1) * 0.5
                wavfile.write(folder / f"{name}.wav", SR, stereo.astype("f"))
            mix = np.repeat(sum(parts.values())[:, None], 2, 1).astype("f") * 0.5
            report = build(mix, folder / "out", folder)
            code = (folder / "out/pattern.strudel").read_text()
            ready = (folder / "out/ready.js").read_text()
        self.assertEqual(report["bpm"], 120)
        self.assertEqual(report["order"], "A B C B D B C E")
        self.assertEqual(report["parts"], {"beat": 1, "bass": 1, "synth": 2})
        self.assertIn('s("kick*4")', code)
        self.assertRegex(
            code, r"const D = stack\(bass1, synth\(\d\)\.lpf\((450|700|1000)\)"
        )
        self.assertIn("[4, C], // 0:16", code)
        html = page(ready, "engine()</script>", "A & B")
        self.assertIn("A &amp; B", html)
        self.assertEqual(html.count("engine()</script>"), 0)
        bank = html.split('<script id="bank" type="application/json">')[1]
        self.assertIn("kick", json.loads(bank.split("</script>")[0]))


if __name__ == "__main__":
    unittest.main()
