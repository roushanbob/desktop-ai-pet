"""Opt-in main process measurement. No API, audio or screen data."""
import json
import platform
import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox
from src.config import get_settings_path


def start_measurement(action, seconds=60):
    import psutil
    proc = psutil.Process()
    action.setEnabled(False)
    title = action.text()
    action.setText("Measuring CPU and RAM…")
    timer = QTimer(action)
    samples = [proc.memory_info().rss]
    start = time.monotonic()
    cpu = time.process_time()

    def sample():
        elapsed = time.monotonic() - start
        samples.append(proc.memory_info().rss)
        if elapsed < seconds:
            return
        timer.stop()
        timer.deleteLater()
        action.setText(title)
        action.setEnabled(True)
        pct = (time.process_time() - cpu) * 100 / max(elapsed, 1e-6)
        mean = sum(samples) / len(samples) / 2**20
        peak = max(samples) / 2**20
        report = dict(system=platform.system(), seconds=round(elapsed, 2),
                      cpu_one_core_pct=round(pct, 3), mean_rss_mib=round(mean, 2),
                      max_sampled_rss_mib=round(peak, 2), samples=len(samples))
        try:
            path = get_settings_path().with_name("last-benchmark.json")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(report, indent=2), encoding="utf-8")
            status = f"Saved to {path}"
        except OSError:
            status = "Could not save the report."
        QMessageBox.information(None, "DesktopPetAI performance",
            f"Main process over {elapsed:.1f} seconds\n"
            f"Average CPU (one core)   {pct:.2f}%\n"
            f"Average RAM   {mean:.1f} MiB\n"
            f"Highest sampled RAM   {peak:.1f} MiB\n\n{status}")

    timer.timeout.connect(sample)
    timer.start(500)
