"""Local preparation, utterance boundaries and playout timing for Gemini Live."""
import asyncio
from concurrent.futures import Future
from dataclasses import dataclass
import logging
import threading

from src.voice_dsp import RenderReference

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class AudioProfile:
    # Only DSP configuration belongs in a worker. No API key or mic handle.
    audio_mode: str
    mic_sensitivity: int
    mic_floor: int
    barge_in_enabled: bool

    @classmethod
    def read(cls, settings):
        return cls(settings.audio_mode, settings.mic_sensitivity,
                   settings.mic_floor, settings.barge_in_enabled)


def make_processors(profile):
    from src.audio_quality import Cleaner
    echo = RenderReference()
    return echo, Cleaner(profile, echo if profile.barge_in_enabled else None)


class VoiceWarmup:
    """A single unused processor pair. A consumed pair is never put back."""
    def __init__(self):
        self.lock = threading.Lock()
        self.slot = None
        self.closed = False

    @staticmethod
    def _worker(profile, future):
        if not future.set_running_or_notify_cancel():
            return
        try:
            from google.genai import types  # noqa: F401 - lazy SDK import
            import sounddevice  # noqa: F401 - no stream or device opened
            result = make_processors(profile)
            future.set_result(result)
        except Exception as exc:
            log.warning("Voice warm-up unavailable (%s), retrying on demand", type(exc).__name__)
            future.set_result(None)

    def prepare(self, settings):
        profile = AudioProfile.read(settings)
        with self.lock:
            if self.closed or (self.slot and self.slot[0] == profile):
                return
            future = Future()
            self.slot = profile, future
            # Let native library initialization finish safely on a quick Quit.
            worker = threading.Thread(target=self._worker, args=(profile, future),
                                      name="VoiceWarmup", daemon=False)
            try:
                worker.start()
            except RuntimeError:
                self.slot = None
                log.warning("Voice warm-up thread unavailable")

    async def take(self, settings):
        profile = AudioProfile.read(settings)
        with self.lock:
            slot, self.slot = self.slot, None
        if slot and slot[0] == profile:
            result = await asyncio.wrap_future(slot[1])
            if result is not None:
                return result
        return await asyncio.to_thread(make_processors, profile)

    def discard(self):
        """Drop an unused pair without disabling future opt-in warm-up."""
        with self.lock:
            slot, self.slot = self.slot, None
        if slot:
            slot[1].cancel()

    def close(self):
        with self.lock:
            self.closed = True
            self.slot = None


class HybridVad:
    """Signal once for a confident turn. Gemini automatic VAD always stays on."""
    def __init__(self, settings):
        self.enabled = settings.hybrid_vad and settings.audio_mode != "Low CPU"
        pause = max(250, min(1500, settings.voice_pause_ms))
        # This is the same minimum silence the settings UI sends to Gemini.
        self.required = pause * 16
        self.reset()

    def reset(self):
        self.voiced = self.quiet = self.soft_hold = 0

    def push(self, cleaner, samples):
        if not self.enabled or cleaner.detector is None:
            self.reset()
            return False
        # The detector updates every 32 ms while capture runs at 20 ms.
        # Count each captured block once during silence, even between updates.
        if cleaner.prob >= .32 and cleaner.active:
            if getattr(cleaner, "detector_updated", True) or self.voiced:
                self.voiced += samples
            self.quiet = self.soft_hold = 0
        elif getattr(cleaner, "soft_speech", False):
            self.quiet = 0
        elif cleaner.prob >= .16 and self.soft_hold < 12800:
            self.soft_hold += samples
            self.quiet = 0
        else:
            self.quiet += samples
            if self.voiced < 1600 and self.quiet >= 1280:
                self.reset()
            elif self.voiced >= 1600 and self.quiet >= self.required:
                self.reset()
                return True
        return False

    async def finish(self, session):
        try:
            await session.send_realtime_input(audio_stream_end=True)
        except (TypeError, ValueError, NotImplementedError):
            # Unsupported client. Continue on server VAD. Transport errors
            # must still reach the normal reconnect path.
            self.enabled = False
            log.warning("Local speech-end signal unavailable. Using automatic VAD.")


class PlaybackBuffer:
    """Estimate late arrivals relative to the duration of the preceding PCM."""
    def __init__(self):
        self.expected = None
        self.delay = .010

    def observe(self, now, byte_count):
        if self.expected is not None:
            late = now - self.expected
            if late < .250:  # exclude pauses between replies
                target = .010 + min(.030, max(0., late))
                rate = .6 if target > self.delay else .10
                self.delay += rate * (target - self.delay)
        self.expected = now + byte_count / 48000.  # 24 kHz PCM16 mono

    def first_wait(self, byte_count):
        # A packet that already contains enough audio needs no extra hold.
        return max(0., min(self.delay, 2 * self.delay - byte_count / 48000.))

    def end_turn(self):
        self.expected = None
