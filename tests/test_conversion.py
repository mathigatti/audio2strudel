import base64
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import mido
from scipy.io import wavfile

from audio2strudel import convert


class Conversion(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "out"

    def test_audio(self):
        code = convert(
            "examples/pulse.mp3", self.out, bpm=100, budget=(4, 8, 4)
        ).read_text()
        self.assertIn("setcpm(100 / 4)", code)
        files = sorted((self.out / "kit").glob("*.wav"))
        self.assertTrue(0 < len(files) <= 16)
        # Strudel escapes "#" in sample URLs, which would corrupt the data.
        self.assertNotIn("#", code)
        urls = re.findall("base64,([^']+)'", code)
        self.assertCountEqual(
            [base64.b64decode(u) for u in urls], [f.read_bytes() for f in files]
        )
        sr, x = wavfile.read(self.out / "preview.wav")
        self.assertEqual(len(x), round(9.6 * sr))
        self.assertGreater(x.max(), 1000)
        with self.assertRaises(FileExistsError):
            convert("examples/pulse.mp3", self.out)

    def test_midi(self):
        song = mido.MidiFile()
        track = song.add_track()
        for key in (60, 64):
            track.append(mido.Message("note_on", note=key))
        for key, t in [(60, 480), (64, 0)]:
            track.append(mido.Message("note_off", note=key, time=t))
        file = self.out.parent / "notes.mid"
        song.save(file)
        self.assertIn("[60,64]", convert(file, self.out).read_text())

    def test_budget(self):
        with self.assertRaises(ValueError):
            convert("examples/pulse.mp3", self.out, budget=(1, -1, 1))
