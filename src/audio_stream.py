"""PortAudio transport. Capture always delivers fixed-size 16 kHz mono PCM16."""
from contextlib import ExitStack
import logging
import queue
import sys
import threading
import time


log = logging.getLogger(__name__)

# Leave room for a short scheduler stall without waiting to fill the queue.
# 12 * 20 ms per stage. Longer stalls discard the oldest frames.
CAPTURE_QUEUE_BLOCKS = 12


def input_formats(settings):
    """Prefer shared WASAPI for Windows default. Never replace an explicit device."""
    import sounddevice as sd
    from src.audio_quality import microphone
    device = microphone(settings)
    candidates = [device]
    if device is None and sys.platform == "win32":
        try:
            for host in sd.query_hostapis():
                if "WASAPI" in host["name"] and host["default_input_device"] >= 0:
                    candidates.insert(0, host["default_input_device"])
                    break
        except Exception:
            log.debug("Could not enumerate WASAPI", exc_info=True)
    for index in candidates:
        try:
            info = sd.query_devices(index, "input")
            native = int(info["default_samplerate"])
            stereo = info["max_input_channels"] >= 2
        except Exception:
            native, stereo = 48000, True
        for rate in dict.fromkeys((16000, native, 48000, 44100)):
            for channels in ((1, 2) if stereo else (1,)):
                yield index, rate, channels


class Converter:
    """A stateful band-limited resampler, used outside the PortAudio callback."""
    def __init__(self, rate, channels):
        self.channels = channels
        self.src = None
        if rate != 16000:
            import soxr
            self.src = soxr.ResampleStream(rate, 16000, 1, dtype="int16", quality="LQ")
        self.pending = bytearray()

    def push(self, data):
        import numpy as np
        x = np.frombuffer(data, dtype="<i2")
        if self.channels == 2:
            x = x.reshape(-1, 2).mean(axis=1).astype("<i2")
        if self.src is not None:
            x = self.src.resample_chunk(x)
        self.pending.extend(x.tobytes())

    def take(self, frames):
        size = frames * 2
        if len(self.pending) < size:
            return None
        block = bytes(self.pending[:size])
        del self.pending[:size]
        return block


class Stream:
    def __init__(self, factory, *, settings=None, playback=False, **params):
        self.factory = factory
        self.settings = settings
        self.playback = playback
        self.params = params
        self.stack = ExitStack()
        self.last = None
        self.retries = []
        self.overflows = self.dropped = 0
        self.latency_ms = 0
        self.aborted = False

    def _bridge(self, converter, callback):
        # Raw hardware callbacks must never run resampling, neural inference or I/O.
        ring = queue.Queue(maxsize=CAPTURE_QUEUE_BLOCKS)
        stop = threading.Event()

        def capture(data, frames, timing, status):
            if stop.is_set():
                return
            if getattr(status, "input_overflow", False):
                self.overflows += 1
            if ring.full():
                try:
                    ring.get_nowait()
                    self.dropped += 1
                except queue.Empty:
                    pass
            ring.put_nowait((bytes(data), timing, status))

        def pump():
            n = self.params["blocksize"]
            try:
                while not stop.is_set():
                    try:
                        raw, timing, status = ring.get(timeout=.05)
                    except queue.Empty:
                        continue
                    converter.push(raw)
                    while not stop.is_set() and (block := converter.take(n)) is not None:
                        callback(block, n, timing, status)
            except Exception:
                log.exception("Capture conversion stopped")

        worker = threading.Thread(target=pump, name="MicResample", daemon=True)

        def close():
            stop.set()
            if worker.is_alive():
                worker.join(timeout=.3)
        return capture, worker, close

    def _open(self):
        rate = self.params["samplerate"]
        if self.playback:
            formats = [(None, rate, 1), (None, 48000, 2), (None, 48000, 1), (None, rate, 2)]
        else:
            formats = input_formats(self.settings)
        error = None
        failures = []
        for device, rate, channels in formats:
            opts = dict(self.params, samplerate=rate, channels=channels)
            # Ask for the low-latency host buffer on the first attempt. Device
            # recovery retains the backend's conservative default.
            if not self.retries and not error:
                opts.setdefault("latency", "low")
            attempt = ExitStack()
            try:
                worker = None
                if self.playback:
                    if error:
                        opts["blocksize"] = 0
                else:
                    converter = Converter(rate, channels)
                    opts.update(device=device, blocksize=round(self.params["blocksize"] * rate / 16000))
                    if opts.get("callback"):
                        capture, worker, close = self._bridge(converter, opts["callback"])
                        opts["callback"] = capture
                        attempt.callback(close)
                stream = self.factory(**opts)
                try:
                    self.device = attempt.enter_context(stream)
                except Exception:
                    if hasattr(stream, "close"):
                        stream.close()
                    raise
                self.rate, self.channels = rate, channels
                self.last, self.aborted = None, False
                self.latency_ms = round(float(getattr(self.device, "latency", 0) or 0) * 1000)
                if not self.playback:
                    self.native_block = opts["blocksize"]
                    self.converter = converter
                    self.input_index = device
                    if worker:
                        worker.start()
                self.stack = attempt
                log.info("%s %d Hz x%d, reported latency %d ms",
                         "Output" if self.playback else "Mic", rate, channels, self.latency_ms)
                return self
            except Exception as exc:
                attempt.close()
                failures.append(f"{rate} Hz x{channels}: {exc}")
                if error is None or isinstance(exc, ImportError):
                    error = exc
        device_kind = "speaker" if self.playback else "microphone"
        detail = " | ".join(dict.fromkeys(failures))
        log.warning("Cannot open %s. Tried %s", device_kind, detail)
        if isinstance(error, ImportError):
            raise error
        raise RuntimeError(f"Audio device failed ({device_kind}): {detail}") from error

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
        lost = False
        while (block := self.converter.take(frames)) is None:
            try:
                data, overflow = self.device.read(self.native_block)
            except Exception:
                log.warning("Mic interrupted, reopening selected input")
                self.recover()
                lost = True
                continue
            if overflow:
                self.overflows += 1
                lost = True
            self.converter.push(data)
        return block, lost

    def _convert(self, data):
        import numpy as np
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
            if self.aborted:
                self.device.start()
                self.aborted = False
            return self.device.write(self._convert(data))
        except Exception:
            if self.aborted:
                return False
            log.warning("Speaker interrupted, reopening output")
            self.recover()
            return self.device.write(self._convert(data))

    def abort(self):
        self.aborted = True
        self.device.abort()

    def _close(self):
        try:
            self.stack.close()
        except Exception:
            log.warning("Audio device was already disconnected", exc_info=True)

    def __exit__(self, *exc):
        self._close()
        if self.overflows or self.dropped:
            log.warning("Mic overflow=%d dropped=%d", self.overflows, self.dropped)
