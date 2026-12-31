# audio2strudel

Turn audio into editable [Strudel](https://strudel.cc/) code using extracted samples, spectral synthesis or five editable instrument parts.

**Experimental.** So far, we’ve only tested the full workflow on a handful of individual techno tracks.

## Demo

[![Watch the demo](docs/demo.png)](https://youtu.be/OhIo_IrXG04)

**New · Musical mode** · [Listen to Pulse](examples/pulse-musical.mp3) · [Edit the five parts](examples/pulse-musical.strudel) · [Try the full Hidden sketch](examples/midtempo/hidden-musical.mp3)

## A whole song as short code

This mode writes the song as parts, sections and an order, with sounds cut from the recording. It is the easiest one to read, edit and play live.

```sh
python -m pip install demucs
python -m audio2strudel.song song.mp3 -o out --engine path/to/@strudel/web/dist
```

```js
const beat1 = stack(
  s("kick*4").gain(.2),
  s("<[snare ~ ~ ~ ~ ~ ~ snare]!3 [snare ~ snare ~]>").gain(.8),
)
const synth = (n, beats) => loop('synth' + n, beats).gain(.7)

const D = stack(bass1, synth(3).lpf(1000))
const E = stack(beat1, bass1, synth(3))

arrange(
  [8, D], // 0:00
  [16, E], // 0:19
)
```

Open **out/editor.html** to play the song, jump to a section and edit the code. Read [how it finds the sections](docs/song.md) and see [things to build with the result](examples/use-cases/README.md).

## Automatic conversion vs. Codex

The CLI runs locally on its own. Codex can run the same commands, listen when audio tools are available, and edit the generated code or build a custom synth patch.

| Feature | CLI alone | With Codex | Examples |
| --- | --- | --- | --- |
| Extract samples | Yes | Yes | Hidden · [Original](examples/midtempo/hidden-original.mp3) / [240 samples](examples/midtempo/hidden-strudel.mp3) |
| Synthesize sounds | Yes | Yes | Edge · [Automatic](examples/midtempo/edge-auto.mp3) / [With Codex](examples/midtempo/edge-codex.mp3) |
| Generate Strudel code | Yes | Yes | Hidden · [Listen](examples/midtempo/hidden-synth.mp3) / [Read the code](examples/midtempo/hidden-synth.strudel) |
| Compare by ear | No | With audio access | Edge · [Hear both versions back to back](examples/midtempo/edge-comparison.mp3) |
| Design custom synth patches | No | Yes | Edge · [Listen](examples/midtempo/edge-codex.mp3) / [Read the patch](examples/midtempo/edge.strudel) |
| Refine timbre and effects over multiple passes | No | Yes | Edge · [Compare the bass and upper pulse](examples/midtempo/edge-comparison.mp3) |

**Edge by REZZ** · The comparison plays the same four bars twice. The first 9.6 seconds use the automatic synth. The second pass uses a custom patch tuned with Codex. Both versions use synthesis only to avoid redistributing samples from the original recording.

**Hidden by Alex-Productions** · [Full 3:22 demos, code and credits](examples/midtempo/README.md). The synth study helped develop the automatic mode. These previews were rendered offline.

## Hello world

Install Python 3.10+ and FFmpeg. Run these commands in a virtual environment.

```sh
git clone https://github.com/mathigatti/audio2strudel.git
cd audio2strudel
python -m pip install .
audio2strudel examples/pulse.mp3 out --mode all --compare --bpm 100 --budget 4 8 4
```

Open **out/compare.html** locally. Keys 1–4 switch between the source, samples, synth and musical sketch. Paste **out/musical/ready.js** into [Strudel](https://strudel.cc/). Try setting `mix.hat` to zero in the mixer. Each folder includes a standalone ready.js and a Python-rendered preview.wav.

| Goal | Command |
| --- | --- |
| Reuse sounds from a recording | `audio2strudel song.mp3 kit --mode samples` |
| Use oscillators and noise only | `audio2strudel song.mp3 tones --mode synth --width 0.9 --ambience 0.6` |
| Edit kick, snare, hat, bass and lead | `audio2strudel song.mp3 parts --mode musical` |
| Compare all three | `audio2strudel song.mp3 demo --mode all --compare` |
| Compare samples and synth | `audio2strudel song.mp3 demo --mode both --compare` |
| Convert MIDI notes | `audio2strudel notes.mid score` |

Use a fresh output directory. Single modes put ready.js directly inside it. Samples is the default. Set `--bpm` if automatic timing drifts. Steady 4/4 works best. The synth follows spectral peaks and can sound stepped. It does not separate vocals. Preview audio can differ from the browser.

**Sharing** · Sample banks and sample-mode code contain source audio. Every comparison embeds the original. Check permissions before publishing any arrangement.

## How it works

audio2strudel estimates the tempo or uses the BPM you provide, then builds an editable Strudel pattern in 4/4.

- **Samples** splits the recording into low, mid and high frequencies. It groups similar eighth-note clips, picks one sample per group and sequences those samples on the beat grid with a volume adjustment for each hit.
- **Synth** tracks prominent frequencies and how their levels change. It recreates sustained tones with sine waves and adds filtered noise for sounds like hi-hats and snare hits.
- **Musical** estimates three drum patterns and two monophonic lines on a sixteenth-note grid. Repeated bars share a line and similar passages become named sections. Reorder the song, add effects per section and edit the mix, notes and levels in [the generated code](examples/glass-musical.strudel). [Listen to Glass](examples/glass-musical.mp3) or read the [method and limits](docs/musical.md).

## Python and Codex

```python
from audio2strudel import convert
folder = convert("song.mp3", "demo", mode="both", compare=True)
```

The CLI runs locally without Node, external model downloads or API keys. For Codex, install the entire repository as the [audio2strudel skill](SKILL.md). The skill adds a listening workflow when the agent has audio perception. [Technique notes](docs/techniques.md) cover stereo width, pulse envelopes and the offline renderer.

Run `python tests/clean_install.py` to install in a temporary environment and run the tests. More demos include [Glass](examples/glass-preview.mp3) and [The Entertainer](examples/neon-preview.mp3), a [synth-pop edit](examples/neon.py) of Joplin’s [1902 score](https://www.loc.gov/item/2023864238/).

## Two modules

- `audio2strudel` turns audio into Strudel code.
- `trackmir` listens: risers, drops, sidechain, opening filters and wobble, from separated stems. It knows nothing about Strudel, so it can move to its own package.

```python
from trackmir import risers, sidechain
risers(drums + other + bass, bpm=100)   # [{"kind": "riser", "start": 52, "end": 95, "rise": 30.6}]
```

On 24 synthetic tracks not used for tuning it found 10 of 10 risers, 9 of 10 drops, 9 of 9 wobbles and 8 of 9 sidechains. Sidechain is the weak one: 4 false alarms in 15 tracks, all with offbeat synths. Real songs are harder and have not been measured.

## References

- [moreAbstractLiveCoding](https://github.com/mathigatti/moreAbstractLiveCoding) inspired the instrument roles and performance controls.
- [EP](https://github.com/bu3nAmigue/EP) inspired the song as a list of named sections.
- [livecoding-tools](https://github.com/bu3nAmigue/livecoding-tools) collects FoxDot songs and tools by bu3nAmigue. Its layered live sets are a reference for code that is easy to play.
- [Toaster](https://github.com/StopBanning/toaster) generates live Strudel visuals and rebuilds songs from separated parts.
- [MIDI-grep](https://github.com/dygy/MIDI-grep) transcribes recordings into editable Strudel parts.
- [strudel-music](https://github.com/karmaterminal/strudel-music) composes and renders Strudel with an agent.
- [midi2foxdot](https://github.com/mathigatti/midi2foxdot) inspired this project.
