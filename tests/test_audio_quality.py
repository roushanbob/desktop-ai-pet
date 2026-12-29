import io
import wave
from types import SimpleNamespace
import numpy as np
import pytest
from src import audio_quality as aq
from src.config import AppSettings,load_settings,save_settings

def tone(hz,level=1000,n=800,rate=16000):
    return aq.pcm(level*np.sin(2*np.pi*hz*np.arange(n)/rate))



@pytest.mark.parametrize("mode",aq.MODES)
def test_fan_and_silence(mode):
    processor=aq.Cleaner(AppSettings(audio_mode=mode))
    if mode!="Low CPU":
        assert processor.detector is not None
    assert processor.process(bytes(1600))==bytes(1600)
    fan=tone(100,80)
    for _ in range(30):
        out=processor.process(fan)
    assert len(out)==len(fan)
    assert aq.rms(aq.samples(out))<aq.rms(aq.samples(fan))*.4
    assert not processor.active

def test_calibration_outliers():
    assert 50<aq.calibrate([tone(100,80)]*34+[tone(250,9000)]*6)<65
    assert aq.calibrate([bytes(1600)])==8

def test_echo_and_unrelated_near_end():
    rng=np.random.default_rng(90)
    echo=aq.Echo()
    echo.feed(aq.pcm(rng.normal(0,2400,12000)))
    leak=echo.ref[-1300:-500]*.4
    user=rng.normal(0,230,800).astype(np.float32)
    result=echo.remove(leak+user)
    assert aq.rms(result-user)<.12*aq.rms(leak)
    np.testing.assert_allclose(echo.remove(user),user)
    assert aq.Cleaner(AppSettings(audio_mode="Headphones"),echo).echo is None

def test_gain_tracks_speech_without_overflow():
    cleaner=aq.Cleaner(AppSettings(audio_mode="Low CPU"))
    quiet=tone(500,340)
    for _ in range(10):
        raised=cleaner.process(quiet)
    assert aq.rms(aq.samples(raised))>2*aq.rms(aq.samples(quiet))
    assert max(abs(aq.samples(cleaner.process(tone(500,31500)))))<=29200

def test_quiet_sustained_speech_is_not_missed(monkeypatch):
    # Control the input to the gain stage rather than counting nonempty bytes.
    monkeypatch.setattr(aq, "WebRtc", lambda *_: SimpleNamespace(process=lambda data:data))
    cleaner=aq.Cleaner(AppSettings(audio_mode="Auto"))
    cleaner.detector=lambda x: .10
    cleaner.noise=45
    quiet=tone(500,90,n=320)
    active=[]
    for _ in range(15):
        out=cleaner.process(quiet)
        active.append(cleaner.active)
    assert sum(active)>=10
    assert aq.rms(aq.samples(out)) > aq.rms(aq.samples(quiet))


def test_quiet_energy_click_does_not_start_recording():
    cleaner=aq.Cleaner(AppSettings(audio_mode="Auto"))
    cleaner.detector=lambda x: .10
    cleaner.noise=45
    click=tone(500,90,n=320)
    cleaner.process(click)
    cleaner.process(click)
    assert not cleaner.active

@pytest.mark.parametrize("eq",aq.EQ)
def test_speaker(eq):
    voice=aq.Speaker(AppSettings(speaker_eq=eq,voice_volume=150))
    block=tone(2400,31500,1200,24000)
    assert max(abs(aq.samples(voice.process(block))))<=29600

@pytest.mark.parametrize("speed",[80,100,125])
def test_pitch_preserving(speed):
    voice=aq.Tempo(AppSettings(voice_speed=speed))
    block=tone(440,2000,48000,24000)
    x=aq.samples(b"".join(voice.push(block[i:i+2400]) for i in range(0,len(block),2400))+voice.push())
    assert abs(len(x)/48000-100/speed)<.045
    freq=np.argmax(abs(np.fft.rfft(x)))*24000/len(x)
    assert abs(freq-440)<4

def test_wav_decoder_and_device_selection(monkeypatch):
    out=io.BytesIO()
    with wave.open(out,"wb") as wav:
        wav.setparams((1,2,16000,0,"NONE",""))
        wav.writeframes(tone(175,n=16000))
    out.seek(0)
    assert len(aq.decode(out))==48000
    monkeypatch.setattr(aq,"devices",lambda:[(5,"Mic 1"),(9,"Mic 2")])
    assert aq.microphone(AppSettings(mic_name="Mic 2"))==9
    assert aq.microphone(AppSettings()) is None
    with pytest.raises(RuntimeError):
        aq.microphone(AppSettings(mic_name="Missing"))

def test_settings(tmp_path):
    s=AppSettings(audio_mode="Quiet Room",mic_name="USB",mic_floor=87,
        mic_sensitivity=120,speaker_eq="Warm",voice_speed=85,voice_volume=75)
    save_settings(s,custom_dir=tmp_path)
    saved=load_settings(custom_dir=tmp_path)
    for k in ("audio_mode","mic_name","mic_floor","mic_sensitivity","speaker_eq","voice_speed","voice_volume"):
        assert getattr(saved,k)==getattr(s,k)

@pytest.mark.skip(reason="Legacy fallback voice backend removed in v4.0.0")
def test_fallback_audio_device(monkeypatch):
    import sounddevice as sd
    from src.voice_fallback import FallbackVoiceManager
    written=[]
    class Output:
        def __init__(self,**kwargs):
            assert kwargs["samplerate"]==24000
        def __enter__(self):
            return self
        def __exit__(self,*args):
            pass
        def write(self,b):
            written.append(b)
    monkeypatch.setattr(sd,"RawOutputStream",Output)
    monkeypatch.setattr(aq,"decode",lambda _:tone(880,28000,24000,24000))
    f=FallbackVoiceManager(AppSettings(barge_in_enabled=False,voice_speed=125))
    assert f._render_voice(None)
    assert .75<len(b"".join(written))/48000<.85
    assert max(abs(aq.samples(b"".join(written))))<=29600

