"""Unlimited Free Voice Fallback: Mic VAD -> Gemini Flash Audio+Vision -> Edge Neural TTS / Windows SAPI5."""

from __future__ import annotations

import asyncio
import io
import logging
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Optional

try:
    from PySide6.QtCore import QObject, Signal
except ImportError:  # Allows running pure-Python tests without Qt installed
    class QObject:  # type: ignore
        def __init__(self, *args, **kwargs):
            pass

    class Signal:  # type: ignore
        def __init__(self, *args, **kwargs):
            pass
        def emit(self, *args, **kwargs):
            pass

from src.config import AppSettings
from src import compat
from src.screen_overlay import CaptureBundle

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
BLOCK_FRAMES = 800  # 50 ms blocks
SPEECH_RMS_THRESHOLD = 110.0
MIN_ADAPTIVE_RMS = 75.0
MAX_ADAPTIVE_RMS = 520.0
SILENCE_STOP_SECONDS = 1.5
MAX_RECORD_SECONDS = 14.0
WAIT_SPEECH_TIMEOUT = 8.0
BARGE_IN_RMS = 1550.0
BARGE_IN_CONSECUTIVE_BLOCKS = 3  # ~150 ms loud user speech cuts off TTS


def compute_pcm16_rms(pcm_bytes: bytes) -> float:
    """Compute RMS amplitude of 16-bit signed little-endian mono PCM."""
    count = len(pcm_bytes) // 2
    if count <= 0:
        return 0.0
    samples = struct.unpack("<" + "h" * count, pcm_bytes[: count * 2])
    mean_sq = sum(s * s for s in samples) / float(count)
    return math.sqrt(mean_sq)


def enhance_pcm16_chunk(
    pcm_bytes: bytes,
    noise_gate_rms: float = 35.0,
    target_rms: float = 3600.0,
    max_gain: float = 8.0,
) -> bytes:
    """Remove DC offset and gently boost quiet speech chunks without clipping."""
    count = len(pcm_bytes) // 2
    if count <= 0:
        return pcm_bytes
    samples = struct.unpack("<" + "h" * count, pcm_bytes[: count * 2])
    mean = sum(samples) / float(count)
    centered = [s - mean for s in samples]
    rms = math.sqrt(sum(s * s for s in centered) / float(count))
    if rms < noise_gate_rms:
        return pcm_bytes
    peak = max(abs(s) for s in centered) or 1.0
    gain = min(max_gain, target_rms / rms, 30000.0 / peak)
    if gain <= 1.05:
        return pcm_bytes
    boosted = [max(-32767, min(32767, int(round(s * gain)))) for s in centered]
    return struct.pack("<" + "h" * count, *boosted)


def normalize_pcm16(pcm_bytes: bytes, target_peak: float = 26000.0, max_gain: float = 12.0) -> bytes:
    """Remove DC offset and normalize quiet recordings so Gemini Flash & Whisper hear soft speech clearly."""
    count = len(pcm_bytes) // 2
    if count <= 0:
        return pcm_bytes
    samples = struct.unpack("<" + "h" * count, pcm_bytes[: count * 2])
    mean = sum(samples) / float(count)
    centered = [s - mean for s in samples]
    peak = max(abs(s) for s in centered)
    if peak < 45.0:
        return pcm_bytes
    gain = min(max_gain, target_peak / peak)
    if gain <= 1.05:
        return pcm_bytes
    scaled = [max(-32767, min(32767, int(round(s * gain)))) for s in centered]
    return struct.pack("<" + "h" * count, *scaled)


def pcm16_to_wav_bytes(pcm_bytes: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Wrap raw 16-bit mono PCM bytes into an in-memory WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def strip_markdown_for_speech(text: str) -> str:
    """Clean Markdown symbols so TTS reads naturally without saying 'asterisk' or 'backtick'."""
    cleaned = re.sub(r"```.*?```", " code snippet ", text, flags=re.DOTALL)
    cleaned = re.sub(r"[*_`#>~]", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _pick_edge_voice(language: str) -> str:
    lang = (language or "").lower()
    if "hindi" in lang or "hinglish" in lang:
        return "hi-IN-SwaraNeural"
    return "en-IN-NeerjaNeural"


class FallbackVoiceManager(QObject):
    """Quota-proof voice pipeline: records user speech, asks Gemini Flash (audio+screen), speaks via Edge-TTS/SAPI5."""

    state_changed = Signal(str)  # "idle" | "listening" | "thinking" | "speaking"
    assistant_reply = Signal(str)
    local_command_handled = Signal(str, str)  # (transcript, result_message)
    confirm_pc_action_requested = Signal(str, object)  # (transcript, PCAction) -> confirm on Qt main thread
    interrupted = Signal()
    status_message = Signal(str)
    error_occurred = Signal(str)

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._active = False
        self._speaking = False
        self._interrupted_event = threading.Event()
        self._tts_proc: Optional[subprocess.Popen] = None

    def update_settings(self, settings: AppSettings) -> None:
        self._settings = settings

    def is_active(self) -> bool:
        return self._active

    def start_turn(
        self,
        bundle: Optional[CaptureBundle] = None,
        prompt_hint: str = "",
    ) -> None:
        """Start one hands-free fallback voice turn (Listen -> Flash Audio+Vision -> Speak)."""
        if self._thread and self._thread.is_alive():
            self.status_message.emit("Please wait for the current voice turn to finish.")
            return
        self._stop_event.clear()
        self._active = True
        self._thread = threading.Thread(
            target=self._run_turn,
            args=(bundle, prompt_hint),
            name="FallbackVoiceThread",
            daemon=True,
        )
        self._thread.start()

    def is_speaking(self) -> bool:
        return self._active and self._speaking

    def interrupt_speech(self) -> bool:
        """Interrupt current TTS playback immediately so the user can speak a new command."""
        if not self._speaking:
            return False
        self._interrupted_event.set()
        self._stop_tts_playback()
        self.interrupted.emit()
        self.status_message.emit("Interrupted — listening...")
        return True

    def stop(self) -> None:
        self._stop_event.set()
        self._interrupted_event.clear()
        self._stop_tts_playback()
        self._speaking = False
        self._active = False

    def _stop_tts_playback(self) -> None:
        proc = self._tts_proc
        self._tts_proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    def _record_utterance_pcm(self) -> Optional[bytes]:
        import sounddevice as sd

        chunks: list[bytes] = []
        heard_speech = False
        noise_samples: list[float] = []
        threshold = SPEECH_RMS_THRESHOLD
        start_ts = time.monotonic()
        last_speech_ts = start_ts

        with sd.RawInputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="int16",
            blocksize=BLOCK_FRAMES,
        ) as stream:
            # Skip initial ~250 ms so the wake chime is not recorded as user speech
            for _ in range(5):
                if self._stop_event.is_set():
                    return None
                stream.read(BLOCK_FRAMES)

            start_ts = time.monotonic()
            last_speech_ts = start_ts

            while not self._stop_event.is_set():
                data, _overflow = stream.read(BLOCK_FRAMES)
                raw = bytes(data)
                rms = compute_pcm16_rms(raw)
                now = time.monotonic()

                if not heard_speech and len(noise_samples) < 6:
                    noise_samples.append(rms)
                    if len(noise_samples) == 6:
                        ambient = sorted(noise_samples)[len(noise_samples) // 2]
                        threshold = max(MIN_ADAPTIVE_RMS, min(MAX_ADAPTIVE_RMS, ambient * 1.75 + 28.0))

                if rms >= threshold:
                    heard_speech = True
                    last_speech_ts = now

                if heard_speech:
                    chunks.append(raw)
                    if (now - last_speech_ts) >= SILENCE_STOP_SECONDS:
                        break
                    if (now - start_ts) >= MAX_RECORD_SECONDS:
                        break
                else:
                    # Keep a pre-roll buffer (last 10 blocks ~500ms) so first syllables are never clipped
                    chunks.append(raw)
                    if len(chunks) > 10:
                        chunks.pop(0)
                    if (now - start_ts) >= WAIT_SPEECH_TIMEOUT:
                        return None

        if not heard_speech or not chunks or self._stop_event.is_set():
            return None
        return normalize_pcm16(b"".join(chunks))

    def _record_utterance_wav(self) -> Optional[bytes]:
        pcm = self._record_utterance_pcm()
        return pcm16_to_wav_bytes(pcm, SAMPLE_RATE) if pcm else None

    def _ask_gemini_flash_audio(
        self,
        wav_bytes: bytes,
        bundle: Optional[CaptureBundle],
        prompt_hint: str,
    ) -> str:
        from google.genai import types

        settings = self._settings
        parts = [types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav")]

        if bundle is not None:
            parts.append(types.Part.from_bytes(data=bundle.full_jpeg, mime_type="image/jpeg"))
            parts.append(types.Part.from_text(
                text=f"[Approved screen #{bundle.capture_id}] Look at the approved screen image and answer the voice question. {prompt_hint}"))
        else:
            parts.append(
                types.Part.from_text(
                    text="Listen to the user's voice audio and give a short, helpful spoken answer (2-4 sentences)."
                )
            )

        with compat.client_for(settings.effective_api_key()) as client:
            def request(model):
                if self._stop_event.is_set():
                    raise RuntimeError("Cancelled")
                response = client.models.generate_content(
                    model=model, contents=types.Content(role="user", parts=parts),
                    config=types.GenerateContentConfig(
                        system_instruction=settings.build_system_instruction(), temperature=0.6
                    ),
                )
                return (response.text or "").strip()
            return compat.run_text(settings, request, stopped=self._stop_event.is_set)

    def _speak_text(self, text: str) -> None:
        spoken = strip_markdown_for_speech(text)
        if not spoken or self._stop_event.is_set():
            return

        # 1. Try Microsoft Edge Neural TTS (free, unlimited, natural Hindi/Hinglish/English)
        if self._try_edge_tts(spoken):
            return

        # 2. Zero-dependency Windows built-in SAPI5 fallback
        if not self._stop_event.is_set() and not self._try_windows_sapi5(spoken):
            if not self._stop_event.is_set():
                self.error_occurred.emit("Speech playback failed. Your reply is in text chat.")

    def _try_edge_tts(self, text: str) -> bool:
        try:
            import edge_tts
        except ImportError:
            return False

        voice = _pick_edge_voice(self._settings.language)
        tmp_mp3: Optional[str] = None
        try:
            fd, tmp_mp3 = tempfile.mkstemp(prefix="pet_tts_", suffix=".mp3")
            os.close(fd)

            async def _synth():
                comm = edge_tts.Communicate(text, voice=voice)
                await comm.save(tmp_mp3)

            asyncio.run(asyncio.wait_for(_synth(), timeout=20))
            if self._stop_event.is_set():
                return True

            if sys.platform == "win32":
                # Play MP3 cleanly on Windows using built-in PresentationCore MediaPlayer (no ffmpeg needed!)
                safe_mp3 = tmp_mp3.replace("'", "''")
                ps_script = (
                    "Add-Type -AssemblyName PresentationCore; "
                    "$p = New-Object System.Windows.Media.MediaPlayer; "
                    f"$p.Open([Uri]::new('{safe_mp3}')); "
                    "$p.Play(); "
                    "$tries = 0; "
                    "while (-not $p.NaturalDuration.HasTimeSpan -and $tries -lt 40) { "
                    "Start-Sleep -Milliseconds 100; $tries++ }; "
                    "if ($p.NaturalDuration.HasTimeSpan) { "
                    "$ms = [int]$p.NaturalDuration.TimeSpan.TotalMilliseconds; "
                    "if ($ms -gt 0) { Start-Sleep -Milliseconds ($ms + 150) } "
                    "} else { $p.Close(); exit 1 }; "
                    "$p.Close();"
                )
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                self._tts_proc = subprocess.Popen(
                    ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                    creationflags=creationflags,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return self._wait_tts_with_barge_in(self._tts_proc)
            return False
        except Exception as exc:
            logger.warning("Edge-TTS failed, falling back to Windows SAPI5: %s", exc)
            return False
        finally:
            self._tts_proc = None
            if tmp_mp3 and Path(tmp_mp3).exists():
                try:
                    Path(tmp_mp3).unlink()
                except Exception:
                    pass

    def _wait_tts_with_barge_in(self, proc: subprocess.Popen) -> bool:
        """Wait for TTS subprocess while listening for loud user barge-in speech."""
        if not getattr(self._settings, "barge_in_enabled", True):
            while proc.poll() is None and not self._stop_event.is_set() and not self._interrupted_event.is_set():
                time.sleep(0.05)
            return proc.returncode == 0 or self._interrupted_event.is_set()

        try:
            import sounddevice as sd
        except ImportError:
            while proc.poll() is None and not self._stop_event.is_set() and not self._interrupted_event.is_set():
                time.sleep(0.05)
            return proc.returncode == 0 or self._interrupted_event.is_set()

        hits = 0
        try:
            with sd.RawInputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="int16",
                blocksize=BLOCK_FRAMES,
            ) as stream:
                for _ in range(5):
                    if proc.poll() is not None or self._stop_event.is_set() or self._interrupted_event.is_set():
                        break
                    stream.read(BLOCK_FRAMES)

                while proc.poll() is None and not self._stop_event.is_set() and not self._interrupted_event.is_set():
                    data, _overflow = stream.read(BLOCK_FRAMES)
                    rms = compute_pcm16_rms(bytes(data))
                    if rms >= BARGE_IN_RMS:
                        hits += 1
                        if hits >= BARGE_IN_CONSECUTIVE_BLOCKS:
                            self.interrupt_speech()
                            break
                    else:
                        hits = 0
        except Exception:
            while proc.poll() is None and not self._stop_event.is_set() and not self._interrupted_event.is_set():
                time.sleep(0.05)

        if self._interrupted_event.is_set() or self._stop_event.is_set():
            self._stop_tts_playback()
            return True
        return proc.poll() == 0

    def _try_windows_sapi5(self, text: str) -> bool:
        if sys.platform != "win32":
            return False
        safe_txt = text.replace("'", "''")
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Rate = 1; "
            f"$s.Speak('{safe_txt}');"
        )
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._tts_proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                creationflags=creationflags,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return self._wait_tts_with_barge_in(self._tts_proc)
        except Exception:
            return False
        finally:
            self._tts_proc = None

    def _try_offline_pc_command(self, pcm_bytes: bytes) -> Optional[tuple[str, str]]:
        """Try local faster-whisper STT + whitelisted PC command router (0 API calls)."""
        if not (
            getattr(self._settings, "pc_control_enabled", True)
            and getattr(self._settings, "offline_voice_commands_enabled", True)
        ):
            return None
        from src import local_stt, pc_control

        if not local_stt.is_available():
            return None
        transcript = local_stt.transcribe_pcm16(pcm_bytes, SAMPLE_RATE)
        if not transcript:
            return None
        logger.info("Offline STT heard: %r", transcript)
        actions = pc_control.parse_pc_commands(transcript)
        if not actions and self._settings.effective_api_key():
            from src import pc_ai_planner
            if pc_ai_planner.looks_like_possible_pc_intent(transcript):
                plan = pc_ai_planner.plan_pc_actions(transcript, self._settings)
                if plan.mode == "actions" and plan.actions:
                    actions = plan.actions
        if not actions:
            return None
        msgs = []
        for action in actions:
            if action.needs_confirm:
                self.confirm_pc_action_requested.emit(transcript, action)
                msgs.append(f"Please confirm: {action.label}")
            else:
                _ok, m_res = pc_control.execute_pc_action(action)
                msgs.append(m_res)
        return transcript, " • ".join(msgs)

    def _run_turn(self, bundle: Optional[CaptureBundle], prompt_hint: str) -> None:
        try:
            cur_bundle = bundle
            cur_hint = prompt_hint
            while not self._stop_event.is_set():
                self._interrupted_event.clear()
                self.state_changed.emit("listening")
                self.status_message.emit("Listening...")

                pcm_bytes: Optional[bytes] = None
                wav_bytes: Optional[bytes] = None
                if "_record_utterance_wav" in self.__dict__:
                    wav_bytes = self._record_utterance_wav()
                else:
                    pcm_bytes = self._record_utterance_pcm()
                if self._stop_event.is_set():
                    return
                if pcm_bytes is None and not wav_bytes:
                    self.status_message.emit("No speech detected")
                    return
                if pcm_bytes is not None and not pcm_bytes:
                    self.status_message.emit("No speech detected")
                    return

                self.state_changed.emit("thinking")

                # 1. Offline-First Basic PC Commands (zero API calls when matched)
                if pcm_bytes is not None and (cur_bundle is None or cur_bundle.mode != "underline"):
                    offline_res = self._try_offline_pc_command(pcm_bytes)
                    if offline_res is not None:
                        transcript, msg = offline_res
                        self.local_command_handled.emit(transcript, msg)
                        self.assistant_reply.emit(msg)
                        self._speaking = True
                        self.state_changed.emit("speaking")
                        self.status_message.emit("Done (Offline • 0 API)")
                        if not self._try_windows_sapi5(msg):
                            self._speak_text(msg)
                        self._speaking = False
                        if self._interrupted_event.is_set() and not self._stop_event.is_set():
                            continue
                        if not self._stop_event.is_set():
                            time.sleep(0.20)
                        return

                # 2. Fallback to Gemini API when local router didn't match (or screen vision is active)
                if not self._settings.effective_api_key():
                    self.error_occurred.emit("Gemini API key is missing (offline basic commands still work).")
                    return

                self.status_message.emit("Thinking (Gemini Flash)...")
                if wav_bytes is None:
                    wav_bytes = pcm16_to_wav_bytes(pcm_bytes or b"", SAMPLE_RATE)
                reply = self._ask_gemini_flash_audio(wav_bytes, cur_bundle, cur_hint)
                if self._stop_event.is_set():
                    return

                self.assistant_reply.emit(reply)
                self._speaking = True
                self.state_changed.emit("speaking")
                self.status_message.emit("Speaking (Free TTS)...")
                self._speak_text(reply)
                self._speaking = False

                if self._interrupted_event.is_set() and not self._stop_event.is_set():
                    cur_bundle = None
                    cur_hint = ""
                    continue
                if not self._stop_event.is_set():
                    time.sleep(0.25)
                return
        except Exception as exc:
            if not self._stop_event.is_set():
                self.error_occurred.emit(compat.explain(exc))
        finally:
            self._speaking = False
            self._active = False
            self.state_changed.emit("idle")
