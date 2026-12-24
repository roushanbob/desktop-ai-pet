"""Bounded stream recovery for the current device selection."""
import logging
import time
from contextlib import ExitStack
import numpy as np

log = logging.getLogger(__name__)


class Stream:
    def __init__(self, factory, *, settings=None, playback=False, **params):
        self.factory = factory
        self.settings = settings
        self.playback = playback
        self.params = params
        self.stack = ExitStack()
        self.last = None
        self.retries = []

    def _open(self):
        from src.audio_quality import microphone
        formats = [(self.params["samplerate"], self.params["channels"])]
        if self.playback:
            formats.extend([(48000, 2), (48000, 1), (self.params["samplerate"], 2)])
        errors = []
        for rate, channels in formats:
            opts = dict(self.params, samplerate=rate, channels=channels)
            if self.playback:
                opts["blocksize"] = 0 if len(errors) else self.params["blocksize"]
            try:
                if not self.playback:
                    opts["device"] = microphone(self.settings)
                stream = self.factory(**opts)
                try:
                    self.device = self.stack.enter_context(stream)
                except Exception:
                    if hasattr(stream, "close"):
                        stream.close()
                    raise
                self.rate, self.channels = rate, channels
                self.last = None
                if errors:
                    log.warning("Using alternate playback format %s Hz, %s channels", rate, channels)
                return self
            except Exception as exc:
                errors.append(exc)
        raise errors[0]

    def __enter__(self):
        try:
            return self._open()
        except Exception:
            return self.recover()

    def recover(self):
        now = time.monotonic()
        self.retries = [t for t in self.retries if now-t < 10]
        self._close()
        if len(self.retries) >= 3:
            raise RuntimeError("Audio device unavailable. Check Windows sound settings.")
        for delay in (.12, .35, .7):
            self.retries.append(time.monotonic())
            time.sleep(delay)
            try:
                return self._open()
            except Exception:
                if len(self.retries) >= 3:
                    raise

    def read(self, frames):
        try:
            return self.device.read(frames)
        except Exception:
            log.warning("Microphone interrupted, reopening selected input")
            self.recover()
            data, _ = self.device.read(frames)
            return data, True

    def _convert(self, data):
        factor = self.rate // self.params["samplerate"]
        if factor == 1 and self.channels == 1:
            return data
        x = np.frombuffer(data, dtype="<i2")
        if factor > 1 and len(x):
            # Interpolate across block boundaries without adding silence.
            prev = np.empty_like(x, dtype=np.int32)
            prev[0] = self.last if self.last is not None else x[0]
            prev[1:] = x[:-1]
            self.last = int(x[-1])
            delta = x-prev
            x = np.column_stack([prev + delta*i//factor for i in range(1,factor+1)]).astype("<i2").ravel()
        return np.repeat(x, self.channels).tobytes()

    def write(self, data):
        try:
            return self.device.write(self._convert(data))
        except Exception:
            log.warning("Speaker interrupted, reopening output")
            self.recover()
            return self.device.write(self._convert(data))

    def abort(self):
        self.device.abort()

    def _close(self):
        try:
            self.stack.close()
        except Exception:
            log.warning("Audio device was already disconnected", exc_info=True)

    def __exit__(self, *exc):
        self._close()
