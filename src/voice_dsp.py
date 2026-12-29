"""Stateful, local-only voice processing. One instance per capture session."""
from collections import deque
import threading



class SpeechDetector:
    """Streaming Silero with exactly one inference for each new 32 ms of audio."""
    def __init__(self):
        from silero_vad_lite import SileroVAD
        self.model = SileroVAD(16000)
        self.pending = bytearray()
        self.probability = 0.
        self.updated = False

    def __call__(self, x):
        import numpy as np
        self.pending.extend(np.clip(x / 32768., -1., 1.).astype("<f4").tobytes())
        probs = []
        while len(self.pending) >= 2048:
            self.probability = float(self.model.process(bytes(self.pending[:2048])))
            del self.pending[:2048]
            probs.append(self.probability)
        self.updated = bool(probs)
        return max(probs, default=self.probability)


class RenderReference:
    """Pair 24 kHz post-EQ playback with capture without sharing native APM calls."""
    def __init__(self):
        self.frames = deque(maxlen=100)
        self.partial = bytearray()
        self.lock = threading.Lock()
        self.output_ms = 0
        self.input_ms = 0
        self._filter = None
        self._history = None

    def feed(self, data):
        """Keep the 24-to-16 kHz filter state while delivering every 10 ms on time."""
        import numpy as np
        with self.lock:
            self.partial.extend(data)
            size = len(self.partial) // 480 * 480
            if not size:
                return
            if self._filter is None:
                from scipy.signal import firwin, upfirdn
                self._filter = 2 * firwin(61, 1/3, window=("kaiser", 5.0))
                self._resample = upfirdn
            if self._history is None:
                self._history = np.zeros(30, dtype="<i2")
            audio = np.frombuffer(bytes(self.partial[:size]), "<i2")
            del self.partial[:size]
            joined = np.concatenate((self._history, audio))
            self._history = joined[-30:].copy()
            # 30 previous input samples = 20 output samples. Exclude filter tail.
            mono = self._resample(self._filter, joined, up=2, down=3)[20:20+len(audio)*2//3]
            pcm = np.clip(np.rint(mono), -32768, 32767).astype("<i2").tobytes()
            self.frames.extend(pcm[i:i+320] for i in range(0, len(pcm), 320))

    def clear(self):
        self.trim_to_tail(0)

    def trim_to_tail(self, tail_ms):
        keep = max(0, int(round(tail_ms / 10)))
        with self.lock:
            while len(self.frames) > keep:
                self.frames.popleft()
            self.partial.clear()
            self._history = None

    def next_frame(self):
        with self.lock:
            if not self.frames:
                delay = self.output_ms + self.input_ms
                return bytes(320), max(0, min(500, delay))
            # References waiting here have already spent part of the device latency.
            delay = self.output_ms + self.input_ms - max(0, len(self.frames) - 1) * 10
            return self.frames.popleft(), max(0, min(500, delay))


class WebRtc:
    def __init__(self, reference=None, noise=True):
        from livekit import rtc
        self.frame = rtc.AudioFrame
        self.reference = reference
        self.apm = rtc.AudioProcessingModule(
            echo_cancellation=reference is not None,
            noise_suppression=noise, high_pass_filter=True, auto_gain_control=True,
        )

    def process(self, data):
        if len(data) % 320:
            raise ValueError("WebRTC requires whole 10 ms PCM frames")
        out = bytearray()
        for i in range(0, len(data), 320):
            if self.reference is not None:
                ref, delay = self.reference.next_frame()
                self.apm.process_reverse_stream(self.frame(bytearray(ref), 16000, 1, 160))
                self.apm.set_stream_delay_ms(delay)
            block = self.frame(bytearray(data[i:i+320]), 16000, 1, 160)
            self.apm.process_stream(block)
            out.extend(bytes(block.data))
        return bytes(out)


class Interruption:
    """Retain consonants before confirmed speech. All limits are in samples."""
    def __init__(self, headphones=False):
        self.headphones = headphones
        self.reset()

    def reset(self):
        self.lead = deque()
        self.samples = self.hits = 0

    def push(self, block, cleaner):
        count = len(block) // 2
        self.lead.append(block)
        self.samples += count
        while self.samples - len(self.lead[0]) // 2 >= 4800:
            self.samples -= len(self.lead.popleft()) // 2
        # A click or loud speaker leak alone must not bypass the neural detector.
        threshold = (85 if self.headphones else 190) / cleaner.sensitivity
        voiced = cleaner.active and cleaner.raw_level >= threshold
        if cleaner.detector is not None:
            voiced = voiced and cleaner.prob >= (.26 if self.headphones else .40)
        elif not self.headphones:
            voiced = voiced and cleaner.raw_level >= max(360, cleaner.noise * 3.2)
        updated = getattr(cleaner, "detector_updated", True)
        if not voiced:
            self.hits = 0
        elif updated or self.hits > 0:
            self.hits += count
        if self.hits < (960 if self.headphones else 1600):
            return None
        result = list(self.lead)
        self.reset()
        return result
