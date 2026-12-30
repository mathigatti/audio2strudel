"""Approximate Hidden at 100 BPM with tracked partials and filtered noise."""
import numpy as np
import subprocess
from scipy.signal import find_peaks

sr = 24000
hop = 3600
raw = subprocess.check_output(['ffmpeg','-v','error','-i','original.mp3','-ar',str(sr),'-ac','1','-f','f32le','-'])
x = np.frombuffer(raw,'<f4')
bars = int(np.ceil(len(x)/(16*hop)))
frames = np.pad(x,(0,bars*16*hop-len(x))).reshape(-1,hop)
bins = np.fft.rfftfreq(8192,1/sr)
voices = [(32,125,1),(125,370,2),(370,950,2),(950,3400,2)]
layers = [[] for _ in range(9)]
for frame in frames:
    mag = abs(np.fft.rfft(frame*np.hanning(hop),8192))*4/hop
    peaks = find_peaks(mag,distance=6)[0]
    i = 0
    for lo,hi,count in voices:
        band = peaks[(bins[peaks]>=lo)&(bins[peaks]<hi)]
        selected = sorted(sorted(band,key=lambda k:-mag[k])[:count])
        for j in range(count):
            if j<len(selected):
                k = selected[j]
                f = np.average(bins[k-1:k+2],weights=mag[k-1:k+2])
                layers[i].append((round(f,1),round(mag[k]*1.65,3)))
            else:
                layers[i].append((lo,0))
            i+=1
    for lo,hi in [(1100,4700),(4700,11000)]:
        energy = np.linalg.norm(mag[(bins>=lo)&(bins<hi)])
        layers[i].append((lo,round(energy*.92,3)))
        i+=1

def pattern(values):
    return 'mini(`<'+ '\n'.join('['+' '.join(map(str,values[k:k+16]))+']' for k in range(0,len(values),16))+'>`)'

with open('synth.strudel','w') as out:
    print('// Hidden by Alex-Productions. Spectral arrangement, CC BY 3.0. See README.\nsetcpm(100/4)\nstack(',file=out)
    for i,layer in enumerate(layers):
        pitches,levels = zip(*layer)
        print('  gain('+pattern(levels)+')', file=out)
        if i<7:
            print('    .freq('+pattern(pitches)+').s("sine")', file=out)
            print('    .attack(.008).decay(.14).sustain(.73).release(.022).room(.07),',file=out)
        else:
            print(f'    .s("white").hpf({pitches[0]}).lpf({[4700,11000][i-7]})',file=out)
            print('    .attack(.002).decay(.12).sustain(.16).release(.012),',file=out)
    print(')',file=out)
