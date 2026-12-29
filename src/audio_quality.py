"""Local 16 kHz capture, 24 kHz rendering and playback-reference echo control."""
import logging
import threading
from src.voice_dsp import SpeechDetector, WebRtc, RenderReference

log = logging.getLogger(__name__)
MODES = ("Auto", "Quiet Room", "Noisy Room", "Headphones", "Low CPU")
EQ = ("Clear", "Natural", "Warm")

def devices():
    import sounddevice as sd
    return [(i, f"{d['name']} • {sd.query_hostapis(d['hostapi'])['name']}")
            for i,d in enumerate(sd.query_devices()) if d['max_input_channels']]

def input_choices():
    """Disambiguate identical labels without guessing which device was meant."""
    from collections import Counter
    items = devices()
    counts = Counter(label for _, label in items)
    return [(idx, label if counts[label] == 1 else f"{label} [input #{idx}]")
            for idx, label in items]


def microphone(settings):
    name = getattr(settings,"mic_name","")
    if not name:
        return None
    for index, label in input_choices():
        if name==label:
            return index
    raise RuntimeError("Selected microphone disconnected. Choose another in Audio Quality.")

def rms(x):
    import numpy as np
    return float(np.sqrt(np.mean(x*x))) if len(x) else 0.

def pcm(x):
    import numpy as np
    return np.clip(np.rint(x),-32000,32000).astype("<i2").tobytes()

def samples(data):
    import numpy as np
    return np.frombuffer(data,dtype="<i2").astype(np.float32)

class Echo:
    """Align recent speaker output by normalized correlation, then subtract its fitted direct path."""
    def __init__(self):
        import numpy as np
        self.ref=np.empty(0,np.float32)
        self.lock=threading.Lock()

    def feed(self,data):
        import numpy as np
        from scipy import signal
        x=signal.resample_poly(samples(data),2,3)
        with self.lock:
            self.ref=np.concatenate((self.ref,x))[-11200:]

    def remove(self,x):
        import numpy as np
        from scipy import signal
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
        import numpy as np
        from scipy import signal
        self.mode=getattr(settings,"audio_mode","Auto")
        self.echo=echo if self.mode not in ("Headphones","Low CPU") else None
        self.sensitivity=np.clip(getattr(settings,"mic_sensitivity",135),50,220)/100
        self.noise=float(np.clip(getattr(settings,"mic_floor",25),8,2000))
        self.gain=1.
        self.prob=0.
        self.apm=None
        self.sos=signal.butter(2,125 if self.mode=="Noisy Room" else 85,
                               btype="highpass",fs=16000,output="sos")
        self.state=np.zeros((len(self.sos),2))
        self.spectrum=None
        self.prev_mask=None
        self.ambient=[]
        self.detector=None
        self.detector_updated=True
        self.active=False
        self.raw_level=0.
        self.soft_speech=False
        self.hang=0
        self.onset=0
        # Noisy Room asks for more certainty. Low CPU has its own energy check.
        if self.mode != "Low CPU":
            try:
                self.detector = SpeechDetector()
            except Exception as exc:
                log.warning("Silero unavailable, using energy detection: %s", exc)
            try:
                ref = self.echo if isinstance(self.echo, RenderReference) else None
                self.apm = WebRtc(ref)
            except Exception as exc:
                log.warning("WebRTC unavailable, using built-in filtering: %s", exc)

    @property
    def description(self):
        vad = "Silero VAD" if self.detector else "Energy VAD"
        dsp = "WebRTC" if self.apm else "Basic filters"
        if self.apm and self.apm.reference is not None:
            dsp += " + AEC"
        warning = " (fallback)" if self.mode != "Low CPU" and not (self.detector and self.apm) else ""
        return f"{dsp} • {vad}{warning}"

    def process(self, data):
        import numpy as np
        from scipy import signal
        if not data:
            return b""
        if self.apm is not None:
            try:
                data = self.apm.process(data)
            except Exception as exc:
                log.warning("WebRTC error, switching to basic filters: %s", exc)
                self.apm = None
        x = samples(data)
        if isinstance(self.echo, Echo):
            x = self.echo.remove(x)
        if self.apm is None:
            x,self.state=signal.sosfilt(self.sos,x,zi=self.state)
        level=rms(x)
        self.raw_level=level
        ratio={"Noisy Room":2.4,"Quiet Room":1.15,"Headphones":1.2,"Auto":1.35}.get(self.mode,1.35)
        threshold=max(28,self.noise*ratio)/self.sensitivity
        self.prob=0.
        self.detector_updated=True
        if self.detector is not None:
            try:
                self.prob=float(self.detector(x))
                self.detector_updated=bool(getattr(self.detector,"updated",True))
            except Exception as exc:
                self.detector=None
                self.detector_updated=True
                log.warning("Switching to energy detection: %s",exc)
        # Keep Silero thresholds resilient to noise; sensitivity trims gently without
        # pushing thresholds into constant room hiss.
        sens_for_vad=max(0.7,min(1.5,float(self.sensitivity)))
        vad_threshold=(.50 if self.mode=="Noisy Room" else .28)/sens_for_vad
        speech=bool(self.prob>=vad_threshold)
        # Allow soft/whispered speech outside Noisy Room only above a sane energy floor.
        quiet_energy=(
            self.mode not in ("Low CPU","Noisy Room")
            and level>=max(45.,threshold*.70)
            and self.prob>=.08
        )
        low_energy_speech=False
        if self.detector is not None and self.mode!="Low CPU":
            low_energy_speech=bool(quiet_energy and not speech)
            speech=speech or low_energy_speech
        if self.detector is None:
            speech=bool(level>threshold)
            if self.mode=="Low CPU":
                fft=np.fft.rfft(x)
                mag=np.abs(fft)
                if len(mag)>2:
                    dominant=int(np.argmax(mag))
                    dominant_hz=dominant*16000/max(2,len(x))
                    concentration=float(mag[dominant]/max(1.,np.sum(mag)))
                    # Reject steady narrowband fan/mains hum without dropping human vowels.
                    if 50 <= dominant_hz <= 125 and concentration>.80 and level<max(400.,threshold*3.0):
                        speech=False
        # Reject isolated clicks while preserving clear speech onset quickly.
        if speech:
            if self.detector is None or self.detector_updated or self.onset > 0:
                self.onset = min(3200,self.onset+len(x))
        else:
            self.onset = 0
        if self.hang==0:
            if low_energy_speech:
                speech = self.onset >= 1280
            elif self.detector is None or self.mode=="Noisy Room":
                speech = self.onset >= 640
            elif self.prob < vad_threshold * 1.5:
                speech = self.onset >= 640
        self.soft_speech = bool(speech and self.detector is not None and self.prob >= .08)
        if speech:
            self.hang=1920
        else:
            self.hang=max(0,self.hang-len(x))
        self.active=bool(speech or self.hang>0)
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
        if self.apm is not None:
            # WebRTC APM already runs AGC. Apply only a gentle trim and smooth attack/release
            # so noise bursts never jump +26 dB and confirmed silence drops cleanly.
            quiet = not self.active and not self.onset and (
                self.detector is not None or level < max(28, self.noise * ratio)
            )
            idle_gain = {"Noisy Room": .08, "Quiet Room": .18}.get(self.mode, .14)
            user_trim = float(np.clip(self.sensitivity, 0.6, 1.5))
            soft_boost = float(np.clip(1100 / max(level, 1.), 1.0, 1.45)) if (self.active and 20 < level < 900) else 1.0
            active_target = min(1.8, user_trim * soft_boost)
            # While Silero is waiting for its first 32 ms window on a rising sound,
            # hold previous gain instead of crushing the first syllable down to idle_gain.
            if quiet and not self.detector_updated and level >= max(45., threshold * .70):
                target = max(self.gain, 0.85)
            else:
                target = idle_gain if quiet else active_target
            alpha = .35 if target > self.gain else .30
            new = self.gain + alpha * (target - self.gain)
            x *= np.linspace(self.gain, new, len(x))
            self.gain = float(new)
            return pcm(x * min(1., 29200/max(1., float(np.max(np.abs(x))))))
        if self.mode not in ("Quiet Room","Low CPU","Headphones"):
            window=np.hanning(len(x))
            fft=np.fft.rfft(x*window)
            mag=np.abs(fft)
            if self.spectrum is None or len(self.spectrum)!=len(mag):
                self.spectrum=np.full_like(mag,self.noise*np.sqrt(len(x))*.45)
            if not self.active and not self.onset and level<threshold*2:
                self.spectrum=.9*self.spectrum+.1*mag
            strength=1.15 if self.mode=="Noisy Room" else .65
            raw_mask=np.clip(1-strength*self.spectrum/(mag+1),.45,1)
            if self.prev_mask is None or len(self.prev_mask)!=len(raw_mask):
                mask=raw_mask
            else:
                mask=.6*self.prev_mask+.4*raw_mask
            self.prev_mask=mask
            x=np.fft.irfft(np.fft.rfft(x)*mask,n=len(x))
        if self.active:
            target=np.clip(3200/max(level,1),.40,6.5)*self.sensitivity
        elif level>threshold:
            target=.15 if self.mode=="Low CPU" else (.85 if self.mode!="Noisy Room" else .55)
        else:
            target=.15 if self.mode!="Noisy Room" else .10
        # Smooth gain changes. Clamp loud peaks even on the first frame.
        new=self.gain+(.65 if target<self.gain else .38)*(target-self.gain)
        x*=np.linspace(self.gain,new,len(x))
        self.gain=new
        return pcm(x*min(1.,29200/max(1.,float(np.max(np.abs(x))))))

class Speaker:
    def __init__(self,settings):
        import numpy as np
        from scipy import signal
        eq=getattr(settings,"speaker_eq","Clear")
        self.weight={"Warm":-.23,"Natural":0.}.get(eq,.35)
        self.sos=signal.butter(2,[1300,4300],btype="bandpass",fs=24000,output="sos")
        self.state=np.zeros((len(self.sos),2))
        self.volume=float(np.clip(getattr(settings,"voice_volume",100),10,150))/100
        self.limiter=1.

    def process(self,data):
        import numpy as np
        from scipy import signal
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
        import numpy as np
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
        import numpy as np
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
    import numpy as np
    values=[rms(samples(frame)) for frame in frames]
    return int(np.clip(np.median(values),8,2000))
