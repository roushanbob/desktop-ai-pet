"""Selection and verification for user windows and personal files. No cloud access."""
import os
import stat
import time
from pathlib import Path
from src import pc_plus

EXTENSIONS = set(".pdf .txt .csv .docx .xlsx .pptx .png .jpg .jpeg .mp3 .mp4 .md .webp .wav .gif .mov .mkv .rtf .odt .ods .odp".split())


def disabled(action):
    if action.kind in ("mouse", "button", "buttons"):
        return "Mouse and button automation is disabled."
    if action.kind == "manage_file" and action.target.partition("|")[0] not in ("copy","create folder"):
        return "Automatic move and rename are disabled."
    if action.kind == "limit":
        return action.label
    return ""


def regular(path):
    try:
        info = path.lstat()
        return not (stat.S_ISLNK(info.st_mode) or
                    getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except OSError:
        return False


def safe_file(path):
    return path.suffix.lower() in EXTENSIONS and regular(path) and path.is_file()


def find_files(query, folder="", roots=None):
    if roots is None:
        names = [folder] if folder else pc_plus.FOLDERS.values()
        roots = [Path.home()/name for name in names if name in pc_plus.FOLDERS.values()]
    q = query.strip().casefold()
    if not q:
        return []
    matches = []
    for root in roots:
        root = Path(root)
        if not regular(root) or not root.is_dir():
            continue
        try:
            candidates = list(root.iterdir())
        except OSError:
            continue
        for sub in list(candidates):
            if not sub.name.startswith(".") and regular(sub) and sub.is_dir():
                try:
                    candidates.extend(sub.iterdir())
                except OSError:
                    continue
        matches.extend(p for p in candidates if q in p.name.casefold() and safe_file(p))
    return sorted(matches, key=lambda p: (p.stem.casefold()!=q, str(p).casefold()))


def open_selected(path):
    if not safe_file(path) or not regular(path.parent) or not regular(path.parent.parent):
        return False, "File changed or no longer available."
    os.startfile(str(path))
    return True, f"Open request sent for {path.name}. Check the app."


def matching_windows(action, windows):
    from src import pc_control as pc
    if action.kind == "window":
        hint = action.target.partition("|")[2]
    elif action.kind in ("close_app","close_all","focus_app"):
        hint = action.target
    else:
        hint = ""
    if hint:
        from src import app_catalog
        if not app_catalog.key(hint):
            return []
        direct = [w for w in windows if pc._window_matches_app(w[1],w[2],hint)]
        if direct or action.kind=="close_all":
            return direct
        entries = app_catalog.candidates(hint, pc.scan_installed_apps())
        names = {app_catalog.key(hint)}
        paths = set()
        store = ""
        if len(entries)==1:
            display, launch = entries[0]
            names.add(app_catalog.key(display))
            if launch.startswith("shell:AppsFolder"):
                store = launch
            path = pc._APP_PATHS.get(launch)
            if path and Path(path).name.lower() not in ("update.exe","launcher.exe","explorer.exe","cmd.exe","rundll32.exe","python.exe","pythonw.exe","powershell.exe","chrome.exe","msedge.exe"):
                paths.add(path)
        matches = []
        for w in windows:
            if app_catalog.key(Path(w[2]).stem) in names:
                matches.append(w)
                continue
            path, metadata = app_catalog.window_names(w[0])
            if path in paths or names.intersection(metadata) or (store and app_catalog.store_id(w[0])==store):
                matches.append(w)
        return matches
    return [w for w in windows if not w[3]][:1]


def still_same(window):
    from src.pc_control import _list_user_windows
    return any(w[:3]==window[:3] for w in _list_user_windows())


def activate(window):
    import win32gui as gui
    hwnd = window[0]
    if not still_same(window):
        return False
    if gui.IsIconic(hwnd):
        gui.ShowWindow(hwnd,9)
    if gui.GetForegroundWindow()!=hwnd:
        gui.SetForegroundWindow(hwnd)
    return gui.GetForegroundWindow()==hwnd


def operate(window, action):
    import win32gui as gui
    hwnd = window[0]
    if not still_same(window):
        return False, "Window changed. Please try again."
    if action.kind=="focus_app":
        return (True,"Window focused.") if activate(window) else (False,"Could not focus window.")
    verb = "close" if action.kind in ("close_app","close_all") else action.target.partition("|")[0]
    if verb=="close":
        gui.PostMessage(hwnd,0x0010,0,0)
        for _ in range(10):
            if not gui.IsWindow(hwnd):
                return True, "Selected window closed."
            time.sleep(.08)
        return False, "Window still open. Check for a save prompt."
    gui.ShowWindow(hwnd, {"minimize":6, "maximize":3}[verb])
    success = gui.IsIconic(hwnd) if verb=="minimize" else gui.GetWindowPlacement(hwnd)[1]==3
    return (True,verb.title()+"d window.") if success else (False,"Window change not verified.")


def key_action(window, action, blocked_apps):
    import win32gui as gui
    from src import dictation_ui as editor, pc_control as pc, privacy
    hwnd, title, app, _ = window
    terms = privacy.PRIVATE + tuple(s.strip().lower() for s in blocked_apps.splitlines() if s.strip())
    if not app or any(term in (app+" "+title).lower() for term in terms):
        return False, "Private or blocked window. No input sent."
    typing = action.kind=="type_text"
    key = action.target
    if not typing and (key.endswith("_tab") or key=="back") and app.lower() not in (
            "chrome.exe","msedge.exe","brave.exe","firefox.exe","opera.exe","vivaldi.exe"):
        return False, "Select a browser window first."
    if not activate(window):
        return False, "Could not focus the selected window."
    target = editor.focus()
    if not target or target[0]!=hwnd or editor.modifiers():
        return False, "Focus changed or modifier held. No input sent."
    if typing or key in ("paste","delete_word","newline"):
        # Conservative Win32 check. Unsupported custom fields fail closed.
        field = target[1]
        cls = gui.GetClassName(field).lower()
        style = gui.GetWindowLong(field,-16)
        if not (cls=="edit" or cls.startswith("richedit")) or style & (0x20|0x800) or not gui.IsWindowEnabled(field):
            return False, "Select an editable text field in Notepad. No text sent."
    if not still_same(window) or editor.focus()!=target or gui.GetForegroundWindow()!=hwnd or editor.modifiers():
        return False, "Focus changed. Please try again."
    if typing:
        if editor.insert(key, target):
            return True, "Text sent to "+app+". Check the field."
        return False, "Windows could not send the full text."
    return pc._execute_hotkey(key)
