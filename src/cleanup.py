"""Remove only DesktopPetAI-owned state for the current Windows user."""
import os
import stat
from pathlib import Path

APP = "DesktopPetAI"
FILES = ("settings.json","settings.tmp","learned_commands.json","last-benchmark.json","brain.db","brain.db-wal","brain.db-shm")
FOLDERS = ("skins","whisper_models","wakeword_models","voice_temp","logs","cache")
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def linked(p):
    info = p.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info,"st_file_attributes",0) & 0x400)


def remove_tree(folder, root):
    # Never follow links, junctions or mounted directories to user files.
    if linked(folder):
        if folder.is_symlink():
            folder.unlink()
        else:
            folder.rmdir()
        return
    if folder.resolve(strict=True).parent != root or not folder.is_dir():
        raise ValueError("Unexpected storage path: "+folder.name)
    for child in folder.iterdir():
        if linked(child):
            if child.is_symlink() or not child.is_dir():
                child.unlink()
            else:
                child.rmdir()
        elif child.is_dir():
            remove_tree(child,folder)
        else:
            try:
                child.unlink()
            except PermissionError:
                if child.stat().st_nlink != 1:
                    raise
                child.chmod(stat.S_IWRITE)
                child.unlink()
    folder.rmdir()


def clean_profile(appdata):
    parent=Path(appdata)
    if not parent.is_absolute() or parent==Path(parent.anchor):
        raise ValueError("Invalid Windows profile path")
    root=parent.resolve(strict=True)/APP
    try:
        if linked(root) or not root.is_dir():
            raise ValueError("Unexpected DesktopPetAI profile. Check the folder manually.")
    except FileNotFoundError:
        return
    for name in FILES:
        (root/name).unlink(missing_ok=True)
    for name in FOLDERS:
        path=root/name
        try:
            path.lstat()
        except FileNotFoundError:
            continue
        remove_tree(path,root)
    if not any(root.iterdir()):
        root.rmdir()


def clean_startup(reg):
    for subkey in (RUN,r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"):
        try:
            with reg.OpenKey(reg.HKEY_CURRENT_USER,subkey,0,reg.KEY_SET_VALUE) as key:
                reg.DeleteValue(key,APP)
        except FileNotFoundError:
            pass


def cleanup():
    if os.name!="nt" or not os.environ.get("APPDATA"):
        raise ValueError("Windows AppData is unavailable.")
    import winreg
    clean_startup(winreg)
    clean_profile(os.environ["APPDATA"])
