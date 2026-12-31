"""Production events in electronic music, from separated stems. Knows nothing about Strudel.
Every detector returns a list, empty when there is nothing to report.

Input: mono float arrays at 48 kHz. `bpm` and `offset` (seconds to the first beat) place the
results on the grid; `start`, `end` and `at` count beats from there.
"""

import numpy as np
from scipy import ndimage, signal

SR = 48000


def frames(x, n=2048, h=480):
    y = np.pad(x, (n // 2, n))
    k = 1 + len(x) // h
    fr = np.lib.stride_tricks.sliding_window_view(y, n)[::h][:k]
    return abs(np.fft.rfft(fr * np.hanning(n), axis=1)) ** 2 / n


F = np.fft.rfftfreq(2048, 1 / SR)
db = lambda p: 10 * np.log10(p + 1e-9)


def bandrow(P, lo, hi):
    return P[:, (F >= lo) & (F < hi)].sum(1)


def per_beat(v, bpm, offset, f=np.median):
    hop = 60 / bpm * 100
    n = int((len(v) - offset * 100) / hop)
    return np.array(
        [
            f(
                v[
                    int(offset * 100 + i * hop) : max(
                        int(offset * 100 + (i + 1) * hop),
                        int(offset * 100 + i * hop) + 1,
                    )
                ]
            )
            for i in range(n)
        ]
    )


def kicks(drums):
    e = db(bandrow(frames(drums), 30, 120))
    d = np.maximum(0, e[3:] - e[:-3])
    top = np.percentile(e, 98)
    p, _ = signal.find_peaks(d, height=8, distance=12)
    return np.array([i for i in p if e[i : i + 8].max() > top - 12]) / 100


def ramps(v, least, span, slack, jump=1e9):
    """Stretches of at least `span` beats where v climbs by `least`, never falling more than `slack` from its peak."""
    out = []
    i = 0
    while i < len(v) - span:
        top = v[i]
        end = i
        for j in range(i + 1, len(v)):
            if v[j] < top - slack or v[j] < v[i] - 1 or v[j] - v[j - 1] > jump:
                break  # a jump is something entering, not a climb
            if v[j] > top:
                top, end = v[j], j
        if end - i + 1 >= span and top - v[i] >= least:
            # drop the flat start
            while i < end and v[i + 1] <= v[i] + 0.2:
                i += 1
            r = np.arange(end - i + 1)
            c = np.corrcoef(r, v[i : end + 1])[0, 1] if end - i > 2 else 0
            if end - i + 1 >= span and c > 0.85:
                out.append((i, end + 1, float(top - v[i])))
            i = end + 1
        else:
            i += 1
    return out


def risers(x, bpm, offset=0, least=8, span=6):
    """Noise between the hits getting louder for bars. x: everything except voice."""
    P = frames(x)
    k = (F > 1500) & (F < 12000)
    B = P[:, k]
    floor = db(
        np.percentile(B.reshape(len(B), -1), 25, axis=1) * k.sum()
    )  # valleys between harmonics: only noise fills them
    v = per_beat(floor, bpm, offset, lambda a: np.percentile(a, 25))
    top = np.percentile(db(P.sum(1)), 95)
    return [
        {"kind": "riser", "start": a, "end": b, "rise": round(r, 1)}
        for a, b, r in ramps(np.maximum(v, top - 65), least, span, 2.5, 7)
        if v[b - 1] > top - 42
    ]


def sweeps(x, bpm, offset=0, least=1.2, span=6):
    """A low-pass opening: brightness climbs while the low mids stay. x: the synths."""
    P = frames(x)
    hop = 60 / bpm * 100
    n = int((len(P) - offset * 100) / hop)
    k = (F > 100) & (F < 14000)
    f = F[k]
    B = np.array(
        [
            P[int(offset * 100 + i * hop) : int(offset * 100 + (i + 1) * hop)].mean(0)
            for i in range(n)
        ]
    )
    # take the noise away so that a riser does not look like an opening filter
    floor = ndimage.percentile_filter(B, 25, size=(1, 41))
    T = np.maximum(B - 4 * floor, 0)[:, k]
    lo = db(T[:, f < 400].sum(1))
    loud = db(T.sum(1))
    C = np.cumsum(T, 1)
    v = np.log2(f[(C < C[:, -1:] * 0.98).sum(1).clip(0, k.sum() - 1)])
    ok = loud > np.percentile(loud, 95) - 25
    if ok.sum() < span:
        return []
    v = np.interp(np.arange(n), np.where(ok)[0], v[ok])
    v = np.array([np.median(v[max(0, i - 1) : i + 2]) for i in range(n)])
    return [
        {
            "kind": "filter",
            "start": a,
            "end": b,
            "octaves": round(r, 1),
            "from_hz": int(2 ** v[a]),
            "to_hz": int(2 ** v[b - 1]),
        }
        for a, b, r in ramps(v, least, span, 0.4, 1.5)
        if ok[a:b].mean() > 0.8
        and abs(np.median(lo[b - 3 : b]) - np.median(lo[a : a + 3])) < 9
    ]


def sidechain(x, drums, bpm, least=3):
    """The synths duck after each kick and come back. Compared with the same place in beats that have no kick."""
    e = db(bandrow(frames(x, 2048), 300, 12000))
    beat = 60 / bpm
    K = kicks(drums)
    if len(K) < 6:
        return []
    n = int(min(np.median(np.diff(K)), beat) * 100)
    W = [
        e[int(t * 100) - 4 : int(t * 100) + n]
        for t in K
        if t > 0.05 and int(t * 100) + n < len(e)
    ]
    W = np.array(W)
    W = W[W.max(1) > np.percentile(e, 95) - 20]
    if len(W) < 6:
        return []
    W = np.maximum(W - np.percentile(W, 90, axis=1, keepdims=True), -30)
    c = np.median(W, 0)
    c = signal.savgol_filter(c, 5, 1)
    low = int(c[2 : 4 + int(0.15 * 100)].argmin()) + 2
    depth = -c[low]
    after = c[low:]
    back = np.argmax(after > -1.5) if (after > -1.5).any() else 0
    agree = np.mean(W[:, low] < -least / 2)
    if depth < least or back < 8 or agree < 0.7:
        return []
    # gates jump back at once, a compressor climbs
    climb = np.diff(after[: back + 1])
    smooth = climb.max() / max(depth, 1)
    if smooth > 0.2:
        return []
    return [
        {
            "kind": "sidechain",
            "depth": round(float(depth), 1),
            "recovery": round(float(back) / 100, 2),
            "smooth": round(float(smooth), 2),
        }
    ]


def wobble(x, bpm, offset=0):
    """The filter opens and closes at a fixed rate, in cycles per bar."""
    P = frames(x)
    hi = db(bandrow(P, 500, 6000))
    lo = db(bandrow(P, 30, 100))
    bar = 240 / bpm * 100
    out = []
    for i in range(int((len(hi) - offset * 100) / bar)):
        s = slice(int(offset * 100 + i * bar), int(offset * 100 + (i + 1) * bar))
        d = hi[s] - lo[s]
        if np.percentile(lo[s], 10) < np.percentile(lo, 90) - 9:
            continue  # the note must hold: otherwise it is rhythm
        d = np.clip(d, np.median(d) - 20, None)
        d = d - d.mean()
        Z = abs(np.fft.rfft(d * np.hanning(len(d)))) ** 2
        k = int(Z[3:20].argmax()) + 3
        if d.std() > 1.5 and Z[max(1, k - 1) : k + 2].sum() / Z[1:40].sum() > 0.5:
            out.append((i, k, float(d.std() * 2.8)))
    if len(out) < 2:
        return []
    r = np.array([o[1] for o in out])
    m = int(np.median(r))
    return (
        [
            {
                "kind": "wobble",
                "per_bar": m,
                "depth": round(float(np.median([o[2] for o in out])), 1),
                "bars": len(out),
            }
        ]
        if np.mean(abs(r - m) <= 1) > 0.6
        else []
    )


def drops(mix, bpm, offset=0, least=9):
    """The lows go away for at least a bar and come back."""
    e = db(bandrow(frames(mix), 30, 120))
    v = per_beat(e, bpm, offset, lambda a: np.percentile(a, 80))
    top = np.percentile(v, 85)
    out = []
    q = 0
    wait = 0
    for i, a in enumerate(v):
        if a < top - least:
            q += 1
            wait = 0
        elif q >= 4 and a > top - 4:
            out.append(
                {
                    "kind": "drop",
                    "at": i,
                    "quiet": q,
                    "jump": round(
                        float(a - np.median(v[max(0, i - q - wait) : i - wait])), 1
                    ),
                }
            )
            q = 0
        else:
            wait += 1
            if wait > 4 or q < 4:
                q = wait = 0
    return out
