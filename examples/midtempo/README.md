# Midtempo studies

## Hidden by Alex-Productions

Compare the same passage starting at 0:19.2. Open the raw code file and paste the entire contents into [Strudel](https://strudel.cc/).

| Version | Audio | Code |
| --- | --- | --- |
| Reference, re-encoded | [MP3](hidden-original.mp3) | [Source and license](https://www.free-stock-music.com/alex-productions-aggressive-electro-cyberpunk-midtempo-hidden.html) |
| Sample reconstruction | [MP3](hidden-strudel.mp3) | [Standalone JS with 240 embedded WAVs](hidden-samples.js) |
| Spectral transcription | [MP3](hidden-synth.mp3) | [Strudel without samples](hidden-synth.strudel) |

[Music credits and modifications](credits.txt) · [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). Keep the credits with the music and adaptations.

The standard CLI generates the first arrangement from a local recording using `audio2strudel input.mp3 out --bpm 100 --budget 72 112 56`. The standalone file is large. Allow time for it to load.

The second is an experiment outside the CLI. To regenerate it, copy hidden-original.mp3 to original.mp3 and run `python transcribe.py` here with NumPy, SciPy and FFmpeg installed. It tracks up to 17 spectral peaks every 75 ms, joins stable tones, and estimates four noise bands every 37.5 ms. Adjust bassLevel, leadLevel and textureLevel at the top of the score. Set width and ambience between 0 and 1 for stereo spread and reverb. The sub stays centered. Each noise band uses two independent oscillators. The dense score can take time to parse. Some attacks and pitch changes still sound stepped. The previews are offline renders. Browser playback may differ.

## Edge by REZZ

[Study in Strudel](edge.strudel) of 12 bars starting at 0:59.98. The bass, percussion and pulsing upper resonances were tuned by hand. The code contains no recorded audio. Rights to the composition remain with the respective rights holders. The Hidden license does not apply to this arrangement.
