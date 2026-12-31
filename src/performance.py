"""Process-local tuning. Call before importing the numerical libraries."""
import os


def limit_worker_threads():
    # Keep audio and voice DSP on one worker thread. Set defaults only so
    # explicit deployment choices always win.
    for name in (
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OMP_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
    ):
        os.environ.setdefault(name, "1")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
