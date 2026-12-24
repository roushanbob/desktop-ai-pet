from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest
import numpy as np
from src import audio_quality as aq, audio_stream as streams, device_check


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(streams.time,"sleep",lambda _:None)


def fake():
    stream = MagicMock()
    stream.__enter__.return_value = stream
    return stream


def test_default_format_fallback(fast):
    device = fake()
    factory = MagicMock(side_effect=[OSError(),device])
    with streams.Stream(factory, playback=True, samplerate=24000, channels=1, blocksize=1200) as output:
        output.write(np.array([100,300],dtype="<i2").tobytes())
        output.write(np.array([500],dtype="<i2").tobytes())
    blocks = [np.frombuffer(c.args[0],"<i2").tolist() for c in device.write.call_args_list]
    assert blocks == [[100,100,100,100,200,200,300,300],[400,400,500,500]]
    assert factory.call_args.kwargs["samplerate"]==48000


def test_recover_output(fast):
    first, second = fake(), fake()
    first.write.side_effect=OSError()
    with streams.Stream(MagicMock(side_effect=[first,second]), playback=True,
                        samplerate=24000,channels=1,blocksize=1200) as output:
        output.write(b"ab")
    second.write.assert_called_once_with(b"ab")
    first.__exit__.assert_called_once()
    second.__exit__.assert_called_once()


def test_recover_input(fast, monkeypatch):
    first, second = fake(), fake()
    first.read.side_effect=OSError()
    second.read.return_value=(b"ab",False)
    monkeypatch.setattr(aq,"microphone",MagicMock(side_effect=[4,7]))
    factory = MagicMock(side_effect=[first,second])
    with streams.Stream(factory, samplerate=16000,channels=1) as mic:
        assert mic.read(1)==(b"ab",True)
    assert [call.kwargs["device"] for call in factory.call_args_list]==[4,7]


def test_missing_selected_input_never_silently_switches(fast,monkeypatch):
    monkeypatch.setattr(aq,"devices",lambda:[])
    factory = MagicMock()
    with pytest.raises(RuntimeError, match="disconnected"):
        with streams.Stream(factory,settings=SimpleNamespace(mic_name="Private USB"),samplerate=16000,channels=1):
            pass
    factory.assert_not_called()


def test_tiny_voice_and_filter_failure(monkeypatch):
    t = aq.Tempo(SimpleNamespace(voice_speed=125))
    data = bytes(range(120))
    assert t.push(data)+t.push()==data
    monkeypatch.setattr(t,"_stretch",MagicMock(side_effect=RuntimeError()))
    assert t.push(data)==data and t.speed==100


def test_noise_impulse():
    c = aq.Cleaner(SimpleNamespace(audio_mode="Auto"))
    for _ in range(10):
        c.process(bytes(1600))
    baseline = c.noise
    c.process(np.full(800,1500,dtype="<i2").tobytes())
    assert c.noise <= baseline


def test_requirements():
    errors = list(device_check.dependency_errors(["pytest>=999","not-a-real-pet-package",
                                                 "absent; python_version<'2'"]))
    assert len(errors)==2 and "Missing" in errors[1]


def test_repeat_after_delay(monkeypatch):
    pytest.importorskip("PySide6")
    from src import screen_overlay as overlay
    from pynput import keyboard, mouse
    listener = MagicMock()
    monkeypatch.setattr(keyboard,"Listener",listener)
    monkeypatch.setattr(mouse,"Listener",MagicMock())
    hook = overlay.GlobalShiftDragHook()
    hits=[]
    hook.toggle_pet_triggered.connect(lambda: hits.append(1))
    assert hook.start()
    callbacks = listener.call_args.kwargs
    key = keyboard.KeyCode.from_char("h")
    press = callbacks["on_press"]
    press(keyboard.Key.ctrl)
    press(keyboard.Key.shift)
    press(key)
    old = overlay.time.monotonic()
    monkeypatch.setattr(overlay,"time",SimpleNamespace(monotonic=lambda:old+2))
    press(key)
    assert hits==[1]
    callbacks["on_release"](key)
    press(key)
    assert hits==[1,1]
    hook.stop()


def test_preview_duration(fast):
    device = fake()
    factory = MagicMock(side_effect=[OSError(), device])
    with streams.Stream(factory, playback=True, samplerate=16000, channels=1, blocksize=800) as output:
        output.write(bytes(1600))
    assert len(device.write.call_args.args[0]) == 9600
