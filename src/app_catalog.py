"""Local Windows application discovery. Spoken text is never a launch path."""
import difflib
import os
import re
from pathlib import Path


def key(name):
    return re.sub(r"[\s._-]+", " ", name.lower()).strip()


def candidates(query, apps, fuzzy=False):
    q = key(query)
    if not q:
        return []
    if query.lower() in apps:
        return [apps[query.lower()]]
    names = [(key(n), entry) for n, entry in apps.items()]
    exact = [v for n, v in names if n.replace(" ", "") == q.replace(" ", "")]
    if exact or len(q) < 2:
        return exact
    partial = [v for n, v in names if f" {q} " in f" {n} "]
    if partial or not fuzzy or len(q) < 4:
        return partial
    return [apps[n] for n in difflib.get_close_matches(query.lower(), list(apps), n=5, cutoff=.78)]


def registered():
    import winreg as reg
    base = r"Software\Microsoft\Windows\CurrentVersion\App Paths"
    for hive in (reg.HKEY_CURRENT_USER, reg.HKEY_LOCAL_MACHINE):
        for view in (reg.KEY_WOW64_64KEY, reg.KEY_WOW64_32KEY):
            try:
                with reg.OpenKey(hive, base, 0, reg.KEY_READ | view) as root:
                    for i in range(reg.QueryInfoKey(root)[0]):
                        try:
                            with reg.OpenKey(root, reg.EnumKey(root, i)) as sub:
                                value = reg.QueryValueEx(sub, None)[0]
                                if isinstance(value, str):
                                    yield os.path.expandvars(value.strip('"'))
                        except OSError:
                            continue
            except OSError:
                continue


def executable(path):
    p = Path(path)
    return (p.is_absolute() and not str(p).startswith("\\\\") and
            p.suffix.lower() == ".exe" and p.is_file())


def discover():
    import pythoncom
    from win32com.client import Dispatch
    from win32com.shell import shell as folders, shellcon
    apps, paths = {}, {}

    def add(name, launch, exe=""):
        name = name.strip()
        if not name or re.search(r"\b(uninstall\w*|remove|setup|readme|documentation|manual|license|help)\b", name, re.I):
            return
        if name.lower() not in apps:
            apps[name.lower()] = (name, launch)
            if exe:
                paths[launch] = os.path.normcase(exe)

    pythoncom.CoInitialize()
    try:
        try:
            shell = Dispatch("WScript.Shell")
        except Exception:
            shell = None
        for folder in (shellcon.CSIDL_PROGRAMS, shellcon.CSIDL_COMMON_PROGRAMS,
                       shellcon.CSIDL_DESKTOPDIRECTORY, shellcon.CSIDL_COMMON_DESKTOPDIRECTORY):
            try:
                directory = folders.SHGetFolderPath(0, folder, 0, 0)
                if not directory:
                    continue
                pattern = "**/*.lnk" if folder in (shellcon.CSIDL_PROGRAMS, shellcon.CSIDL_COMMON_PROGRAMS) else "*.lnk"
                for link in Path(directory).glob(pattern):
                    try:
                        exe = shell.CreateShortcut(str(link)).TargetPath if shell else ""
                        if not shell and pattern.startswith("**"):
                            add(link.stem, str(link))
                        if executable(exe):
                            add(link.stem, str(link), exe)
                    except Exception:
                        continue
            except Exception:
                continue
        try:
            namespace = Dispatch("Shell.Application").NameSpace("shell:AppsFolder")
            for item in namespace.Items():
                try:
                    appid = item.Path
                    if re.fullmatch(r"[\w.-]+![\w.-]+", appid):
                        add(item.Name, "shell:AppsFolder\\" + appid)
                    elif executable(appid):
                        add(item.Name, appid, appid)
                except Exception:
                    continue
        except Exception:
            pass
        for path in registered():
            if executable(path):
                add(Path(path).stem, path, path)
    finally:
        pythoncom.CoUninitialize()
    return apps, paths


def window_names(hwnd):
    """Use process metadata, never a browser tab or document title."""
    try:
        import win32process
        import win32api
        import psutil
        exe = psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1]).exe()
    except Exception:
        return "", set()
    names = set()
    try:
        for lang, cp in win32api.GetFileVersionInfo(exe, r"\VarFileInfo\Translation"):
            for field in ("FileDescription", "ProductName"):
                try:
                    name = win32api.GetFileVersionInfo(exe, f"\\StringFileInfo\\{lang:04x}{cp:04x}\\{field}")
                    if name:
                        names.add(key(name))
                except Exception:
                    continue
    except Exception:
        pass
    return os.path.normcase(exe), names


def store_id(hwnd):
    """Read the process AppUserModelID for packaged apps without inspecting titles."""
    import ctypes
    from ctypes import wintypes
    try:
        import win32process
        pid = win32process.GetWindowThreadProcessId(hwnd)[1]
        api = ctypes.WinDLL("kernel32")
        api.OpenProcess.restype = wintypes.HANDLE
        handle = api.OpenProcess(0x1000, False, pid)
        if handle:
            handle = wintypes.HANDLE(handle)
            try:
                size = wintypes.UINT(256)
                buf = ctypes.create_unicode_buffer(size.value)
                if api.GetApplicationUserModelId(handle, ctypes.byref(size), buf) == 0:
                    return "shell:AppsFolder\\" + buf.value
            finally:
                api.CloseHandle(handle)
    except (ImportError, AttributeError, OSError):
        pass
    return ""
