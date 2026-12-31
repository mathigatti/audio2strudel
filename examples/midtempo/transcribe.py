"""Hidden at 100 BPM. Track tonal peaks and estimate the remaining noise floor."""
import json
import subprocess

import numpy as np
from scipy.signal import find_peaks

sr, hop, bars = 24000, 900, 85
raw = subprocess.check_output(['ffmpeg','-v','error','-i','original.mp3','-ar',str(sr),'-ac','1','-f','f32le','-'])
x = np.frombuffer(raw,'<f4')
x = np.pad(x,(2400,bars*64*hop-len(x)+2400))
events = [[] for _ in range(bars*64)]

# Long windows resolve adjacent bass harmonics. Short windows follow attacks.
def spectrum(center, length):
    frame = x[center-length//2:center+length//2]
    return abs(np.fft.rfft(frame*np.hanning(length),8192))*4/length

hz = np.fft.rfftfreq(8192,1/sr)
tracks = []
for i, frame in enumerate(events):
    center = 2400+i*hop+hop//2
    short = spectrum(center,1200)
    if i%2 == 0:
        low = spectrum(center+hop//2,3840)
        mid = spectrum(center+hop//2,2200)
        active = []
        for lo,hi,count,mag in [(28,130,3,low),(130,370,4,low),(370,900,4,mid),
                                (900,1900,3,mid),(1900,4800,3,mid)]:
            peaks = find_peaks(mag,distance=6,height=.005)[0]
            peaks = peaks[(hz[peaks]>=lo)&(hz[peaks]<hi)]
            peaks = sorted(peaks,key=lambda k:-mag[k])[:count]
            if not peaks:
                continue
            # Scale dominant peaks towards the energy of their entire band.
            power = np.linalg.norm(mag[(hz>=lo)&(hz<hi)]) / np.sqrt(1.5*8192/(3840 if mag is low else 2200))
            adjust = np.clip(power/np.linalg.norm(mag[peaks]),.76,1.35)
            for k in peaks:
                a,b,c = np.log(mag[k-1:k+2]+1e-9)
                f = (k+.5*(a-c)/(a-2*b+c))*sr/8192
                v = mag[k]*adjust
                if v<.006:
                    continue
                # Continue stable peaks instead of retriggering the oscillator.
                match = next((p for p in tracks if abs(p[0]-f)<max(1.8,.012*f)
                              and .68<v/p[1]<1.48 and p[2]<32),None)
                if match is not None:
                    tracks.remove(match)
                    old = match[2]
                    match[0] = round((old*match[0]+2*f)/(old+2),1)
                    match[1] = round((old*match[1]+2*v)/(old+2),4)
                    match[2] += 2
                else:
                    match = [round(f,1),round(v,4),2]
                    frame.append(match)
                active.append(match)
        tracks = active
    # Median spectral density rejects narrow harmonic peaks.
    for j,(lo,hi) in enumerate([(450,1200),(1200,2800),(2800,5700),(5700,11000)]):
        band = short[(hz>=lo)&(hz<hi)]
        gain = np.median(band)*np.sqrt(len(band)/10.24)*np.sqrt(18000/(hi-lo))
        if j >= 2:
            gain = np.linalg.norm(band) * np.sqrt(18000/(10.24*(hi-lo))) * (1.33 if j==3 else .95)
        if gain>.0015:
            frame.append([-j,round(gain*.8,4),1])

with open('synth.strudel','w') as out:
    print("""// Hidden by Alex-Productions · CC BY 3.0 · spectral adaptation
setcpm(100/4)
const bassLevel = 1
const leadLevel = 1
const textureLevel = 1.12
const ambience = 1
const width = 1
const bands = [[450,1200],[1200,2800],[2800,5700],[5700,11000]]
const voice = ([hz,level,ticks]) => {
  if (hz <= 0) {
    const [lo,hi] = bands[-hz]
    // Independent filtered noise on each side keeps the upper bands diffuse.
    const spread = lo < 1200 ? .32 : .44
    return stack(...[-1,1].map(side => pure({
      s:'white',hcutoff:lo,cutoff:hi,gain:level*textureLevel*.707,
      attack:.002,decay:.036,sustain:.64,release:.013,
      room:.23*ambience,pan:.5+side*spread*width
    })))
  }
  const bass = hz < 130
  const spread = hz < 350 ? .28 : hz < 900 ? .43 : .485
  const position = Math.tanh(2*Math.sin(hz*.038))
  const body = hz < 350 ? 1.02 : 1.11
  return pure({s:'sine',freq:hz,gain:level*(bass ? bassLevel : leadLevel*body),
    clip:ticks,attack:bass ? .009 : .005,decay:.068,sustain:.95,
    release:bass ? .014 : .032,
    room:ambience*(bass ? 0 : hz < 350 ? .14 : .31),
    pan:bass ? .5 : .5+spread*position*width})
}
// Each bar contains 64 time slots. Events are [Hz or noise band, gain, length].
const score = [""",file=out)
    for i in range(0,len(events),64):
        print('  // Bar',i//64+1,file=out)
        for j in range(i,i+64):
            print('  '+json.dumps(events[j],separators=(',',':'))+',',file=out)
    print("""]
slowcat(...Array.from({length:85},(_,bar) =>
  run(64).fmap(i => {
    const notes = score[bar*64+Number(i)]
    return notes.length ? stack(...notes.map(voice)) : silence
  }).outerJoin()
))""",file=out)
