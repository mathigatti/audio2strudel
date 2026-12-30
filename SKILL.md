---
name: audio2strudel
description: Turn a local recording or MIDI file into playable Strudel code. Use for sample-based arrangements, live coding and MIDI note patterns.
---

Run the installed audio2strudel command. To install from this skill directory, use python -m pip install . in a virtual environment. Audio decoding requires FFmpeg on PATH.

Use audio2strudel INPUT NEW_DIR. For a small loop start with --budget 4 8 4. For an entire track use the defaults. The numbers cap the samples in the low, middle and high bands. Supply --bpm when known or when the automatic estimate drifts.

For audio, deliver ready.js and preview.wav. The preview mixes events in Python and can differ from browser playback. Check that it has the same duration as the input. If listening is available, compare a transition and a sustained note. Report audible limitations. Keep generated banks private unless the user wants them shared and has the rights to do so.

For MIDI, deliver ready.js. The converter uses a fixed tempo and sixteenth-note grid. The audio path uses frequency bands, which can contain multiple instruments.
