"""Rebuild a sound in Strudel: render the code with the real engine and measure what is off.

python -m audio2strudel.clone render clone.strudel clone.wav --engine DIST --bars 4
python -m audio2strudel.clone compare original.wav clone.wav other.wav
python -m audio2strudel.clone check original.wav clone.wav --bpm 100
python -m audio2strudel.clone width original.wav clone.wav
python -m audio2strudel.clone link clone.strudel

Render needs Chrome and `pip install websocket-client`. DIST is the dist folder of
the npm package @strudel/web.
"""

import argparse
import base64
import functools
import http.server
import json
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
import zlib
from itertools import pairwise
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile

SR = 48000
PAGE = b"<!doctype html><meta charset=utf-8><script src=/index.js></script>"
# Reverb impulses are built asynchronously: without the wait, renders come out dry.
SETUP = """(() => {
  window.errors = [];
  addEventListener('unhandledrejection', e => errors.push(String(e.reason)));
  for (const k of ['log', 'warn', 'error']) console[k] = (...a) => {
    const t = a.join(' ');
    if (/not found|error|fail/i.test(t) && !/duck target/.test(t)) errors.push(t.slice(0, 300));
  };
  window.render = async (code, bars, sr, channels) => {
    let cps = .5;
    window.setcps = v => { cps = v }; window.setcpm = v => { cps = v / 60 };
    const { output } = strudel.transpiler(code, { addReturn: false, wrapAsync: false });
    const pattern = (0, eval)(output), seconds = bars / cps;
    const ctx = new OfflineAudioContext(channels, Math.ceil((seconds + .02) * sr), sr);
    strudel.setAudioContext(ctx); strudel.setSuperdoughAudioController(null);
    strudel.resetGlobalEffects?.();
    await strudel.initAudio({ maxPolyphony: 100000 });
    const haps = pattern.queryArc(0, bars, { _cps: cps }).filter(h => h.hasOnset());
    for (const h of haps) {
      const begin = h.whole.begin.valueOf();
      h.ensureObjectValue?.();
      await strudel.superdough({ ...h.value }, .02 + begin / cps, h.duration.valueOf() / cps, cps, begin);
    }
    if (haps.some(h => h.value.room)) await new Promise(r => setTimeout(r, 1000));
    const start = performance.now(), done = await ctx.startRendering();
    const cost = (performance.now() - start) / 1000 / seconds;
    const all = new Float32Array(done.length * channels);
    for (let i = 0; i < channels; i++) all.set(done.getChannelData(i), i * done.length);
    const bytes = new Uint8Array(all.buffer);
    let s = '';
    for (let i = 0; i < bytes.length; i += 32768) s += String.fromCharCode(...bytes.subarray(i, i + 32768));
    return JSON.stringify({ audio: btoa(s), errors, cost });
  };
})()"""
SPACE = [30, 120, 300, 800, 2000, 5000, 12000]
BANDS = [20, 40, 60, 90, 140, 250, 500, 1000, 4000, 12000]


def render(code, engine, bars=4, chrome=None, channels=1):
    """Return 48 kHz audio of the first bars and the CPU cost of playing it live.

    A cost of 1 needs all the time there is, so the sound will break up.
    With channels=2 the audio has one column per ear and the level of strudel.cc.
    Mono adds both ears, so it comes out 6 dB louder.
    """
    import websocket

    chrome = chrome or next(
        filter(None, map(shutil.which, ("google-chrome", "chromium", "chrome"))), None
    )
    if not chrome:
        raise FileNotFoundError("Chrome not found. Use --chrome")

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path != "/":
                return super().do_GET()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(PAGE)))
            self.end_headers()
            self.wfile.write(PAGE)

    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(Handler, directory=str(engine))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        browser = subprocess.Popen(
            [
                chrome,
                "--headless=new",
                "--mute-audio",
                "--autoplay-policy=no-user-gesture-required",
                "--remote-debugging-port=0",
                "--remote-allow-origins=*",
                f"--user-data-dir={profile}",
                f"http://127.0.0.1:{server.server_port}/",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            port = Path(profile, "DevToolsActivePort")
            socket = websocket.create_connection(
                until(lambda: page_url(port), "Chrome did not start"), timeout=300
            )

            def js(expression):
                params = {"expression": expression, "awaitPromise": True}
                params["returnByValue"] = True
                call = {"id": 1, "method": "Runtime.evaluate", "params": params}
                socket.send(json.dumps(call))
                result = json.loads(socket.recv())["result"]
                if "exceptionDetails" in result:
                    error = result["exceptionDetails"].get("exception", {})
                    raise ValueError(error.get("description", "Strudel error")[:600])
                return result["result"].get("value")

            until(lambda: js("typeof strudel") == "object", f"No index.js in {engine}")
            js("strudel.initStrudel().then(() => 1)")
            js(SETUP)
            # The first pass also compiles the engine. Only the second shows the cost.
            for _ in range(2):
                out = json.loads(js(f"render({json.dumps(code)}, {bars}, {SR}, {channels})"))
        finally:
            browser.terminate()
            browser.wait()
            server.shutdown()
    if out["errors"]:
        raise ValueError("\n".join(out["errors"][:5]))
    audio = np.frombuffer(base64.b64decode(out["audio"]), np.float32)
    audio = audio.reshape(channels, -1)[:, SR // 50 :].T
    return audio[:, 0] if channels == 1 else audio, out["cost"]


def page_url(port):
    if not port.exists() or not port.read_text().strip():
        return None
    url = f"http://127.0.0.1:{port.read_text().split()[0]}/json"
    pages = [p for p in json.load(urllib.request.urlopen(url)) if p["type"] == "page"]
    return pages[0]["webSocketDebuggerUrl"] if pages else None


def until(check, message, seconds=30):
    for _ in range(seconds * 10):
        if value := check():
            return value
        time.sleep(0.1)
    raise RuntimeError(message)


def link(code):
    """strudel.cc address that carries the code inside, compressed."""
    packed = base64.urlsafe_b64encode(zlib.compress(code.encode(), 9)).decode()
    return "https://strudel.cc/#~" + packed.rstrip("=")


def load(path):
    """Mono 48 kHz audio at a fixed loudness, so that level never counts as timbre."""
    raw = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(SR)]
        + ["-f", "f32le", "-"]
    )
    x = np.frombuffer(raw, "<f4").astype(float)
    return x * 0.1 / (np.sqrt((x**2).mean()) + 1e-12)


def width(path):
    """Sides against centre in dB for each band of SPACE. Mono is -60, wide is near 0."""
    raw = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", path, "-ac", "2", "-ar", str(SR)]
        + ["-f", "f32le", "-"]
    )
    x = np.frombuffer(raw, "<f4").reshape(-1, 2).astype(float)
    out = []
    for pair in pairwise(SPACE):
        sos = signal.butter(3, pair, "band", fs=SR, output="sos")
        y = signal.sosfiltfilt(sos, x, axis=0)
        centre, sides = y.sum(1).std() + 1e-9, np.diff(y).std()
        out.append(max(-60, 20 * np.log10(sides / centre + 1e-9)))
    return np.array(out)


def mel(x, size=2048, rows=80):
    """Log mel spectrogram, 100 frames a second."""
    power = abs(signal.stft(x, SR, nperseg=size, noverlap=size - 480)[2]) ** 2
    f = np.arange(size // 2 + 1) * SR / size
    top = 2595 * np.log10(1 + np.array([30, 16000]) / 700)
    edges = 700 * (10 ** (np.linspace(*top, rows + 2) / 2595) - 1)
    low, mid, high = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    bank = np.clip(np.minimum((f - low) / (mid - low), (high - f) / (high - mid)), 0, 1)
    return 10 * np.log10(bank @ power + 1e-9)


def distance(a, b):
    """Mean difference in dB, frame by frame. Good to discard, not to pick a winner."""
    a, b = mel(a), mel(b)
    n, floor = min(a.shape[1], b.shape[1]), a.max() - 60
    return abs(np.maximum(a[:, :n], floor) - np.maximum(b[:, :n], floor)).mean()


def levels(x):
    """Level in dB of each band in BANDS."""
    return np.array(
        [
            10 * np.log10((signal.sosfiltfilt(sos, x) ** 2).mean() + 1e-12)
            for sos in (
                signal.butter(4, pair, "band", fs=SR, output="sos")
                for pair in pairwise(BANDS)
            )
        ]
    )


def crest(x):
    return 20 * np.log10(abs(x).max() / (np.sqrt((x**2).mean()) + 1e-12))


def report(original, clones):
    ref = load(original)
    base = levels(ref)
    names = [f"{a}-{b}" for a, b in pairwise(BANDS)]
    lines = [f"{'dB vs original':24}{'mel':>6}" + "".join(f"{n:>11}" for n in names)]
    lines[0] += "  crest"
    for path in clones:
        x = load(path)
        diff = "".join(f"{d:+11.1f}" for d in levels(x) - base)
        lines.append(
            f"{Path(path).name[:23]:24}{distance(ref, x):6.2f}{diff}{crest(x) - crest(ref):+7.1f}"
        )
    return "\n".join(lines)


def onsets(x):
    """How strongly the sound rises, 100 times a second."""
    hop = SR // 100
    env = np.sqrt(np.convolve(x**2, np.ones(hop) / hop, "same")[::hop])
    env = np.log(env + env.max() * 0.003 + 1e-12)
    rise = np.maximum(0, env - np.concatenate([env[:2], env[:-2]]))
    return np.convolve(rise, [0.25, 0.5, 1, 0.5, 0.25], "same")


def booms(original, clone, offset):
    """Start and end, in seconds, of the intense bass that is weak or short in the clone.

    Looks at every hit on its own. An average over bars or repeats hides a missing one.
    """
    hop = SR // 20
    found = []
    for edges in ((25, 50), (50, 80)):
        sos = signal.butter(4, edges, "band", fs=SR, output="sos")
        a, b = (
            10 * np.log10((y[: len(y) // hop * hop].reshape(-1, hop) ** 2).mean(1) + 1e-9)
            for y in (signal.sosfiltfilt(sos, x) for x in (original, clone))
        )
        n = min(len(a), len(b))
        a, b = a[:n], b[:n] - offset
        loud = np.flatnonzero(a > np.percentile(a, 99) - 9)
        for zone in np.split(loud, np.flatnonzero(np.diff(loud) > 3) + 1):
            if len(zone) < 3:
                continue
            power = [10 * np.log10(np.mean(10 ** (x[zone] / 10))) for x in (a, b)]
            if power[1] < power[0] - 4 or (b[zone] > a[zone] - 6).mean() < 0.6:
                found.append((zone[0] * hop / SR, (zone[-1] + 1) * hop / SR))
    return sorted(found)


def check(original, clone, bpm):
    """Bars, counted from 0, whose level or rhythm is off. Both start on the same downbeat.

    Average levels do not reveal a pattern that plays out of time, so rhythm goes apart.
    """
    bar = 240 / bpm
    bars = int(min(len(original), len(clone)) / SR / bar)
    found = {}
    db = lambda x: 20 * np.log10(np.sqrt(np.mean(x**2)) + 1e-6)
    cut = lambda x, i, rate: x[int(i * bar * rate) : int((i + 1) * bar * rate)]
    bands = {"low": (35, 250), "mid": (400, 1500), "hats": (6000, 14000)}
    diffs = {}
    for name, edges in bands.items():
        sos = signal.butter(3, edges, "band", fs=SR, output="sos")
        a, b = (signal.sosfiltfilt(sos, x) for x in (original, clone))
        la, lb = (np.array([db(cut(x, i, SR)) for i in range(bars)]) for x in (a, b))
        audible = np.maximum(la, lb) > np.percentile(la, 90) - 20
        diffs[name] = lb - la, audible
        if name == "low":  # a ringing bass hides its own attacks
            continue
        oa, ob = onsets(a), onsets(b)
        match = [
            np.nan_to_num(np.corrcoef(cut(oa, i, 100), cut(ob, i, 100))[0, 1])
            for i in range(bars)
        ]
        found[f"rhythm {name}"] = [
            i for i in range(bars) if audible[i] and match[i] < 0.5
        ]
    offset = np.median(np.concatenate([d[ok] for d, ok in diffs.values()]))
    for name, (d, ok) in diffs.items():
        found[f"level {name}"] = [
            i for i in range(bars) if ok[i] and abs(d[i] - offset) > 6
        ]
    found["bass hits"] = sorted(
        {int(a / bar) for a, _ in booms(original, clone, offset) if a < bars * bar}
    )
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    r = commands.add_parser("render", help="Strudel file to WAV")
    r.add_argument("code", type=Path)
    r.add_argument("output", type=Path)
    r.add_argument("--engine", type=Path, required=True)
    r.add_argument("--bars", type=float, default=4)
    r.add_argument("--chrome")
    r.add_argument("--stereo", action="store_true", help="Keep pan and room as heard")
    c = commands.add_parser("compare", help="Measure clones against the original")
    c.add_argument("original")
    c.add_argument("clones", nargs="+")
    h = commands.add_parser("check", help="List the bars whose level or rhythm is off")
    h.add_argument("original")
    h.add_argument("clone")
    h.add_argument("--bpm", type=float, required=True)
    w = commands.add_parser("width", help="Sides against centre, band by band")
    w.add_argument("files", nargs="+")
    k = commands.add_parser("link", help="Address that opens the code in strudel.cc")
    k.add_argument("code", type=Path)
    args = parser.parse_args()
    if args.command == "link":
        print(link(args.code.read_text(encoding="utf8")))
        return
    if args.command == "width":
        names = [f"{a}-{b}" for a, b in pairwise(SPACE)]
        print(f"{'sides vs centre, dB':24}" + "".join(f"{n:>11}" for n in names))
        for path in args.files:
            row = "".join(f"{v:11.1f}" for v in width(path))
            print(f"{Path(path).name[:23]:24}{row}")
        return
    if args.command == "compare":
        print(report(args.original, args.clones))
        return
    if args.command == "check":
        for name, bars in check(
            load(args.original), load(args.clone), args.bpm
        ).items():
            print(f"{name:12} {', '.join(map(str, bars)) or 'ok'}")
        return
    code = args.code.read_text(encoding="utf8")
    audio, cost = render(
        code, args.engine, args.bars, args.chrome, 2 if args.stereo else 1
    )
    peak = abs(audio).max()
    wavfile.write(args.output, SR, audio)
    print(f"{args.output}: {len(audio) / SR:.1f} s, peak {peak:.2f}, cost {cost:.0%}")
    if cost > 0.5:
        print(
            "Heavy: it may stutter while playing live. Close other programs and repeat"
        )
    if peak > 1:
        print("Peak over 1: it will clip in the browser")


if __name__ == "__main__":
    main()
