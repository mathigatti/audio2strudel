import mido

DRUMS = {
    35: "bd",
    36: "bd",
    38: "sd",
    40: "sd",
    39: "cp",
    42: "hh",
    44: "hh",
    46: "oh",
    47: "mt",
    49: "cr",
    51: "rd",
}


def read_midi(source, bpm):
    mid = mido.MidiFile(source)
    tempo_us = 500000
    active, events = {}, []
    tick = 0
    for m in mido.merge_tracks(mid.tracks):
        tick += m.time
        pos = round(tick * 4 / mid.ticks_per_beat)
        if m.type == "set_tempo":
            if tick and tempo_us != m.tempo:
                print("Tempo change flattened at tick", tick)
            else:
                tempo_us = m.tempo
        if m.type not in ("note_on", "note_off"):
            continue
        key = (m.channel, m.note)
        if key in active:
            start, vel = active.pop(key)
            events.append((start, max(1, pos - start), *key, vel))
        if m.type == "note_on" and m.velocity:
            active[key] = pos, m.velocity
    return bpm or mido.tempo2bpm(tempo_us), round(tick * 4 / mid.ticks_per_beat), events


def strudel(bpm, length, events, meter):
    # Group simultaneous pitches by duration and velocity. Overlaps use separate voices.
    lanes = {}
    for i, d, ch, key, v in sorted(events):
        name = DRUMS.get(key, "perc") if ch == 9 else f"ch{ch + 1}"
        lanes.setdefault(name, {}).setdefault((i, d, v), []).append(str(key))
    width = meter * 4
    out = [f"setcpm({bpm:.3f} / {meter})", "", "stack("]
    for name, groups in lanes.items():
        voices = []
        for (i, d, v), keys in groups.items():
            voice = next((r for r in voices if i not in r), None)
            if voice is None:
                voice = {}
                voices.append(voice)
            voice[i] = (keys, d, v)
        for voice in voices:
            drum = name in DRUMS.values() or name == "perc"
            bars = []
            for start in range(0, length, width):
                cells = []
                for i in range(start, start + width):
                    if i not in voice:
                        cells.append("~")
                        continue
                    keys, d, v = voice[i]
                    token = (
                        name
                        if drum
                        else keys[0]
                        if len(keys) == 1
                        else "[" + ",".join(keys) + "]"
                    )
                    cells.append(token)
                bars.append("[" + " ".join(cells) + "]")
            period = next(
                n
                for n in range(1, len(bars) + 1)
                if len(bars) % n == 0 and bars == bars[:n] * (len(bars) // n)
            )
            pattern = "<" + "\n    ".join(bars[:period]) + ">"
            sound = "s" if drum else "note"
            out.append(f"  // {name}\n  {sound}(`{pattern}`)")
            if not drum:
                out.append('    .s("triangle")')
            for attr, index, factor in [
                ("gain", 2, 0.007 if drum else 0.003),
                ("legato", 1, 1),
            ]:
                if drum and attr == "legato":
                    continue
                values = {
                    i: round(event[index] * factor, 3) for i, event in voice.items()
                }
                if len(set(values.values())) == 1:
                    arg = str(next(iter(values.values())))
                else:
                    arg = (
                        '"<'
                        + " ".join(
                            "["
                            + " ".join(
                                str(values.get(j, 1)) for j in range(i, i + width)
                            )
                            + "]"
                            for i in range(0, length, width)
                        )
                        + '>"'
                    )
                out.append(f"    .{attr}({arg})")
            out[-1] += ","
    return "\n".join(out + [")", ""])
