"""Measurements and links used to rebuild sounds. Rendering needs Chrome, so it is not covered."""

import base64
import tempfile
import unittest
import zlib

import numpy as np
from scipy import signal
from scipy.io import wavfile

from audio2strudel.clone import BANDS, SR, check, distance, levels, link, width


class Clone(unittest.TestCase):
    def setUp(self):
        self.noise = np.random.default_rng(1).normal(size=SR * 2) * 0.1

    def test_distance(self):
        dark = signal.sosfilt(signal.butter(4, 800, fs=SR, output="sos"), self.noise)
        darker = signal.sosfilt(signal.butter(4, 300, fs=SR, output="sos"), self.noise)
        self.assertEqual(distance(dark, dark), 0)
        self.assertLess(distance(dark, darker), distance(self.noise, darker))

    def test_levels(self):
        band = BANDS.index(60)
        t = np.arange(SR * 2) / SR
        louder = levels(np.sin(2 * np.pi * 75 * t)) - levels(self.noise)
        self.assertEqual(np.argmax(louder), band)

    def test_check(self):
        def hats(steps):
            x = np.random.default_rng(2).normal(size=SR * 8) * 1e-4
            for bar in range(4):
                for i in range(steps):
                    at = int((bar + i / steps) * 2 * SR)
                    x[at : at + 2400] += self.noise[:2400] * np.exp(
                        -np.arange(2400) / 500
                    )
            return x

        good = hats(16)
        self.assertEqual(check(good, good * 0.5, 120)["rhythm hats"], [])
        self.assertEqual(check(good, hats(12), 120)["rhythm hats"], [0, 1, 2, 3])

    def test_missing_bass_hit(self):
        """One boom of four is gone. The level of its bar hides it under the kick."""

        def song(booms):
            x = np.random.default_rng(3).normal(size=SR * 16) * 1e-3
            t = np.arange(SR) / SR
            for bar in range(8):
                kick = np.sin(2 * np.pi * 100 * t) * np.exp(-t * 20)
                x[bar * 2 * SR : (bar * 2 + 1) * SR] += kick
                if bar in booms:
                    x[bar * 2 * SR : (bar * 2 + 1) * SR] += np.sin(2 * np.pi * 42 * t)
            return x * 0.3

        full = song([0, 2, 4, 6])
        self.assertEqual(check(full, full * 0.5, 120)["bass hits"], [])
        self.assertEqual(check(full, song([0, 2, 6]), 120)["bass hits"], [4])

    def test_width(self):
        other = np.random.default_rng(4).normal(size=SR * 2) * 0.1
        with tempfile.TemporaryDirectory() as folder:
            for name, right in (("mono", self.noise), ("wide", other)):
                path = f"{folder}/{name}.wav"
                wavfile.write(path, SR, np.c_[self.noise, right].astype("f"))
                wide = name == "wide"
                self.assertTrue(((width(path) > -3) == wide).all())

    def test_link(self):
        code = 's("bd*4") // canopée'
        packed = link(code).split("#~")[1]
        self.assertNotRegex(packed, "[^A-Za-z0-9_-]")
        raw = base64.urlsafe_b64decode(packed + "=" * (-len(packed) % 4))
        self.assertEqual(zlib.decompress(raw).decode(), code)


if __name__ == "__main__":
    unittest.main()
