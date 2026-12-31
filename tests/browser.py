"""Optional: record ready.js through Strudel's own audio engine in muted headless Chrome.

python tests/browser.py out/musical --engine path/to/@strudel/web/dist
The engine folder needs index.js and assets/. Playback is real time, so long scores
are split into bar-aligned sections recorded in parallel.
Writes browser.wav next to ready.js, aligned with preview.wav.
"""

import argparse
import http.server
import json
import shutil
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile

PAGE = """<!doctype html><meta charset="utf-8"><script src="/index.js"></script><script>
(()=>{const errors=[],report=m=>{if(!/duck target/.test(m))errors.push(String(m).slice(0,300))};
addEventListener('error',e=>report(e.message));
addEventListener('unhandledrejection',e=>report(e.reason?.message||e.reason));
for(const k of ['log','warn','error'])console[k]=(...a)=>{const t=a.join(' ');if(/not found|error|fail/i.test(t))report(t)};
const post=(url,body)=>fetch(url,{method:'POST',body});
(async()=>{try{
  const ctx=new AudioContext({sampleRate:48000}),bus=new GainNode(ctx),real=ctx.destination;
  Object.defineProperty(bus,'maxChannelCount',{value:2});
  await strudel.initStrudel({audioContext:ctx,onEvalError:e=>report(e.message)});
  Object.defineProperty(ctx,'destination',{get:()=>bus});
  await ctx.resume();await strudel.initAudio();
  const tap=ctx.createScriptProcessor(4096,2,1),blocks=[];bus.connect(tap);tap.connect(real);
  tap.onaudioprocess=e=>{const a=e.inputBuffer.getChannelData(0),b=e.inputBuffer.getChannelData(1);
    blocks.push(Float32Array.from(a,(v,i)=>(v+b[i])/2))};
  const code=await (await fetch('/ready.js')).text();
  // Decode embedded samples first. Strudel would skip their first hit.
  await Promise.all((code.match(/data:audio[^']+/g)||[]).map(u=>strudel.loadBuffer(u,ctx)));
  await strudel.evaluate(code);
  // Reading a large score takes seconds. Keep only the last one before playback.
  blocks.splice(0,Math.max(0,blocks.length-12));
  await new Promise(r=>setTimeout(r,SECONDS*1000));strudel.hush();
  await post('/audio',new Blob(blocks));
}catch(e){report(e.stack)}await post('/done',JSON.stringify(errors))})()})()</script>"""


# Seconds that a large score may take to start.
WAIT = 20


def record(code, engine, seconds, chrome):
    """Return 48 kHz mono audio and the errors reported by Strudel."""
    got = {}
    done = threading.Event()

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = {
                "/": PAGE.replace("SECONDS", str(seconds)).encode(),
                "/ready.js": code.encode(),
            }.get(self.path)
            if body is None:
                return super().do_GET()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            got[self.path] = self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()
            if self.path == "/done":
                done.set()

    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(Handler, directory=str(engine))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        browser = subprocess.Popen(
            [
                chrome,
                "--headless=new",
                "--mute-audio",
                "--disable-gpu",
                "--autoplay-policy=no-user-gesture-required",
                f"--user-data-dir={profile}",
                f"http://127.0.0.1:{server.server_port}/",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            finished = done.wait(seconds + 60)
        finally:
            browser.terminate()
            browser.wait()
            server.shutdown()
    if not finished:
        raise TimeoutError("Chrome did not finish")
    return np.frombuffer(got.get("/audio", b""), "<f4"), json.loads(got["/done"])


def envelope(x):
    z = x[: len(x) // 240 * 240].reshape(-1, 240)
    return np.sqrt((z * z).mean(1))


def align(x, y, sr):
    """Trim x to the onsets of y and return it with the lag in samples."""
    # Samples repeat the exact waveform. Synths differ in phase, so use onsets.
    probe = y[: min(len(y), 12 * sr)]
    heard = x[: len(probe) + WAIT * sr]
    # A louder repeat of the same loop must not win over the right one.
    power = signal.oaconvolve(heard**2, np.ones(len(probe)), "valid")
    norm = np.sqrt(np.maximum(power, 1e-4 * power.max() + 1e-9))
    score = signal.correlate(heard, probe, "valid") / norm
    # Loops match again some bars later. Take the first match.
    lag = int(np.argmax(score > 0.97 * score.max()))
    lag += int(np.argmax(score[lag : lag + sr // 100]))
    if score[lag] < 0.3 * np.linalg.norm(probe):
        a, b = (np.maximum(0, np.diff(envelope(v))) for v in (x, y))
        # Playback starts within a second. Later peaks are other bars of a loop.
        score = signal.correlate(a, b, "full")[len(b) - 1 :][:100]
        lag = int(np.argmax(score)) * 240
    cut = x[lag : lag + len(y)]
    return np.pad(cut, (0, len(y) - len(cut))), lag


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Musical output directory")
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--chrome", default="google-chrome")
    parser.add_argument("--section", type=float, default=40, help="Seconds per job")
    args = parser.parse_args()
    if not shutil.which(args.chrome):
        parser.error(f"{args.chrome} not found")
    sr, y = wavfile.read(args.folder / "preview.wav")
    y = y.mean(1) / 32768
    code = (args.folder / "ready.js").read_text(encoding="utf8").rstrip()
    bpm = json.loads((args.folder / "score.json").read_text())["bpm"]
    bar = sr * 240 / bpm
    step = max(1, round(args.section * sr / bar))
    bars = range(0, int(np.ceil(len(y) / bar - 1e-6)), step)

    def job(first):
        target = y[round(first * bar) : round((first + step) * bar)]
        raw, errors = record(
            f"{code}.early({first})", args.engine, len(target) / sr + WAIT, args.chrome
        )
        if errors or not len(raw):
            return np.zeros(1), 0, errors
        x = signal.resample_poly(raw, sr, 48000)
        return (*align(x, target, sr), errors)

    with ThreadPoolExecutor(3) as pool:
        parts = list(pool.map(job, bars))
    errors = [e for p in parts for e in p[2]]
    x = np.concatenate([p[0] for p in parts])
    if errors or not np.any(x):
        raise SystemExit(f"Strudel errors: {errors or 'silence'}")
    wavfile.write(args.folder / "browser.wav", sr, x.astype("f"))
    a, b = (np.maximum(0, np.diff(envelope(v))) for v in (x, y))
    report = {
        "start": [round(p[1] / sr, 3) for p in parts],
        "peak": round(float(abs(x).max()), 3),
        "rms_db_vs_preview": round(20 * np.log10(x.std() / y.std()), 2),
        "onset_correlation": round(float(np.corrcoef(a, b)[0, 1]), 3),
    }
    for name, lo, hi in [("low", 20, 150), ("mid", 150, 2000), ("high", 2000, 11900)]:
        sos = signal.butter(4, (lo, hi), "bandpass", fs=sr, output="sos")
        u, v = (signal.sosfilt(sos, w).std() for w in (x, y))
        report[name + "_db_vs_preview"] = round(20 * np.log10(u / v), 2)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
