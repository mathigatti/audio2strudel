---
name: audio2strudel
description: Rebuild the sounds of a recording as short editable Strudel code, or convert audio and MIDI to Strudel. Use for cloning timbres with synths, sample extraction, listening comparisons and iterative timbre matching.
---

Install with `python -m pip install .` from this skill's repository in a virtual environment. Audio requires FFmpeg on PATH. No model key is needed for conversion.

## Choose a deliverable

- To rebuild the timbre with synths in short code, follow [the cloning method](docs/cloning.md) and use `python -m audio2strudel.clone`. Keep it readable, run `clone check`, look at its cost and test it in strudel.cc. If you cannot hear audio, ask a model that can with `tools/listen.sh`, or ask the person. Tell the person that the files go to OpenAI before the first use. The [clones](examples/clones) are the reference for style and length.
- For a close reconstruction from the supplied recording, use `audio2strudel song.mp3 out --mode samples`. The bank contains clips of the source. Start with `--budget 4 8 4` for short loops.
- For synthesized voices only, use `--mode synth`. This estimates partials and noise, including any vocals as part of the mix.
- For a whole song as sections, use `python -m audio2strudel.song song.mp3 -o out`. It needs Demucs. See [whole songs](docs/song.md).
- For a two-method test, use `audio2strudel song.mp3 out --mode both --compare`. Share compare.html locally. It embeds the recording even if you requested only synthesis.
- For synthetic vocals, use [midi2voice](https://github.com/mathigatti/midi2voice). It sings a MIDI melody with lyrics in English or Spanish, offline. Follow its SKILL.md, render the voice as a WAV and mix it over the instrumental. Strudel does not sing it live.
- For MIDI, use `audio2strudel notes.mid out`. Deliver ready.js. This path uses a fixed tempo and a sixteenth-note grid.

Use a new directory for every pass. Supply `--bpm` for a known steady tempo. In multi-mode runs, look inside samples/, synth/ for ready.js and preview.wav. Each ready.js is standalone. Preview audio is an offline approximation.

## Look it up first

If the song or the artist is well known, search the web before designing the sounds. Interviews with the people who recorded it, magazine articles and synth recipes often name the instruments, waveforms, layers and panning. Use them for the structure and measure the recording for the values. If sources disagree, trust the interviews first.

## Improve a match

1. If audio perception is available, listen to the same short interval of the source and both previews at matched loudness. Pick a sustained note, a transient and a transition. Record timestamps and a specific difference before adjusting the sound. If only signal analysis is available, report measurements and avoid claims about listening.
2. Check the downbeats near the beginning and end. If alignment drifts, correct BPM before changing effects. For a changing tempo, work in separate steady sections.
3. Compare the center (L+R) and sides (L-R) in the bass and upper bands. Compare the decay after the hit with the quietest part of the same beat. A wide sound can have a short tail. Adjust `--width` and `--ambience` independently from 0 to 1. For sample mode, increase the budget only in the band with repetitive or missing detail.
4. Check the punch and the space of the low end on their own. Trace the pitch of each low hit: a drum tuned a few half tones off loses its deep part, and it can cancel a held bass note. Look for a bass note that covers the kick. If a hit feels weaker than the record, compare its harmonics, because it can be a low sawtooth and not a sine, and its tail from 100 to 220 ms, because a long tail hides the next hit. Compare the sides below 200 Hz too, because a mono low end sounds small when the record has a room around it.
5. Keep a baseline. Render a new pass, compare the same intervals, then check a second section for regressions. Check preview length against the input and listen for doubled attacks or abrupt cuts. Deliver the preferred version and any remaining limitations.

See [the technique notes](docs/techniques.md) for pulse envelopes, tone tracking and preview limits. Manual edits to ready.js need playback in Strudel. The CLI preview reflects the generated score before those edits.
