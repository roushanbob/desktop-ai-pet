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
            if len(x) % 2:
                x = x[:-1]
            stereo = x.reshape(-1, 2).astype(np.float32)
            ch0_rms = float(np.sqrt(np.mean(stereo[:, 0] * stereo[:, 0]))) if len(stereo) else 0.
            ch1_rms = float(np.sqrt(np.mean(stereo[:, 1] * stereo[:, 1]))) if len(stereo) else 0.
            hi, lo = max(ch0_rms, ch1_rms), min(ch0_rms, ch1_rms)
            # Mono mic plugged into one side of a 2-channel USB interface shouldn't lose -6 dB.
            if hi > 30. and lo < hi * 0.1:
                mono = stereo[:, 0] if ch0_rms >= ch1_rms else stereo[:, 1]
            else:
                mono = stereo.mean(axis=1)
            x = np.clip(np.rint(mono), -32768, 32767).astype("<i2")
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
    cancellable_recovery = True

    def __init__(self, factory, *, settings=None, playback=False, **params):
        self.factory = factory
        self.settings = settings
        self.playback = playback
        self.params = params
        self.device = None
        self.stack = ExitStack()
        self.last = None
        self.retries = []
        self.overflows = self.dropped = 0
        self.latency_ms = 0
        self.aborted = False
        self.pump_failed = False
        self._lock = threading.RLock()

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
            errors = 0
            last_log = 0.0
            try:
                while not stop.is_set():
                    try:
                        raw, timing, status = ring.get(timeout=.05)
                    except queue.Empty:
                        continue
                    try:
                        converter.push(raw)
                        while not stop.is_set() and (block := converter.take(n)) is not None:
                            callback(block, n, timing, status)
                        errors = 0
                    except Exception:
                        errors += 1
                        now = time.monotonic()
                        if now - last_log > 2.0:
                            log.exception("Capture conversion error (%d consecutive)", errors)
                            last_log = now
                        if errors >= 10:
                            self.pump_failed = True
                            log.error("Capture conversion stopped after repeated errors")
                            return
            except Exception:
                self.pump_failed = True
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
        import_error = None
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
                    opened = attempt.enter_context(stream)
                except Exception:
                    if hasattr(stream, "close"):
                        stream.close()
                    raise
                with self._lock:
                    self.device = opened
                    self.rate, self.channels = rate, channels
                    self.last, self.aborted = None, False
                    self.pump_failed = False
                    self.latency_ms = round(float(getattr(opened, "latency", 0) or 0) * 1000)
                    if not self.playback:
                        self.native_block = opts["blocksize"]
                        self.converter = converter
                        self.input_index = device
                    self.stack = attempt
                if not self.playback and worker:
                    worker.start()
                log.info("%s %d Hz x%d, reported latency %d ms",
                         "Output" if self.playback else "Mic", rate, channels, self.latency_ms)
                return self
            except ImportError as exc:
                attempt.close()
                if import_error is None:
                    import_error = exc
                if error is None:
                    error = exc
            except Exception as exc:
                attempt.close()
                failures.append(f"{rate} Hz x{channels}: {exc}")
                if error is None:
                    error = exc
        if import_error is not None:
            raise ImportError(f"Missing audio dependency: {import_error}") from import_error
        kind = "speaker" if self.playback else "microphone"
        detail = " | ".join(dict.fromkeys(failures))
        log.warning("Cannot open %s. Tried %s", kind, detail)
        raise RuntimeError(f"Audio device failed ({kind}): {detail}") from error

    def __enter__(self):
        try:
            return self._open()
        except ImportError:
            raise
        except Exception as exc:
            if "disconnected" in str(exc).lower():
                raise
            return self.recover()

    def recover(self, stop_event=None):
        now = time.monotonic()
        with self._lock:
            self.retries = [t for t in self.retries if now - t < 10]
            retry_count = len(self.retries)
        self._close()
        if retry_count >= 3:
            raise RuntimeError("Audio device unavailable. Check Windows sound settings.")
        for delay in (.12, .35, .7):
            if stop_event is not None and stop_event.wait(delay):
                raise RuntimeError("Audio recovery cancelled")
            if stop_event is None:
                time.sleep(delay)
            with self._lock:
                self.retries.append(time.monotonic())
                too_many = len(self.retries) >= 3
            try:
                return self._open()
            except ImportError:
                raise
            except Exception as exc:
                if "disconnected" in str(exc).lower() or too_many:
                    raise

    def read(self, frames):
        lost = False
        while (block := self.converter.take(frames)) is None:
            with self._lock:
                dev = self.device
            if dev is None:
                self.recover()
                lost = True
                continue
            try:
                data, overflow = dev.read(self.native_block)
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
        with self._lock:
            dev = self.device
            was_aborted = self.aborted
            abort_seq = getattr(self, "_abort_seq", 0)
        if dev is None:
            self.recover()
            with self._lock:
                dev = self.device
            return dev.write(self._convert(data))
        try:
            if was_aborted:
                try:
                    dev.start()
                except Exception:
                    # Restarting an aborted WASAPI stream can fail permanently; reopen instead.
                    log.warning("Speaker restart after abort failed, reopening output")
                    with self._lock:
                        self.aborted = False
                    self.recover()
                    with self._lock:
                        dev = self.device
                    return dev.write(self._convert(data))
                with self._lock:
                    if getattr(self, "_abort_seq", 0) == abort_seq:
                        self.aborted = False
            return dev.write(self._convert(data))
        except Exception:
            with self._lock:
                concurrent_abort = self.aborted and getattr(self, "_abort_seq", 0) != abort_seq
            if concurrent_abort:
                return False
            log.warning("Speaker interrupted, reopening output")
            self.recover()
            with self._lock:
                dev = self.device
            return dev.write(self._convert(data))

    def abort(self):
        with self._lock:
            self.aborted = True
            self._abort_seq = getattr(self, "_abort_seq", 0) + 1
            dev = self.device
        if dev is not None:
            try:
                dev.abort()
            except Exception:
                log.debug("Audio device abort ignored (stream closing or unavailable)", exc_info=True)

    def _close(self):
        with self._lock:
            stack = self.stack
            self.stack = ExitStack()
            self.device = None
        try:
            stack.close()
        except Exception:
            log.warning("Audio device was already disconnected", exc_info=True)

    def __exit__(self, *exc):
        self._close()
        if self.overflows or self.dropped:
            log.warning("Mic overflow=%d dropped=%d", self.overflows, self.dropped)
