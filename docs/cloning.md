# Cloning a sound with synths

What worked on five electronic songs: Da Funk (Daft Punk), Edge (REZZ), Canopée (Polo & Pan), Anvil (Lorn) and Hidden (Alex-Productions). These are few, so treat numbers as hints.

## The loop

1. **Pick four bars** and separate them with [Demucs](https://github.com/adefossez/demucs). Fix the tempo and the start of the grid first.
2. **Describe.** An AI that can hear lists every sound: when it plays, its wave, brightness, attack, movement and dirt.
3. **Measure** notes, hits and level per band. Look at both spectrograms side by side.
4. **Write a recipe** based on how producers make that sound.
5. **Try different constructions**, four or five per round. Changing how a sound is built helped far more than turning its knobs.
6. **Compare blind** in two orders, with a near copy of the original and an old version hidden among the options.
7. **Replace one layer at a time** in the original to find the one that hurts most, then go back to 4.

Stop when two rounds improve less than five points out of 100, or when a person says it is there.

## What to copy

- **Harmonics, note by note.** Measure their levels and write them as `s("user").partials([...])`. Listeners heard saws where there were almost pure sines.
- **How the filter opens on each note.** In Da Funk it changes every time.
- **Pitch slides, chop rhythm and the tail of each hit.**
- **The quiet things.** A constant hiss at -50 dB between hits made Edge feel right.
- **Weight.** Check 40 to 250 Hz at equal loudness. Phones and AI listeners miss it.

## Do not trust

- **A metric you optimise.** The version with the best number was once the worst by ear.
- **An AI listener for wrong notes.** It gave the same score to a melody with three wrong notes. Check pitch by measuring.
- **Small differences.** The same clip can move up to 17 points between orders.
- **Dry renders.** Strudel builds reverb in the background, so an offline render has to wait for it. `clone render` does.

## Light code

Heavy code breaks up in the browser, especially on a busy computer. `clone render` prints the cost: 100% means there is no time to spare. Aim for less than 50%. The three clones measured between 29% and 72% on a 2017 laptop and played without dropouts in strudel.cc with nothing else running. Repeat the measurement, because it moves with whatever else is running.

- **Reverb length costs the most.** Going from `roomsize(6)` to `roomsize(2)` cut the cost of Edge by roughly 40% and measured the same against the record. Send all layers that need reverb to one `orbit` with the same size.
- **Every `distort` runs on every note.** They were almost half the cost of Da Funk. Keep the ones that make the timbre and remove the rest.
- **Silent hits still cost.** Write rests instead of `gain(0)`.
- **Count voices.** Notes in the chord × `unison` × layers × overlapping tails. Shorten `release` and `clip`, and put several oscillators in one wave with `partials`.
- **Compare again after making it lighter.** A shortcut in a hi-hat pattern changed its rhythm, and `compare` caught it.
- **Test it in strudel.cc**, not only offline.
