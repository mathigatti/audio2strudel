# Cloning a sound with synths

What worked on six electronic songs: Da Funk (Daft Punk), Edge (REZZ), Canopée (Polo & Pan), Anvil (Lorn), Hidden (Alex-Productions) and Sweet Dreams (Eurythmics), plus one hip hop song with an orchestra, Diamonds From Sierra Leone (Kanye West). These are few, so treat numbers as hints.

## The loop

1. **Pick four bars** and separate them with [Demucs](https://github.com/adefossez/demucs). Fix the tempo and the start of the grid first.
2. **Describe.** An AI that can hear ([tools/listen.sh](../tools/listen.sh)) lists every sound: when it plays, its wave, brightness, attack, movement and dirt.
3. **Measure** notes, hits and level per band. Get the rhythm right before the timbre: on which sixteenth each hit falls, how long it lasts, and whether a note is a new attack or tied to the last one.
4. **Write a recipe** based on how producers make that sound.
5. **Try different constructions**, four or five per round. Changing how a sound is built helped far more than turning its knobs.
6. **Compare blind** in two orders, with a near copy of the original and an old version hidden among the options.
7. **Replace one layer at a time** in the original to find the one that hurts most, then go back to 4.

Before showing a version, look at both spectrograms one above the other and run `clone check`.

Stop when two rounds improve less than five points out of 100, or when a person says it is there.

## What to copy

- **Harmonics, note by note.** Measure their levels and write them as `s("user").partials([...])`. Listeners heard saws where there were almost pure sines.
- **How the filter opens on each note.** In Da Funk it changes every time.
- **Pitch slides, chop rhythm and the tail of each hit.**
- **The quiet things.** A constant hiss at -50 dB between hits made Edge feel right.
- **Weight.** Check 40 to 250 Hz at equal loudness. Phones and AI listeners miss it.

## When a loop repeats many times

Seen in one song, Sweet Dreams, where the riff repeats about 25 times.

- **Fit the steps to the median of the repeats.** Render two bars, compare eight bands per 32nd note and correct the gain of each step. The mean error went from 7.7 to 2.8 dB.
- **If it sounds buzzy, compare harmonics note by note.** Section levels matched, yet everything above the sixth harmonic was about 10 dB too loud. `.ftype("24db")` fixed most of it.
- **Compare each drum hit alone,** in bands and 20 ms steps. The first kick had the right level at the wrong pitch: 49 Hz instead of about 70.
- **Two low sounds that start together can cancel.** Give a slow attack to the one that only adds the tail.
- **Then listen for what is missing.** Levels matched in one section that had lost its chimes.

## Intense bass

Find every zone of strong bass in the song and copy each one, with its intensity and its length.

- **Look at each hit, never at the average.** In Diamonds we transcribed the median of the repeats. That hid 13 explosions of an 808, 15 dB too low, and a person noticed at once. `clone check` now lists the hits that are weak, short or missing.
- **Measure pitch and level every 50 ms below 80 Hz.** One 808 fell from 43 to 39 Hz and held its level before fading. The same sound lasted 0.9 s in the verse and 2.4 s in the first chorus.
- **Give it its own clean layer**, apart from the kick.

## Space

A mono clone can have the right notes, timbre and level and still feel inside the head, close and crowded. A person noticed this. The AI listener did not, because our script sends it mono audio.

- **Place each sound in width, distance and movement**, and write it down next to its timbre.
- **Measure first, part by part.** `clone width` prints sides against centre. About -25 dB is centred, 0 to -10 is wide. In Diamonds the drums, bass and vocals were centred and only the orchestra was wide.
- **Open only what the record opens.** Spread voices with `.pan()`, use a different noise for each ear, and send the wide parts to one short `room`. Keep the sub without either.
- **`.pan()` takes 3 dB from each side** compared with a layer without it. Multiply by 1.41.

## When it is an orchestra

One synth per instrument did not work for a dense sampled orchestra. Following its strongest partials with sine waves did: blind scores went from about 45 to 77 out of 100.

- **Use a long analysis window for low notes and a short one for high notes.** One long window erased the bells and fast runs, and a metric with the same window did not notice.
- **Give a short attack only to new notes**, and add some of what is left as bands of noise. None sounds like MIDI, all of it hisses. We kept 45%.
- **The price is the code.** It took 98 KB, so this is for listening, not for live coding.

## Longer passages

Early notes from [two whole songs](../examples/songs):

- **A section is a `stack` of parts, and `arrange` puts them in order.** The code grows little and the cost does not grow, because one section plays at a time.
- **Phrases must start and end whole.** Some begin one beat before the bar. Add that pickup before the part enters and mute it when the part leaves.
- **Copy the last bar of each section.** Fills, a missing kick or a low tom announce the change. Without them the joins sound abrupt.
- **Check every section on its own.** A good drop hid an intro that was out of time.

## Do not trust

- **Average levels, for rhythm.** An intro measured well per bar while its hi-hat had 12 steps instead of 16. `clone check` finds that. It does not notice wrong notes, and it also flags the mids of sections that sound fine.
- **A metric you optimise.** The version with the best number was once the worst by ear.
- **An AI listener for wrong notes.** It gave the same score to a melody with three wrong notes. Check pitch by measuring.
- **Small differences.** The same clip can move up to 17 points between orders.
- **Right notes in the wrong octave.** A lead had the right notes but its octave below was about 18 dB too strong, so it sounded an octave lower. Compare the level at half the note's frequency with the original, on the lead alone.
- **A limiter in the mix.** It distorted the kick and bass of Diamonds. Turn every version down to the same loudness instead.
- **The offline render as proof.** `.distort('3:.4')` in single quotes rendered fine here and silenced the whole layer in strudel.cc. Use double quotes, play the final code in strudel.cc and read its console.
- **Scores as facts.** They come from one AI listener, with few repetitions. Use them to compare versions inside the same listening session.
- **Dry renders.** Strudel builds reverb in the background, so an offline render has to wait for it. `clone render` does.

## Light code

Heavy code breaks up in the browser, especially on a busy computer. `clone render` prints the cost: 100% means there is no time to spare. Aim for less than 50%. The three clones measured between 29% and 72% on a 2017 laptop and played without dropouts in strudel.cc with nothing else running. Repeat the measurement, because it moves with whatever else is running.

- **Reverb length costs the most.** Going from `roomsize(6)` to `roomsize(2)` cut the cost of Edge by roughly 40% and measured the same against the record. Send all layers that need reverb to one `orbit` with the same size.
- **Every `distort` runs on every note.** They were almost half the cost of Da Funk. Keep the ones that make the timbre and remove the rest.
- **Silent hits still cost.** Write rests instead of `gain(0)`.
- **Count voices.** Notes in the chord × `unison` × layers × overlapping tails. Shorten `release` and `clip`, and put several oscillators in one wave with `partials`.
- **Compare again after making it lighter.** A shortcut in a hi-hat pattern changed its rhythm, and `compare` caught it.
- **Test it in strudel.cc**, not only offline.
