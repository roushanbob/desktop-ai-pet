"""Offline pet UI benchmark. Use the same file on both releases."""
import json
import platform
import statistics
import time
from pathlib import Path
import psutil
from PySide6.QtCore import QEventLoop, QTimer, qVersion
from PySide6.QtWidgets import QApplication
from src import main, __version__
from src.config import AppSettings

def benchmark():
    # Never open a personal configuration or enable global hooks, network or mic.
    main.load_settings = AppSettings
    app = QApplication([])
    pet_app = main.DesktopPetApp(app)
    pet = pet_app._pet
    pet.show()
    proc = psutil.Process()
    report = dict(version=__version__, system=platform.platform(), python=platform.python_version(),
                  qt=qVersion(), backend=app.platformName(), cores=psutil.cpu_count(),
                  scale=pet.devicePixelRatioF(), phases={})
    def wait(ms):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()
    def measure(name, duration, action=None):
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
        result = dict(seconds=round(elapsed,2), cpu_one_core_pct=round(100*used/elapsed,3),
                      mean_rss_mib=round(statistics.mean(samples),2), max_sampled_rss_mib=round(max(samples),2))
        report['phases'][name] = result
        print(name, result, flush=True)

    def cycle():
        for state in ('listening','thinking','speaking','dragging','coding','surprised','sleep','idle'):
            pet.set_activity_mood('normal')
            pet.set_core_state(state if state in ('listening','thinking','speaking','dragging') else 'idle')
            if state in ('coding','surprised'):
                pet.set_activity_mood(state)
            if state == 'sleep':
                pet._enter_sleep()
            if not pet._sprite_canvas._movie.isValid():
                raise RuntimeError('Missing Qt WebP decoder')
            wait(1800)

    wait(2000)
    measure('idle', 8000)
    measure('all_states', 0, cycle)
    measure('idle_after_cycle', 8000)
    pet._enter_sleep()
    wait(3000)
    measure('sleep', 8000)
    pet.hide()
    measure('hidden', 5000)
    dest = Path(f'benchmark-{platform.system()}-{__version__}-{time.time_ns()}.json')
    dest.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(dest.resolve())

if __name__ == '__main__':
    benchmark()
