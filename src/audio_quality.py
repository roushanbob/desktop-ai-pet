"""Local 16 kHz capture, 24 kHz rendering and playback-reference echo control."""
import logging
import threading
import numpy as np
from scipy import signal

log = logging.getLogger(__name__)
MODES = ("Auto", "Quiet Room", "Noisy Room", "Headphones", "Low CPU")
EQ = ("Clear", "Natural", "Warm")

def devices():
    import sounddevice as sd
    return [(i, f"{d['name']} • {sd.query_hostapis(d['hostapi'])['name']}")
            for i,d in enumerate(sd.query_devices()) if d['max_input_channels']]

def microphone(settings):
    name = getattr(settings,"mic_name","")
    if not name:
        return None
    for index, label in devices():
        if name==label:
            return index
    raise RuntimeError("Selected microphone disconnected. Choose another in Audio Quality.")

def rms(x):
    return float(np.sqrt(np.mean(x*x))) if len(x) else 0.

def pcm(x):
    return np.clip(np.rint(x),-32000,32000).astype("<i2").tobytes()

def samples(data):
    return np.frombuffer(data,dtype="<i2").astype(np.float32)

class Echo:
    """Align recent speaker output by normalized correlation, then subtract its fitted direct path."""
    def __init__(self):
        self.ref=np.empty(0,np.float32)
        self.lock=threading.Lock()

    def feed(self,data):
        x=signal.resample_poly(samples(data),2,3)
        with self.lock:
            self.ref=np.concatenate((self.ref,x))[-11200:]

    def remove(self,x):
        with self.lock:
            ref=self.ref
        n=len(x)
        if len(ref)<n or not n or rms(x)<10:
            return x
        dot=signal.correlate(ref,x,mode="valid",method="fft")
        sums=np.concatenate(([0],np.cumsum(ref*ref,dtype=np.float64)))
        power=np.maximum(sums[n:]-sums[:-n],1)
        corr=dot/np.sqrt(power*max(1.,float(x@x)))
        idx=int(np.argmax(np.abs(corr)))
        if abs(corr[idx])<.42 or power[idx]<n*100:
            return x
        return x-ref[idx:idx+n]*float(np.clip(dot[idx]/power[idx],-2,2))

def end_pause(seconds, noisy=False, command=False):
    """Allow natural pauses and shorten the wait near the recording cap."""
    if command:
        return 1.25 if seconds < 5 else 1.05
    return (0.85 if noisy else 0.75) if seconds < 7 else 0.55


class Cleaner:
    """One instance per stream. Silero probability controls gain and noise estimation."""
    def __init__(self,settings,echo=None):
        self.mode=getattr(settings,"audio_mode","Auto")
        self.echo=echo if self.mode not in ("Headphones","Low CPU") else None
        self.sensitivity=np.clip(getattr(settings,"mic_sensitivity",100),50,180)/100
        self.noise=float(np.clip(getattr(settings,"mic_floor",55),8,2000))
        self.gain=1.
        self.prob=0.
        self.history=np.zeros(7680,np.float32)
        self.sos=signal.butter(2,125 if self.mode=="Noisy Room" else 85,
                               btype="highpass",fs=16000,output="sos")
        self.state=np.zeros((len(self.sos),2))
        self.spectrum=None
        self.ambient=[]
        self.detector=None
        self.active=False
        self.raw_level=0.
        self.hang=0
        self.onset=0
        if self.mode!="Low CPU":
            try:
                from faster_whisper.vad import get_vad_model
                self.detector=get_vad_model()
            except Exception as exc:
                log.warning("Neural VAD unavailable, using energy detection: %s",exc)

    def process(self,data):
        x=samples(data)
        if not len(x):
            return b""
        if self.echo:
            x=self.echo.remove(x)
        x,self.state=signal.sosfilt(self.sos,x,zi=self.state)
        level=rms(x)
        self.raw_level=level
        ratio={"Noisy Room":2.8,"Quiet Room":1.45,"Headphones":1.5}.get(self.mode,2.)
        threshold=max(65,self.noise*ratio)/self.sensitivity
        self.prob=0.
        if self.detector is not None:
            self.history=np.concatenate((self.history,x.astype(np.float32)))[-7680:]
            try:
                probs=self.detector(self.history/32768.)
                self.prob=float(np.max(probs[-2:]))
            except Exception as exc:
                self.detector=None
                log.warning("Switching to energy detection: %s",exc)
        speech=self.prob>=(.42 if self.mode=="Noisy Room" else .24)/self.sensitivity
        if self.detector is None:
            speech=level>threshold
        # Reject isolated impacts while retaining the start in capture pre-roll.
        self.onset = min(3,self.onset+1) if speech else 0
        if self.hang==0 and (self.detector is None or self.mode=="Noisy Room"):
            speech = self.onset>=2
        if speech:
            self.hang=3
        else:
            self.hang=max(0,self.hang-1)
        self.active=speech or self.hang>0
        if not self.active:
            # Track steady ambient level slowly. Never learn a loud burst as the floor.
            if self.mode in ("Auto","Noisy Room"):
                # A rolling median ignores occasional clicks and typing impacts.
                if not self.onset:
                    self.ambient.append(level)
                    self.ambient = self.ambient[-15:]
                if len(self.ambient)>=5:
                    typical = float(np.median(self.ambient))
                    rate = .14 if typical > self.noise else .06
                    self.noise += rate*(min(typical,self.noise*2+35)-self.noise)
            else:
                self.noise=.93*self.noise+.07*min(level,self.noise*2+35)
        if self.mode not in ("Quiet Room","Low CPU","Headphones"):
            fft=np.fft.rfft(x)
            mag=np.abs(fft)
            if self.spectrum is None or len(self.spectrum)!=len(mag):
                self.spectrum=np.full_like(mag,self.noise*np.sqrt(len(x))*.45)
            if not self.active and not self.onset and level<threshold*2:
                self.spectrum=.9*self.spectrum+.1*mag
            strength=1.35 if self.mode=="Noisy Room" else .85
            mask=np.clip(1-strength*self.spectrum/(mag+1),.22,1)
            x=np.fft.irfft(fft*mask,n=len(x))
        if self.active:
            target=np.clip(2800/max(level,1),.35,5)*self.sensitivity
        elif level>threshold:
            target=.7 if self.mode!="Noisy Room" else .45
        else:
            target=.12 if self.mode!="Quiet Room" else .35
        # Smooth gain changes. Clamp loud peaks even on the first frame.
        new=self.gain+(.65 if target<self.gain else .32)*(target-self.gain)
        x*=np.linspace(self.gain,new,len(x))
        self.gain=new
        return pcm(x*min(1.,29200/max(1.,float(np.max(np.abs(x))))))

class Speaker:
    def __init__(self,settings):
        eq=getattr(settings,"speaker_eq","Clear")
        self.weight={"Warm":-.23,"Natural":0.}.get(eq,.35)
        self.sos=signal.butter(2,[1300,4300],btype="bandpass",fs=24000,output="sos")
        self.state=np.zeros((len(self.sos),2))
        self.volume=float(np.clip(getattr(settings,"voice_volume",100),10,150))/100
        self.limiter=1.

    def process(self,data):
        x=samples(data)
        if not len(x):
            return b""
        band,self.state=signal.sosfilt(self.sos,x,zi=self.state)
        y=(x+self.weight*band)*self.volume
        before = self.limiter
        ceiling = 29600/max(1.,float(np.max(np.abs(y))))
        self.limiter = min(1., before+.035*len(y)/1200, ceiling)
        # Immediate peak protection with a smooth, time-based release.
        return pcm(y*np.linspace(min(before,ceiling),self.limiter,len(y)))

class Tempo:
    """Pitch-preserving playback speed. Flush the filter after a pause."""
    def __init__(self,settings):
        self.speed=int(np.clip(getattr(settings,"voice_speed",100),80,125))
        self.graph=None
        self.initial = bytearray()

    def push(self,data=b""):
        if self.speed == 100:
            return data
        # Keep the first packet(s) until atempo emits audio. Very short
        # utterances can disappear completely when the graph is flushed.
        if self.initial is not None:
            self.initial.extend(data)
        try:
            result = self._stretch(data)
        except Exception:
            log.warning("Tempo filter unavailable, using normal speed", exc_info=True)
            self.graph = None
            self.speed = 100
            result = bytes(self.initial) if self.initial is not None else data
            self.initial = None
            return result
        if not data:
            if self.initial and len(result) < len(self.initial)*.55:
                result = bytes(self.initial)
            self.initial = bytearray()
        elif result:
            self.initial = None
        return result

    def _stretch(self,data):
        if self.speed==100 or (not data and self.graph is None):
            return data
        import av
        if self.graph is None:
            graph=av.filter.Graph()
            source=graph.add_abuffer(sample_rate=24000,format="s16",layout="mono",time_base="1/24000")
            tempo=graph.add("atempo",str(self.speed/100))
            source.link_to(tempo)
            tempo.link_to(graph.add("abuffersink"))
            graph.configure()
            self.graph=graph
        if data:
            frame=av.AudioFrame.from_ndarray(np.frombuffer(data,"<i2").reshape(1,-1),format="s16",layout="mono")
            frame.sample_rate=24000
            self.graph.push(frame)
        else:
            self.graph.push(None)
        parts=[]
        while True:
            try:
                parts.append(self.graph.pull().to_ndarray().tobytes())
            except (BlockingIOError,EOFError):
                break
        if not data:
            self.graph=None
        return b"".join(parts)

def decode(path):
    import av
    with av.open(path if hasattr(path,"read") else str(path)) as media:
        converter=av.AudioResampler(format="s16",layout="mono",rate=24000)
        parts=[f.to_ndarray().tobytes() for frame in media.decode(audio=0) for f in converter.resample(frame)]
        parts.extend(f.to_ndarray().tobytes() for f in converter.resample(None))
        return b"".join(parts)


def calibrate(frames):
    values=[rms(samples(frame)) for frame in frames]
    return int(np.clip(np.median(values),8,2000))
