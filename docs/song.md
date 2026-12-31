# Whole songs

This mode cuts sounds from the recording. To rebuild sounds with synths, see [cloning](cloning.md).

`python -m audio2strudel.song song.mp3 -o out` turns a recording into parts, sections and an order.

1. **Separate.** [Demucs](https://github.com/adefossez/demucs) splits drums, bass, voice and the rest. On a CPU it takes about 1.5 times the song length. Use `--stems FOLDER` to reuse drums.wav, bass.wav, other.wav and vocals.wav.
2. **Find the grid.** The drums set the tempo. The four-bar phrases start where the sound changes the most.
3. **Find repeats.** Every instrument is compared with itself in blocks of four bars, by timbre and by notes. A block that matches another one after a filter or a volume change reuses it with `.lpf()`, `.hpf()` or `.postgain()`. A loop that enters later uses `.early()`.
4. **Write the parts.** Drums become patterns of single hits and the bass becomes notes, both with sounds cut from the song. When that sounds less than 75% like the recording, the part is a four-bar loop cut into 16 beats.
5. **Write the song.** Equal combinations of parts share a letter, and `arrange` lists them with their time.

## Limits

- It needs a steady tempo in 4/4. Set `--bpm` if the detected tempo is wrong.
- Sections shorter than four bars are absorbed by their block.
- It finds filters and volume changes. Reverb, delay and other effects stay inside the recorded loops.
- Verses with different lyrics never repeat, so songs with vocals need more loops and a larger file.
- ready.js contains audio from the source. Check permissions before publishing it.
