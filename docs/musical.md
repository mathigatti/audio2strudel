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

Open performance/ready.js in Strudel. The code reads from the song down to the sounds:

- `mix` sets the level of each part. Set `hat` to 0 to mute the hats.
- `song` lists the sections in playing order. Reorder, repeat or remove names.
- `fx` applies an effect to every appearance of a section, for example `A: p => p.lpf(500)`.
- `kick`, `snare`, `hat`, `bass` and `lead` hold one bar per line. Drum numbers are accents. Pitches are MIDI notes, `~` is a rest and `@2` holds for two steps.
- `sections` says which line each part plays in each bar, followed by the level of the part. Numbers start at zero.

Editing a line changes every bar that uses it. The section list and per-section effects follow the way [EP](https://github.com/bu3nAmigue/EP) structures its songs.

score.json describes the same score for other tools. Editing it does not update the JS or WAV.

## What is estimated

- **Kick.** A fast rise between 70 and 250 Hz, helped by similarity to the average low attack of the song. The average kick is subtracted before looking for bass notes. No source samples enter the output.
- **Snare and hat.** Bursts of noise, measured with medians that ignore steady tones. A snare must keep ringing after the click.
- **Doubtful drum hits** lean toward what the four bars on each side play at that step.
- **Bass and lead.** The strongest harmonic series in each range, followed with a penalty for changing notes. A repeated note is kept when it has a clear new attack.
- **Sections.** Bars that are nearly the same become one line, then groups of four bars that sound alike share a letter. Small fills can disappear. Sections are counted from the first bar.
- **Mix.** Part levels are chosen so that their sum has the energy of the recording in seven bands, staying near a general mix.

The method cannot recover chords, effects chains, separate stems or changing tempo. Harmonics can still pass for melody.

Use `--mode all --compare` for all three renderings. The musical score prioritizes editing. Sample playback generally retains more of the source timbre. Spectral synthesis retains more simultaneous partials.

## Development checks

Nothing below runs in the normal test suite.

```sh
python tests/evaluate.py --seeds 2000 2030            # labelled random loops
python tests/similarity.py song.mp3:100 other.mp3:126  # real recordings, no labels
python tests/browser.py performance --engine DIST      # records ready.js in Chrome
```

DIST is the dist folder of the `@strudel/web` package. browser.py plays the code in muted headless Chrome, reports Strudel errors and writes browser.wav.

F1 on 30 random loops that were not used for tuning, compared with the first detector:

| Part | First | Current |
| --- | ---: | ---: |
| Kick | 0.74 | 0.92 |
| Snare | 0.82 | 0.91 |
| Hat | 0.48 | 0.92 |
| Bass | 0.66 | 0.89 |
| Lead | 0.77 | 0.83 |

On six excerpts of commercial and CC tracks, all used for tuning, bass pitch similarity went from 0.86 to 0.88 and the band balance error from 3.2 to 2.5 dB. Midrange pitch similarity went from 0.77 to 0.76.

**These numbers do not mean that it sounds better.** In blind listening by a model on 38 seconds of Hidden, the current version won on drums and the first one won overall, because of its bass and lead. No person has judged it yet.
