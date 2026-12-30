"""Exercise the installed CLI in a new working directory."""

import base64
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.io import wavfile

from audio2strudel import convert


class Modes(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.audio = self.root / "non integer bars.wav"
        t = np.arange(32123) / 24000
        y = np.sin(2 * np.pi * 220 * t) + 0.25 * np.sin(2 * np.pi * 6321 * t)
        wavfile.write(self.audio, 24000, (y * 15000).astype("int16"))

    def test_both_cli(self):
        subprocess.run(
            [
                sys.executable,
                "-m",
                "audio2strudel",
                str(self.audio),
                "demo",
                "--mode",
                "both",
                "--compare",
                "--bpm",
                "127.5",
                "--budget",
                "2",
                "2",
                "2",
            ],
            cwd=self.root,
            check=True,
        )
        dst = self.root / "demo"
        html = (dst / "compare.html").read_text(encoding="utf8")
        data = json.loads(html.split("const tracks=")[1].split(";")[0])
        self.assertEqual(list(data), ["Original", "Samples", "Synth"])
        for encoded in data.values():
            decoded = subprocess.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    "-",
                    "-f",
                    "s16le",
                    "-ac",
                    "1",
                    "-ar",
                    "24000",
                    "-",
                ],
                input=base64.b64decode(encoded, validate=True),
            )
            self.assertLess(abs(len(decoded) // 2 - 32123), 2048)
        for folder in ("samples", "synth"):
            code = (dst / folder / "ready.js").read_text()
            self.assertIn("setcpm(127.5 / 4)", code)
            self.assertEqual("data:audio" in code, folder == "samples")
            rate, audio = wavfile.read(dst / folder / "preview.wav")
            self.assertEqual(rate, 24000)
            self.assertEqual(audio.shape, (32123, 2))
            self.assertGreater(audio.max(), 500)

    def test_synth_controls(self):
        path = convert(
            self.audio, self.root / "dry", mode="synth", width=0, ambience=0, bpm=80
        )
        code = path.read_text()
        self.assertIn("const width = 0", code)
        self.assertIn("const ambience = 0", code)
        self.assertNotIn("samples(", code)
        self.assertFalse((path.parent / "kit").exists())
        self.assertFalse((path.parent / "compare.html").exists())
        _, audio = wavfile.read(path.parent / "preview.wav")
        self.assertTrue(np.array_equal(audio[:, 0], audio[:, 1]))

    def test_auto_tempo(self):
        path = convert("examples/glass.mp3", self.root / "glass", mode="synth")
        self.assertIn("setcpm(", path.read_text())
        rate, audio = wavfile.read(path.parent / "preview.wav")
        self.assertEqual(len(audio), rate * 8)

    def test_invalid_controls(self):
        for params in ({"mode": "unknown"}, {"ambience": -1}, {"width": 1.2}):
            with self.assertRaises(ValueError):
                convert(self.audio, self.root / "bad", **params)
        self.assertFalse((self.root / "bad").exists())
