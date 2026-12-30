# Reconstructing electronic recordings

## Choose the representation

Sample mode splits a stereo mix into low, mid and high bands. It groups similar eighth notes, chooses representatives and fits playback gains. The default budgets are 72, 112 and 56. Small banks can blur changes in texture. The ready.js header embeds the actual WAV files, while pattern.strudel expects the bank to be loaded separately.

Synth mode analyzes a mono mix. It estimates up to 17 sinusoidal peaks using longer windows in the bass and shorter windows in the mids. Adjacent peaks close in pitch and level share an oscillator event for up to 32 ticks. Four filtered noise bands carry texture between peaks. At 100 BPM there are 64 ticks per bar, 37.5 ms per tick. Tonal estimates update every second tick. Other tempos use a power-of-two subdivision near that time resolution.

The score contains frequency, gain and duration, with nonpositive frequency codes reserved for noise bands. A partial last bar is padded for looping. The WAV is trimmed to the input length. Large scores can be slow in the REPL.

## What the studies taught us

**Hidden.** Retriggering all voices made the sustained bass stutter. Tracking simultaneous low peaks and joining stable ones preserved more of its body. Panning upper partials and using independent left and right noise softened the narrow center image. The sub stays centered. This builds an approximation of stereo space from frequency, without recovering the source's exact panning.

**Edge.** The manual study in [edge.strudel](../examples/midtempo/edge.strudel) separates the fast tremolo from a slower double hit. At 100 BPM the second hit follows 150 ms later. Compare the envelope of the high band over a beat before boosting the treble. A missing second attack needs a rhythmic change. Turning up a continuous tone may mask the gap. The CLI does not infer these custom patches automatically.

## Check a change

Run the same excerpt twice with different output directories. For a dry centered baseline use `--mode synth --width 0 --ambience 0`. Raise one control at a time. In the REPL, bassLevel, leadLevel and textureLevel control the three families. Start by muting one at a time.

The Python renderer reads the analysis events in memory and approximates the generated oscillators, amplitude envelopes, filters, panning and reverb. It cannot execute arbitrary JavaScript or render edits to the Strudel file. Compare.html embeds compressed copies normalized by FFmpeg for listening. Use the WAVs for measurements. Monitor the level when switching to the REPL.
