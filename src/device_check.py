"""Local environment checks. No recording, playback, key capture or cloud calls."""
from importlib import import_module, metadata
from pathlib import Path
import sys


def dependency_errors(lines):
    from packaging.requirements import Requirement
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        requirement = Requirement(line)
        if requirement.marker and not requirement.marker.evaluate():
            continue
        try:
            # The Windows lock deliberately installs only the Qt essentials.
            package = "PySide6-Essentials" if requirement.name.lower() == "pyside6" else requirement.name
            version = metadata.version(package)
        except metadata.PackageNotFoundError:
            yield f"Missing {requirement.name}"
            continue
        if not requirement.specifier.contains(version, prereleases=True):
            yield f"Found {version}, need {requirement}"


def main():
    print("Python", sys.version.split()[0], sys.platform)
    lines = (Path(__file__).resolve().parents[1]/"requirements.txt").read_text().splitlines()
    try:
        errors = list(dependency_errors(lines))
    except ImportError:
        errors = ["Missing packaging"]
    for error in errors:
        print("FAIL", error)
    if errors:
        print("Run Setup-and-Check.bat to repair the local environment.")
        return 1
    print("Project dependency versions OK")
    if "--quick" in sys.argv:
        return 0
    def check(name, function):
        try:
            detail = function()
            print("OK", name, detail if isinstance(detail, str) else "")
        except Exception as exc:
            print("FAIL", name, type(exc).__name__, str(exc))
            errors.append(name)

    def detector():
        from src.voice_dsp import RenderReference, WebRtc, SpeechDetector
        import numpy as np
        ref = RenderReference()
        ref.feed(bytes(960))
        filtered = WebRtc(ref).process(bytes(640))
        if len(filtered) != 640 or SpeechDetector()(np.zeros(512, np.float32)) >= .5:
            raise RuntimeError("Audio processor self-test failed")
        return "WebRTC APM + Silero VAD"

    def tempo():
        import av
        av.filter.Filter("atempo")
        return av.__version__

    def input_format():
        import sounddevice as sd
        from src.audio_stream import input_formats
        from src.config import load_settings
        for device, rate, channels in input_formats(load_settings()):
            try:
                sd.check_input_settings(device=device, channels=channels,
                                        dtype="int16", samplerate=rate)
                info = sd.query_devices(device, "input")
                host = sd.query_hostapis(info["hostapi"])["name"]
                return f"{host} {rate} Hz x{channels} -> 16000 Hz mono"
            except sd.PortAudioError:
                continue
        raise RuntimeError("Selected microphone has no supported input format")

    def output_format():
        import sounddevice as sd
        for rate, channels in ((24000,1),(48000,2),(48000,1),(24000,2)):
            try:
                sd.check_output_settings(channels=channels, dtype="int16", samplerate=rate)
                return f"{rate} Hz, {channels} channel(s)"
            except sd.PortAudioError:
                continue
        raise RuntimeError("Check the default Windows playback device.")

    check("Speech detector", detector)
    check("Speed filter", tempo)
    check("PortAudio", lambda: import_module("sounddevice").get_portaudio_version()[1])
    check("Selected microphone", input_format)
    check("Default speaker", output_format)
    for module in ("win32gui","pythoncom","win32crypt"):
        check(module, lambda name=module: import_module(name))
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
