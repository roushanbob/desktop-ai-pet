"""Download faster-whisper 'tiny' model into assets/whisper_models/tiny for offline installer bundling."""

from __future__ import annotations

import shutil
from pathlib import Path


def main() -> None:
    from huggingface_hub import snapshot_download

    target = Path(__file__).resolve().parent.parent / "assets" / "whisper_models" / "tiny"
    if (target / "model.bin").is_file():
        print(f"Bundled whisper tiny already present at {target}")
        return
    target.mkdir(parents=True, exist_ok=True)
    print("Downloading Systran/faster-whisper-tiny for offline installer bundling...")
    downloaded = snapshot_download(
        repo_id="Systran/faster-whisper-tiny",
        local_dir=str(target),
        local_dir_use_symlinks=False,
    )
    # Remove any .cache metadata created by huggingface_hub
    cache_meta = target / ".cache"
    if cache_meta.exists():
        shutil.rmtree(cache_meta, ignore_errors=True)
    assert (target / "model.bin").is_file(), f"model.bin missing in {downloaded}"
    size_mb = sum(f.stat().st_size for f in target.rglob("*") if f.is_file()) / (1024 * 1024)
    print(f"Bundled faster-whisper-tiny ready at {target} ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()
