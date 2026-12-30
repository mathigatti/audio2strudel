# audio2strudel

Turn a recording into playable [Strudel](https://strudel.cc/) code with a small bank of sounds sampled from the recording itself.

## Listen · Hidden by Alex-Productions

[Original](examples/midtempo/hidden-original.mp3) · [240 extracted samples](examples/midtempo/hidden-strudel.mp3) · [Pure synthesis](examples/midtempo/hidden-synth.mp3)

Full track, 3:22 at 100 BPM. [Play the two arrangements and read the credits](examples/midtempo/README.md). The sample-free version is an experimental spectral transcription.

**Edge by REZZ** · [12 bars of hand-tuned Strudel synthesis](examples/midtempo/edge.strudel). No samples.

## The Entertainer, synth-pop edit

**[Original mix](https://raw.githubusercontent.com/mathigatti/audio2strudel/main/examples/neon.mp3) · [Rebuilt preview](https://raw.githubusercontent.com/mathigatti/audio2strudel/main/examples/neon-preview.mp3) · [Strudel pattern](examples/neon.strudel)**

16 seconds at 120 BPM. Listen for the octave lift at 0:08. The converter rebuilds the loop with 56 samples.

We [synthesized every sound](examples/neon.py) for this demo using the opening theme from Scott Joplin’s [1902 score](https://www.loc.gov/item/2023864238/).

## Hello world

With Python 3.10+ and FFmpeg on your PATH, run these commands in a virtual environment.

```sh
git clone https://github.com/mathigatti/audio2strudel.git
cd audio2strudel
python -m pip install .
audio2strudel examples/neon.mp3 out --bpm 120 --budget 12 32 12
```

Paste **all of `out/ready.js`** into [strudel.cc](https://strudel.cc/) and press play. Try muting the high band by changing its gain to zero. The output also includes the WAV kit, a readable pattern and a Python-rendered preview.

For your own recording, run `audio2strudel song.mp3 my-song`. Use a new output folder each time. MIDI files also work and produce note patterns.

Two smaller loops use a 16-sample budget. Try [Pulse](examples/pulse-preview.mp3) and [Glass](examples/glass-preview.mp3).

## How it works

The converter groups similar eighth notes within three frequency bands and picks representative samples. The budget caps the number of low, mid and high sounds. Steady 4/4 electronic tracks work best. Sustained notes can sound choppy.

Runs locally without model downloads or API keys. Use the [Codex skill](SKILL.md) or call `from audio2strudel import convert` and then `convert("song.mp3", "my-song")`. Generated code embeds audio, so only share material you can redistribute.

## References

- [Toaster](https://github.com/StopBanning/toaster) generates live Strudel visuals and rebuilds songs from separated parts.
- [MIDI-grep](https://github.com/dygy/MIDI-grep) transcribes recordings into editable Strudel parts.
- [strudel-music](https://github.com/karmaterminal/strudel-music) composes and renders Strudel with an agent.
- [midi2foxdot](https://github.com/mathigatti/midi2foxdot) inspired this project.
