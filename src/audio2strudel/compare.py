"""Build a portable, synced listening test. Only fixed labels and base64 enter HTML."""

import base64
import json
import subprocess


def compare(source, versions, output):
    tracks = {}
    for label, path in [("Original", source), *versions]:
        data = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                path,
                "-vn",
                "-ac",
                "2",
                "-af",
                "loudnorm=I=-16:TP=-1.5:LRA=9",
                "-ar",
                "24000",
                "-b:a",
                "160k",
                "-f",
                "mp3",
                "-",
            ]
        )
        tracks[label] = base64.b64encode(data).decode()
    (output / "compare.html").write_text(
        PAGE.replace("__TRACKS__", json.dumps(tracks)), encoding="utf8"
    )


PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>audio2strudel · Listening test</title>
<style>
body{margin:12vh auto;padding:0 5vw;max-width:740px;background:#101519;color:#eef4f5;font:17px system-ui}
small,output{font:14px monospace;color:#a7babc}h1{font-size:clamp(32px,6vw,60px);letter-spacing:-.055em}
button{border:1px solid #668082;background:transparent;color:inherit;border-radius:12px;font:inherit;padding:14px;margin:4px;cursor:pointer}
button[aria-pressed=true]{background:#9bffcb;color:#102020}input{width:100%;margin:36px 0;accent-color:#9bffcb}
</style>
<small>AUDIO2STRUDEL / LISTENING TEST</small><h1>Compare versions</h1>
<div id="choices"></div><input aria-label="Position" type="range" min="0" max="1" step=".01" value="0">
<button id="play" disabled>Play</button> <output>Loading…</output>
<p><small>Number keys switch tracks at the same position. Space plays or pauses. Offline previews normalized for comparison.</small></p>
<script>
const tracks=__TRACKS__;
const ctx=new AudioContext({sampleRate:24000}), seek=document.querySelector('input'),
  play=document.querySelector('#play'), clock=document.querySelector('output');
let buffers=[], nodes=[], pos=0, start=0, duration=0;
const gains=Object.keys(tracks).map((label,i)=>{
  const button=document.createElement('button'), gain=ctx.createGain();
  gain.gain.value=0;gain.connect(ctx.destination);
  button.textContent=(i+1)+' · '+label;button.onclick=()=>select(i);
  document.querySelector('#choices').append(button);
  return {button,gain};
});
function select(i){
  if(!gains[i])return;
  gains.forEach(({gain,button},j)=>{
    gain.gain.setTargetAtTime(i===j?1:0,ctx.currentTime,.006);
    button.setAttribute('aria-pressed',i===j);
  });
}
const now=()=>nodes.length?Math.min(duration,pos+Math.max(0,ctx.currentTime-start)):pos;
function stop(){pos=now();nodes.forEach(n=>n.stop());nodes=[];play.textContent='Play'}
function run(){
  ctx.resume();if(pos>=duration)pos=0;start=ctx.currentTime+.04;
  nodes=buffers.map((buffer,i)=>{
    const n=ctx.createBufferSource();n.buffer=buffer;n.connect(gains[i].gain);n.start(start,pos);return n;
  });play.textContent='Pause';
}
play.onclick=()=>nodes.length?stop():run();
seek.oninput=()=>{const active=nodes.length;stop();pos=+seek.value;if(active)run()};
document.onkeydown=e=>{
  if(e.repeat)return;
  if(e.code==='Space'){e.preventDefault();play.click()}
  else if(/^[1-4]$/.test(e.key))select(+e.key-1);
};
const stamp=t=>Math.floor(t/60)+':'+String(Math.floor(t%60)).padStart(2,'0');
select(0);
Promise.all(Object.values(tracks).map(data=>ctx.decodeAudioData(Uint8Array.from(atob(data),c=>c.charCodeAt(0)).buffer))).then(result=>{
  buffers=result;duration=Math.min(...buffers.map(b=>b.duration));seek.max=duration;play.disabled=false;
  setInterval(()=>{const t=now();if(nodes.length&&t>=duration)stop();seek.value=t;clock.textContent=stamp(t)+' / '+stamp(duration)},60);
}).catch(()=>clock.textContent='Audio decoding failed. Try another browser.');
</script></html>"""
