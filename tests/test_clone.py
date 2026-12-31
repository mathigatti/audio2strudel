"""Measurements and links used to rebuild sounds. Rendering needs Chrome, so it is not covered."""

import base64
import unittest
import zlib

import numpy as np
from scipy import signal

from audio2strudel.clone import BANDS, SR, distance, levels, link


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

    def test_link(self):
        code = 's("bd*4") // canopée'
        packed = link(code).split("#~")[1]
        self.assertNotRegex(packed, "[^A-Za-z0-9_-]")
        raw = base64.urlsafe_b64decode(packed + "=" * (-len(packed) % 4))
        self.assertEqual(zlib.decompress(raw).decode(), code)


if __name__ == "__main__":
    unittest.main()
