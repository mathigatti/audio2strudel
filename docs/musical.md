# Musical mode · implementation plan

Goal: make a performance score you can change one instrument at a time. Keep samples and spectral synthesis available for closer reconstruction.

1. **Rhythm and pitch.** Estimate kick, snare and hat attacks on sixteenth notes. Track one bass note and one upper note at a time. Validate against the known Pulse and Glass arrangements.
2. **Patterns and dynamics.** Deduplicate bars per instrument, merge sustained notes, estimate brightness and level changes. Expose a short Strudel mixer and reusable phrases. Check that expansion preserves the quantized score.
3. **Playback and review.** Render from the same events, compare all three methods, check actual Strudel scheduling and measure a full track. Include a reproducible example and regression tests.

The role names, group controls and periodic changes are inspired by [moreAbstractLiveCoding](https://github.com/mathigatti/moreAbstractLiveCoding). The default arrangement is deterministic. Random fills and reharmonization would change the transcription.

## Try it

```sh
audio2strudel examples/pulse.mp3 performance --mode musical --bpm 100
```

Open performance/ready.js in Strudel. In the mixer change `hat: .16` to `hat: 0`. The kick pattern in [Pulse](../examples/pulse-musical.strudel) is defined once and reused for four bars. Change one phrase to affect all four repetitions, or duplicate it and change the last entry of kickBars to 1 to vary only the ending. Bar indices start at zero. MIDI pitches use integers, `~` means rest and `@2` holds for two steps.

The JSON file describes the same quantized score for other tools. Editing JSON does not update the JS or WAV. The offline preview uses mono synthesis duplicated across two channels. Browser envelopes and timbres may differ.

## What is estimated

- An early low-frequency pitch drop or energy loss suggests a kick. Repeated waveform attacks help find kicks masked by bass. The analysis template stays in memory. No source samples enter the output.
- Mid and high noise levels and energy around the snare body suggest snares and hats. Simultaneous hits are difficult. Quiet hats may disappear.
- The strongest remaining peaks in two ranges suggest bass and lead pitches. Consecutive equal notes merge within a bar. This can hide repeated attacks or mistake harmonics for melody.
- Each part gets an estimated bar level. Relative high-frequency energy drives one shared low-pass cutoff per bar. These are performance controls. The method cannot identify the original effects chain, recover chords, separate stems or follow a changing tempo.

Use `--mode all --compare` for all three renderings. The musical score prioritizes editing. Sample playback generally retains more of the source timbre. Spectral synthesis retains more simultaneous partials.

## Development checks

The fixtures in examples/build.py supply known reference patterns. Pulse has 12 kicks and 8 snares. Glass has 20 kicks and 8 snares. Tests check the positions, selected pitches, phrase expansion and deterministic rendering. These loops were used for tuning and are not independent accuracy estimates.

On the supplied 100 BPM Hidden example, the musical code takes about 14 KB and the spectral version about 829 KB. This difference includes the reduction to five parts. Only exact repeated phrases share an index. Different dynamics can use the same phrase with different bar levels.
