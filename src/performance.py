"""Process-local tuning. Call before importing the numerical libraries."""
import os


def limit_worker_threads():
    # 20 ms audio blocks are small. Respect explicit user or deployment choices.
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
