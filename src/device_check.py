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
            version = metadata.version(requirement.name)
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
        try:
            from faster_whisper.vad import get_vad_model
            import numpy as np
            get_vad_model()(np.zeros(7680, dtype=np.float32))
            return "Silero VAD"
        except ImportError:
            return "Energy VAD (lightweight, no Whisper)"

    def tempo():
        import av
        av.filter.Filter("atempo")
        return av.__version__

    def input_format():
        import sounddevice as sd
        from src.audio_quality import microphone
        from src.config import load_settings
        sd.check_input_settings(device=microphone(load_settings()), channels=1,
                                dtype="int16", samplerate=16000)
        return "16000 Hz mono"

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
    for module in ("win32gui","pythoncom"):
        check(module, lambda name=module: import_module(name))
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
