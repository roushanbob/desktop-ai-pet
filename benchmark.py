"""Offline Windows UI and voice preparation benchmark with a disposable profile."""
import argparse
import json
import os
import platform
from pathlib import Path
import statistics
import tempfile
import time
from unittest.mock import patch

import psutil
from PySide6.QtCore import QEventLoop, QTimer, qVersion
from PySide6.QtWidgets import QApplication
from src import main, __version__
from src.config import AppSettings


def show_state(pet, state):
    pet.touch_activity()
    pet.set_activity_mood("normal")
    pet.set_core_state(state if state in ("listening", "thinking", "speaking", "dragging") else "idle")
    if state in ("coding", "surprised"):
        pet.set_activity_mood(state)
    if state == "sleep":
        pet._enter_sleep()
    if pet._resolve_sprite_key() != state or not pet._sprite_canvas._movie.isValid():
        raise RuntimeError(f"Incorrect or missing animation for {state}")


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def benchmark(mode="Balanced", quick=False):
    if hasattr(main.DesktopPetApp, "_configure_voice_standby"):
        from src.performance import limit_worker_threads
        limit_worker_threads()
    with tempfile.TemporaryDirectory() as profile, patch.dict(os.environ, {
        "APPDATA": profile, "LOCALAPPDATA": profile, "HOME": profile, "USERPROFILE": profile,
        "GEMINI_API_KEY": "", "GOOGLE_API_KEY": "",
    }):
        app = QApplication.instance() or QApplication([])
        app.setQuitOnLastWindowClosed(False)
        settings = AppSettings(setup_completed=True)
        settings.performance_mode = mode
        with patch.object(main, "load_settings", return_value=settings):
            owner = main.DesktopPetApp(app)
        try:
            return _run(owner, app, mode, quick)
        finally:
            owner.shutdown()


def _run(owner, app, mode, quick):
    pet = owner._pet
    proc = psutil.Process()
    pet.place_default_position(-1, -1)
    pet.show()
    app.processEvents()
    report = dict(version=__version__, system=platform.system(), python=platform.python_version(),
                  qt=qVersion(), backend=app.platformName(), cores=psutil.cpu_count(),
                  scale=pet.devicePixelRatioF(), mode=mode, phases={})
    def measure(name, duration=0, action=None):
        samples = []
        def sample():
            samples.append(proc.memory_info().rss / 2**20)
        sample()
        timer = QTimer()
        timer.timeout.connect(sample)
        timer.start(200)
        t, cpu = time.perf_counter(), time.process_time()
        if action:
            action()
        else:
            wait(duration)
        elapsed, used = time.perf_counter() - t, time.process_time() - cpu
        timer.stop()
        sample()
        result = dict(seconds=round(elapsed, 2), cpu_one_core_pct=round(100*used/elapsed, 3),
                      cpu_total_pct=round(100*used/elapsed/report["cores"], 3),
                      mean_rss_mib=round(statistics.mean(samples), 2),
                      max_sampled_rss_mib=round(max(samples), 2), threads=proc.num_threads())
        report["phases"][name] = result
        print(name, result, flush=True)

    def wait_for_voice():
        future = owner.live._warmup.slot[1]
        end = time.monotonic() + 90
        while not future.done():
            if time.monotonic() > end:
                raise TimeoutError("Voice preparation timed out")
            wait(30)
        if future.result() is None:
            raise RuntimeError("Voice preparation failed")

    def cycle():
        for state in ("listening", "thinking", "speaking", "dragging", "coding", "surprised", "sleep", "idle"):
            show_state(pet, state)
            wait(900 if quick else 1800)

    wait(450)
    measure("ui_only", 700 if quick else 2000)
    if hasattr(owner, "_configure_voice_standby"):
        owner._configure_voice_standby()
    else:
        owner.live.preload()  # v4.1.0 always preloaded
    if owner.live._warmup.slot:
        wait_for_voice()
    wait(650)
    measure("idle", 5000 if quick else 8000)
    measure("all_states", action=cycle)
    measure("idle_after_cycle", 2500 if quick else 8000)
    show_state(pet, "sleep")
    wait(400 if quick else 3000)
    measure("sleep", 3200 if quick else 8000)
    pet.hide()
    wait(1000)
    measure("hidden", 3200 if quick else 5000)
    pet.show()
    show_state(pet, "idle")
    started = time.perf_counter()
    owner.live.preload()
    wait_for_voice()
    report["extra_voice_prep_s"] = round(time.perf_counter() - started, 3)
    wait(700)
    measure("voice_ready", 2000 if quick else 5000)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", default="Balanced", choices=["Balanced", "Gaming", "Battery Saver"])
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()
    data = benchmark(args.mode, args.quick)
    dest = Path(f"benchmark-{platform.system()}-{__version__}-{time.time_ns()}.json")
    dest.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(dest.resolve())
