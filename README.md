# audio2strudel

Turn a recording into playable [Strudel](https://strudel.cc/) code with a small bank of sounds sampled from the recording itself.

## Demos

Four bars each, rebuilt with at most 16 samples. Compare the input with the local audio preview.

| Loop | Input | Preview | Pattern |
| --- | --- | --- | --- |
| Pulse · 100 BPM · 9.6 s | [Listen](https://raw.githubusercontent.com/mathigatti/audio2strudel/main/examples/pulse.mp3) | [Listen](https://raw.githubusercontent.com/mathigatti/audio2strudel/main/examples/pulse-preview.mp3) | [Code](examples/pulse.strudel) |
| Glass · 120 BPM · 8 s | [Listen](https://raw.githubusercontent.com/mathigatti/audio2strudel/main/examples/glass.mp3) | [Listen](https://raw.githubusercontent.com/mathigatti/audio2strudel/main/examples/glass-preview.mp3) | [Code](examples/glass.strudel) |

## Hello world

With Python 3.10+ and FFmpeg on your PATH, run these commands in a virtual environment.

```sh
git clone https://github.com/mathigatti/audio2strudel.git
cd audio2strudel
python -m pip install .
audio2strudel examples/pulse.mp3 out --bpm 100 --budget 4 8 4
```

Paste **all of `out/ready.js`** into [strudel.cc](https://strudel.cc/) and press play. Try muting the high band by changing its gain to zero. The output also includes the WAV kit, a readable pattern and a Python-rendered preview.

For your own recording, run `audio2strudel song.mp3 my-song`. Use a new output folder each time. MIDI files also work and produce note patterns.

## How it works

The converter groups similar eighth notes within three frequency bands and picks representative samples. The budget caps the number of low, mid and high sounds. Steady 4/4 electronic tracks work best. Sustained notes can sound choppy.

Runs locally without model downloads or API keys. Use the [Codex skill](SKILL.md) or call `from audio2strudel import convert` and then `convert("song.mp3", "my-song")`. Generated code embeds audio, so only share material you can redistribute.

## References

- [Toaster](https://github.com/StopBanning/toaster) generates live Strudel visuals and rebuilds songs from separated parts.
- [MIDI-grep](https://github.com/dygy/MIDI-grep) transcribes recordings into editable Strudel parts.
- [strudel-music](https://github.com/karmaterminal/strudel-music) composes and renders Strudel with an agent.
- [midi2foxdot](https://github.com/mathigatti/midi2foxdot) inspired this project.
