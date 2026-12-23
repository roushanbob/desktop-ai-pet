"""Validated local WebP skin packs."""
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image
from src.companion import SKINS, STATES
from src.config import get_resource_path, get_settings_path


def folder():
    return get_settings_path().parent / "skins"


def options():
    try:
        return list(SKINS) + sorted("Local · "+p.name for p in folder().iterdir()
                                    if p.is_dir() and (p/"idle.webp").is_file())
    except OSError:
        return list(SKINS)


def path(skin, state):
    if skin in SKINS[1:]:
        candidate = get_resource_path(f"assets/skins/{skin}/{state}.webp")
    elif skin.startswith("Local · ") and skin in options():
        candidate = folder()/skin[8:]/(state+".webp")
        if not candidate.is_file():
            candidate = candidate.with_name("idle.webp")
    else:
        candidate = None
    if candidate and candidate.is_file():
        return candidate
    return get_resource_path(f"assets/pet_{state}.webp")


def install(source, root=None):
    source = Path(source)
    dest = root or folder()
    dest.mkdir(parents=True, exist_ok=True)
    if not source.name or (dest/source.name).exists():
        raise ValueError("Choose a folder with a new name.")
    with TemporaryDirectory(dir=dest) as tmp:
        staged = Path(tmp)/"pack"
        staged.mkdir()
        for state in STATES:
            file = source/(state+".webp")
            if not file.exists() and state != "idle":
                continue
            if not file.is_file() or file.stat().st_size>4*1024**2:
                raise ValueError("Include idle.webp. Maximum 4 MiB per file.")
            with Image.open(file, formats=["WEBP"]) as im:
                if im.width!=im.height or im.width>512 or im.n_frames>32:
                    raise ValueError("Use square WebP files up to 512 pixels and 32 frames.")
                frames, delays = [], []
                for index in range(im.n_frames):
                    im.seek(index)
                    frames.append(im.convert("RGBA"))
                    delays.append(max(50, min(3000, im.info.get("duration",100))))
                frames[0].save(staged/file.name,save_all=True,append_images=frames[1:],
                               duration=delays,loop=0,lossless=True)
        staged.rename(dest/source.name)
    return "Local · "+source.name
