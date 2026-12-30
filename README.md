# audio2strudel

Turn audio into editable [Strudel](https://strudel.cc/) code using extracted samples, synthesized sounds, or both.

## Demo

[![Watch the demo](docs/demo.png)](https://youtu.be/OhIo_IrXG04)

## Listen · Hidden by Alex-Productions

[Original](examples/midtempo/hidden-original.mp3) · [240 extracted samples](examples/midtempo/hidden-strudel.mp3) · [Pure synthesis](examples/midtempo/hidden-synth.mp3)

Full track, 3:22 at 100 BPM. [Play the two arrangements and read the credits](examples/midtempo/README.md). The sample-free version is an experimental spectral transcription.

**Edge by REZZ** · [12 bars of hand-tuned Strudel synthesis](examples/midtempo/edge.strudel). To avoid redistributing copyrighted audio, this version uses no samples from the original recording.

## Hello world

Install Python 3.10+ and FFmpeg. Run these commands in a virtual environment.

```sh
git clone https://github.com/mathigatti/audio2strudel.git
cd audio2strudel
python -m pip install .
audio2strudel examples/pulse.mp3 out --mode both --compare --bpm 100 --budget 4 8 4
```

Open **out/compare.html** locally. Keys 1, 2 and 3 switch between the source, samples and synth at the same position. Paste all of either **out/samples/ready.js** or **out/synth/ready.js** into [Strudel](https://strudel.cc/). Each folder includes a Python-rendered preview.wav.

| Goal | Command |
| --- | --- |
| Reuse sounds from a recording | `audio2strudel song.mp3 kit --mode samples` |
| Use oscillators and noise only | `audio2strudel song.mp3 tones --mode synth --width 0.9 --ambience 0.6` |
| Compare both versions | `audio2strudel song.mp3 demo --mode both --compare` |
| Convert MIDI notes | `audio2strudel notes.mid score` |

Use a fresh output directory. Single modes put ready.js directly inside it. Samples is the default. Set `--bpm` if automatic timing drifts. Steady 4/4 works best. The synth follows spectral peaks and can sound stepped. It does not separate vocals. Preview audio can differ from the browser.

**Sharing** · Sample banks and sample-mode code contain source audio. Every comparison embeds the original. Check permissions before publishing any arrangement.

## How it works

audio2strudel estimates the tempo or uses the BPM you provide, then builds an editable Strudel pattern in 4/4.

- **Samples** splits the recording into low, mid and high frequencies. It groups similar eighth-note clips, picks one sample per group and sequences those samples on the beat grid with a volume adjustment for each hit.
- **Synth** tracks prominent frequencies and how their levels change. It recreates sustained tones with sine waves and adds filtered noise for sounds like hi-hats and snare hits.

With `--mode both --compare`, you can switch between the original and both previews without losing your place.

## Python and Codex

```python
from audio2strudel import convert
folder = convert("song.mp3", "demo", mode="both", compare=True)
```

The CLI runs locally without Node, external model downloads or API keys. For Codex, install the entire repository as the [audio2strudel skill](SKILL.md). The skill adds a listening workflow when the agent has audio perception. [Technique notes](docs/techniques.md) cover stereo width, pulse envelopes and the offline renderer.

Run `python tests/clean_install.py` to install in a temporary environment and run the tests. More demos include [Glass](examples/glass-preview.mp3) and [The Entertainer](examples/neon-preview.mp3), a [synth-pop edit](examples/neon.py) of Joplin’s [1902 score](https://www.loc.gov/item/2023864238/).

## References

- [Toaster](https://github.com/StopBanning/toaster) generates live Strudel visuals and rebuilds songs from separated parts.
- [MIDI-grep](https://github.com/dygy/MIDI-grep) transcribes recordings into editable Strudel parts.
- [strudel-music](https://github.com/karmaterminal/strudel-music) composes and renders Strudel with an agent.
- [midi2foxdot](https://github.com/mathigatti/midi2foxdot) inspired this project.
