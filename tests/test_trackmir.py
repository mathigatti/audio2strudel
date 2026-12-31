import unittest

import numpy as np

from trackmir import SR, drops, kicks, risers, sidechain, sweeps

BPM = 120
BEAT = SR // 2
N = 32 * BEAT
T = np.arange(N) / SR
RNG = np.random.default_rng(1)


def kick_track(first=0):
    out = np.zeros(N)
    t = np.arange(BEAT) / SR
    hit = np.sin(2 * np.pi * 50 * t) * np.exp(-t * 12)
    for i in range(first, 32):
        out[i * BEAT : (i + 1) * BEAT] += hit
    return out


def chord(partials=20):
    return (
        sum(np.sin(2 * np.pi * 220 * k * T + k) / k for k in range(1, partials)) * 0.2
    )


class DetectorTests(unittest.TestCase):
    def test_kicks(self):
        self.assertAlmostEqual(len(kicks(kick_track())), 32, delta=1)

    def test_riser(self):
        noise = RNG.normal(0, 1, N) * 10 ** ((-60 + 40 * T / T[-1]) / 20)
        found = risers(kick_track() + noise, BPM)
        self.assertEqual(len(found), 1)
        self.assertGreater(found[0]["rise"], 20)

    def test_steady_noise_is_not_a_riser(self):
        self.assertEqual(risers(kick_track() + RNG.normal(0, 0.03, N), BPM), [])

    def test_sidechain(self):
        gain = np.minimum(1, 0.1 + 0.9 * (T % 0.5) / 0.25)
        self.assertTrue(sidechain(chord() * gain, kick_track(), BPM))
        self.assertEqual(sidechain(chord(), kick_track(), BPM), [])

    def test_opening_filter(self):
        cut = 400 * 2 ** (4 * T / T[-1])
        opening = sum(
            np.sin(2 * np.pi * 110 * k * T + k) / k / np.sqrt(1 + (110 * k / cut) ** 8)
            for k in range(1, 70)
        )
        self.assertTrue(sweeps(opening + RNG.normal(0, 1e-4, N), BPM))
        self.assertEqual(sweeps(chord() + RNG.normal(0, 1e-4, N), BPM), [])

    def test_drop(self):
        found = drops(kick_track(16) + chord() * 0.1, BPM)
        self.assertEqual([round(d["at"]) for d in found], [16])
        self.assertEqual(drops(kick_track(), BPM), [])


if __name__ == "__main__":
    unittest.main()
