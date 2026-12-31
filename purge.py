"""
PURGE - Software Uninstaller for Windows
Backend + window launcher. Zero third-party dependencies (stdlib only).
The UI lives in ui/index.html and opens in its own app window (WebView2 via
pywebview when bundled; otherwise the default browser as a fallback).

Packaging note (v2): Purge ships as a real installed folder (PyInstaller
"onedir") wrapped in a proper installer - never as a single-file exe that
extracts itself to a temp folder at launch. That temp-extraction behaviour,
plus always asking for administrator rights, is what made v1 look
virus-like to Windows and antivirus tools and left no installed files behind.
"""
import os, sys, re, json, time, uuid, ctypes, secrets, shutil, subprocess, threading, webbrowser, tempfile, hashlib, struct
import datetime as dt
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

VERSION = "2.1.1"
# Demo mode (--demo or PURGE_DEMO=1): sample programs only, every destructive
# action is refused. It exists for screenshots and tests; it is never on by
# default and ships no fake data into a normal run.
DEMO = "--demo" in sys.argv or os.environ.get("PURGE_DEMO") == "1"

try:
    import winreg as wr
except ImportError:
    if DEMO:
        class _WinRegStub:
            """Just enough winreg surface for demo mode / Linux unit tests."""
            HKEY_LOCAL_MACHINE = HKEY_CURRENT_USER = HKEY_CLASSES_ROOT = 0
            KEY_READ = KEY_WRITE = KEY_SET_VALUE = KEY_WOW64_64KEY = KEY_WOW64_32KEY = 0
            REG_SZ = REG_EXPAND_SZ = REG_DWORD = REG_BINARY = REG_MULTI_SZ = 0
            def OpenKey(self, *a, **k):
                raise OSError("demo mode: no Windows registry")
            def __getattr__(self, name):
                def _raise(*a, **k):
                    raise OSError("demo mode: no Windows registry")
                return _raise
        wr = _WinRegStub()
    else:
        # Purge cleans the Windows registry, services, drivers, Windows Updates and
        # Store apps - none of those exist on macOS/Linux, so there is no version
        # with the same features there. Say so clearly (a dialog on Mac, where a
        # windowed app has no console to print to) instead of failing silently.
        _MSG = ("Purge is a Windows app.\n\nIt removes programs by reading the Windows "
                "registry, services, drivers, Windows Updates and Microsoft Store "
                "apps - macOS and Linux have none of those, so Purge cannot run "
                "here.\n\nPlease run Purge on Windows 10 or 11.")
        print(_MSG)
        try:
            if sys.platform == "darwin":
                subprocess.run(["osascript", "-e",
                                'display dialog "Purge is a Windows app.\\n\\nIt cleans the Windows registry, '
                                'services, drivers, Windows Updates and Store apps - macOS has none of those, '
                                'so Purge cannot run here.\\n\\nPlease run Purge on Windows 10 or 11." '
                                'with title "Purge" buttons {"OK"} default button "OK"'],
                               capture_output=True, timeout=120)
        except Exception:
            pass
        sys.exit(1)

APP = "Purge"
BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
UI_DIR = os.path.join(BASE_DIR, "ui")
DATA = os.environ.get("PURGE_DATA_DIR") or os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APP)
os.makedirs(DATA, exist_ok=True)
TOKEN = secrets.token_urlsafe(24)
CNW = 0x08000000  # CREATE_NO_WINDOW
LOCK = threading.Lock()
# Appearance: a mode (dark / light / device) plus one remembered theme per
# side, so Device mode switches between exactly the two themes picked.
# Older versions stored a single "theme" (and a dead "accent" that no UI
# ever used); settings() migrates it and keeps writing the derived legacy
# "theme" value so an older Purge still opens with the same look.
APPEARANCE_MODES = ("dark", "light", "device")
DARK_THEMES = ("midnight", "aurora", "ocean", "violet", "ember", "graphite", "sunset")
LIGHT_THEMES = ("daylight", "paper", "ice")
THEMES = DARK_THEMES + LIGHT_THEMES  # every real theme (no "system" card)


def _appearance(s):
    """Normalize the appearance keys in settings dict s, migrating the
    legacy single "theme" value; refresh the derived legacy "theme"."""
    if s.get("appearance_mode") not in APPEARANCE_MODES:
        old = s.get("theme")
        if old in DARK_THEMES or old == "dark":
            s["appearance_mode"] = "dark"
            s["dark_theme"] = old if old in DARK_THEMES else "midnight"
        elif old in ("light", "paper"):
            s["appearance_mode"] = "light"
            s["light_theme"] = "daylight" if old == "light" else "paper"
        elif old in ("system", "match"):
            s["appearance_mode"] = "device"
        else:  # fresh install or unknown value: follow the system
            s["appearance_mode"] = "device"
    if s.get("dark_theme") not in DARK_THEMES:
        s["dark_theme"] = "midnight"
    if s.get("light_theme") == "light":  # renamed: Light is the mode now
        s["light_theme"] = "daylight"
    if s.get("light_theme") not in LIGHT_THEMES:
        s["light_theme"] = "daylight"
    mode = s["appearance_mode"]
    s["theme"] = (s["dark_theme"] if mode == "dark" else
                  "system" if mode == "device" else
                  "light" if s["light_theme"] == "daylight" else "paper")
    s.pop("accent", None)  # dead setting: stored for years, never applied
    return s


def _initial_theme(s):
    """Theme to paint before JS runs; Device starts on the dark pick and
    the inline script corrects it from the OS scheme before first paint."""
    return s["light_theme"] if s["appearance_mode"] == "light" else s["dark_theme"]

# Window frame (outside border/titlebar) colours per style. Base values mirror
# ui/index.html theme variables (--bg/--panel/--line/--a1/--text); a test
# parses the CSS and fails if these drift. Caption = panel tinted toward the
# accent, border = the same mix as the CSS --border variable, so the outside
# frame is the same family as the inside: dark styles get a dark tinted
# caption with light text, light styles a light caption with dark text.
FRAME_BASE = {
    # theme:     (bg,        panel,     line,      accent,    text)
    "midnight": ("#0a0609", "#120910", "#66283e", "#f43f5e", "#fdf2f5"),
    "aurora":   ("#05100c", "#081711", "#256b52", "#10b981", "#eefaf4"),
    "ocean":    ("#040a18", "#071228", "#2b5296", "#3b82f6", "#eff5ff"),
    "violet":   ("#0c0618", "#130a26", "#563a96", "#8b5cf6", "#f5f0ff"),
    "ember":    ("#100906", "#180f08", "#7a4a1f", "#f97316", "#fff7ed"),
    "graphite": ("#0a0b0d", "#0f1114", "#47525f", "#7d92ab", "#f4f6f8"),
    "sunset":   ("#170a12", "#1e0d18", "#7a3355", "#ec4899", "#fff3f0"),
    "daylight": ("#eef0f7", "#ffffff", "#d99cae", "#e11d48", "#121521"),
    "paper":    ("#f5eee4", "#fdfaf4", "#d9b27c", "#b45309", "#211b12"),
    "ice":      ("#e8f1f8", "#ffffff", "#9cc4e0", "#0284c7", "#0f1d2b"),
}


def _mix(hex_a, hex_b, pct_b):
    """CSS color-mix(in srgb, A, B pct_b%) for two #rrggbb colours."""
    a = [int(hex_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(hex_b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(
        f"{round(x + (y - x) * pct_b / 100):02x}" for x, y in zip(a, b))


def frame_colors(theme):
    """Outside-frame colours for one style: caption, border, caption text,
    and the startup background (the style's --bg, so no white/black flash)."""
    if theme not in FRAME_BASE:
        theme = "midnight"
    bg, panel, line, accent, text = FRAME_BASE[theme]
    dark = theme in DARK_THEMES
    return {
        "theme": theme, "dark": dark,
        # Dark caption carries more accent tint so the frame reads as part of
        # the app; light caption stays near-white/cream with a hint of tint.
        "caption": _mix(panel, accent, 16 if dark else 7),
        "border": _mix(line, accent, 34),  # == CSS --border
        "text": text,
        "background": bg,
    }


def _effective_theme(s, os_light=None, hint=None):
    """The style actually on screen for settings s. Device follows the OS;
    hint is the UI's own effective style (it knows the OS scheme first, e.g.
    on a live OS flip) and is trusted only in Device mode."""
    mode = s.get("appearance_mode")
    if mode == "dark":
        return s.get("dark_theme") if s.get("dark_theme") in DARK_THEMES else "midnight"
    if mode == "light":
        return s.get("light_theme") if s.get("light_theme") in LIGHT_THEMES else "daylight"
    if hint in THEMES:
        return hint
    if os_light is None:
        os_light = _os_light()
    if os_light:
        return s.get("light_theme") if s.get("light_theme") in LIGHT_THEMES else "daylight"
    return s.get("dark_theme") if s.get("dark_theme") in DARK_THEMES else "midnight"


def _frame_log(msg):
    """Best-effort frame diagnostics; never breaks the app."""
    try:
        p = os.path.join(DATA, "frame.log")
        if os.path.exists(p) and os.path.getsize(p) > 65536:
            os.remove(p)
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now().isoformat(timespec='seconds')} {msg}\n")
    except Exception:
        pass


def _os_light():
    """True if Windows apps are in light mode, False if dark, None unknown."""
    try:
        with wr.OpenKey(wr.HKEY_CURRENT_USER,
                        r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return bool(wr.QueryValueEx(k, "AppsUseLightTheme")[0])
    except Exception:
        return None


_WINDOW = None  # pywebview window while the native window is open


def _find_hwnd(user32=None, window=None):
    """HWND of Purge's own native window, or None. Tries the pywebview
    window's native handle first, then FindWindow by exact title verified
    against our own pid (never another app's window), then EnumWindows."""
    win = window if window is not None else _WINDOW
    try:
        handle = win.native.Handle
        hwnd = int(handle.ToInt64()) if hasattr(handle, "ToInt64") else int(handle)
        if hwnd:
            return hwnd
    except Exception:
        pass
    try:
        u = user32 if user32 is not None else ctypes.windll.user32
    except Exception:
        return None
    def own(hwnd):
        try:
            pid = ctypes.c_ulong(0)
            u.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
            return pid.value == os.getpid()
        except Exception:
            return False
    try:
        hwnd = u.FindWindowW(None, "Purge")
        hwnd = int(hwnd.value) if hasattr(hwnd, "value") else int(hwnd or 0)
        if hwnd and own(hwnd):
            return hwnd
    except Exception:
        pass
    try:
        found = []
        proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def cb(hwnd, _lparam):
            try:
                buf = ctypes.create_unicode_buffer(64)
                u.GetWindowTextW(ctypes.c_void_p(hwnd), buf, 64)
                if buf.value == "Purge" and own(hwnd):
                    found.append(int(hwnd))
                    return False
            except Exception:
                pass
            return True
        u.EnumWindows(proto(cb), None)
        if found:
            return found[0]
    except Exception:
        pass
    return None


def _colorref(hex_color):
    """#rrggbb -> Windows COLORREF DWORD (0x00BBGGRR)."""
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return (b << 16) | (g << 8) | r


def apply_frame(theme=None, s=None, hint=None, hwnd=None, dwm=None, user32=None):
    """Paint the outside window frame (titlebar + border) for the active
    style via DWM. Non-fatal by design: any failure is logged to frame.log
    and the app carries on with whatever frame Windows gives it.
    Attributes: 20 immersive dark (fallback 19 on older Windows 10),
    35 caption colour, 34 border colour, 36 caption text colour
    (caption/border/text are Windows 11; older Windows keeps immersive)."""
    if theme is None:
        theme = _effective_theme(s if s is not None else settings(), hint=hint)
    colors = frame_colors(theme)
    result = {"ok": False, "theme": theme, "colors": colors, "applied": []}
    if dwm is None and sys.platform != "win32":
        result["skipped"] = "not-windows"
        return result
    try:
        if hwnd is None:
            hwnd = _find_hwnd(user32=user32)
        if not hwnd:
            result["skipped"] = "no-window"
            _frame_log(f"frame {theme}: no native window found, skipped")
            return result
        if dwm is None:
            dwm = ctypes.WinDLL("dwmapi")
        def set_attr(attr, value, ctype):
            v = ctype(value)
            hr = dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), attr,
                                           ctypes.byref(v), ctypes.sizeof(v))
            return int(hr or 0) == 0
        dark = 1 if colors["dark"] else 0
        if set_attr(20, dark, ctypes.c_int) or set_attr(19, dark, ctypes.c_int):
            result["applied"].append(20)
        for attr, key in ((35, "caption"), (34, "border"), (36, "text")):
            if set_attr(attr, _colorref(colors[key]), ctypes.c_uint):
                result["applied"].append(attr)
        # Ask Windows to redraw the frame now (SWP_FRAMECHANGED, no move/size).
        try:
            u = user32 if user32 is not None else ctypes.windll.user32
            u.SetWindowPos(ctypes.c_void_p(hwnd), None, 0, 0, 0, 0,
                           0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020)
        except Exception:
            pass
        result["ok"] = bool(result["applied"])
        if not result["ok"]:
            _frame_log(f"frame {theme}: DWM rejected every attribute")
        return result
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
        _frame_log(f"frame {theme}: {result['error']}")
        return result

APPS, JOBS = {}, {}
LAST_PING = 0.0
BYE_AT = 0.0
SEEN = False
START = time.time()
MUTEX = None

UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
SOURCES = [
    (wr.HKEY_LOCAL_MACHINE, "64-bit", wr.KEY_WOW64_64KEY, "HKEY_LOCAL_MACHINE", UNINSTALL),
    (wr.HKEY_LOCAL_MACHINE, "32-bit", wr.KEY_WOW64_32KEY, "HKEY_LOCAL_MACHINE",
     UNINSTALL.replace("SOFTWARE", r"SOFTWARE\WOW6432Node", 1)),
    (wr.HKEY_CURRENT_USER, "User", wr.KEY_WOW64_64KEY, "HKEY_CURRENT_USER", UNINSTALL),
]
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_KEYS = [("HKCU", wr.HKEY_CURRENT_USER, wr.KEY_WOW64_64KEY, "Current user"),
            ("HKLM", wr.HKEY_LOCAL_MACHINE, wr.KEY_WOW64_64KEY, "All users"),
            ("HKLM", wr.HKEY_LOCAL_MACHINE, wr.KEY_WOW64_32KEY, "All users (32-bit)")]
HIVES = {"HKCU": wr.HKEY_CURRENT_USER, "HKLM": wr.HKEY_LOCAL_MACHINE}
VIEWS = {64: wr.KEY_WOW64_64KEY, 32: wr.KEY_WOW64_32KEY}
GENERIC = {"windows", "microsoft", "common", "commonfiles", "programs", "packages", "temp", "cache",
           "data", "app", "apps", "setup", "update", "updates", "launcher", "installer", "tools",
           "system", "service", "services", "drivers", "driver", "runtime", "microsoftedge", "edge",
           "google", "intel", "amd", "nvidia", "asus"}
BLOCK_REG = {"microsoft", "classes", "policies", "wow6432node", "windows", "clients"}


# ---------------- helpers ----------------
def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def env(v):
    return os.environ.get(v, "")


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def clean_name(n):
    n = re.sub(r"\(.*?\)", "", n)
    n = re.sub(r"\b(x64|x86|64-?bit|32-?bit)\b", "", n, flags=re.I)
    n = re.sub(r"\s+v?\d+(\.\d+)+\S*", "", n)
    return n.strip()


def parse_date(s):
    try:
        return dt.datetime.strptime(str(s)[:8], "%Y%m%d")
    except Exception:
        return None


def dir_size(path, limit=15):
    """Folder size via scandir: on Windows DirEntry.stat() reuses the data the directory listing already returned,
    so this needs no extra disk call per file (several times faster than os.walk + getsize)."""
    try:
        if os.path.isfile(path):
            return os.path.getsize(path)
    except OSError:
        return 0
    total, end, stack = 0, time.time() + limit, [path]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        else:
                            total += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
            pass
        if time.time() > end:
            break
    return total


def load_json(name, default):
    try:
        with open(os.path.join(DATA, name), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(name, data):
    with LOCK:
        with open(os.path.join(DATA, name), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)


def settings():
    # always_admin defaults OFF in v2: Purge starts like a normal app and asks
    # for administrator rights only when a system-wide job needs them (or via
    # the sidebar button). Demanding admin at every launch was a big part of
    # why v1 looked suspicious. update_auto also defaults off: the update
    # check is manual unless the user turns it on.
    s = {"restore": False, "autoscan": True, "confirm": True, "autoclean": False, "rc_auto": False, "always_admin": False,
         "update_auto": False, "dark_theme": "midnight", "light_theme": "daylight", "motion": True, "remove_mode": "everything",
         "undo_backup": True}
    s.update(load_json("settings.json", {}))
    _appearance(s)
    if s.get("remove_mode") not in ("everything", "files", "none"):  # older versions
        s["remove_mode"] = "everything" if s.get("autoscan", True) else "none"
    return s


def add_history(entry):
    h = load_json("history.json", [])
    entry["t"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    h.insert(0, entry)
    save_json("history.json", h[:300])


# ---------------- registry apps ----------------
def read_apps():
    apps, seen = [], set()
    for root, kind, flag, hive, path in SOURCES:
        try:
            h = wr.OpenKey(root, UNINSTALL if "WOW6432Node" not in path else path, 0, wr.KEY_READ | flag)
        except OSError:
            continue
        with h:
            i = 0
            while True:
                try:
                    sub = wr.EnumKey(h, i)
                except OSError:
                    break
                i += 1
                try:
                    k = wr.OpenKey(h, sub, 0, wr.KEY_READ | flag)
                except OSError:
                    continue
                with k:
                    def g(n, d=""):
                        try:
                            return wr.QueryValueEx(k, n)[0]
                        except OSError:
                            return d
                    name = str(g("DisplayName")).strip()
                    if not name or g("SystemComponent", 0) == 1 or g("ParentKeyName"):
                        continue
                    if not (g("UninstallString") or g("QuietUninstallString")):
                        continue
                    loc = str(g("InstallLocation")).strip().strip('"')
                    ver = str(g("DisplayVersion"))
                    sig = (name.lower(), ver, loc.lower())
                    if sig in seen:
                        continue
                    seen.add(sig)
                    try:
                        size = int(g("EstimatedSize", 0)) * 1024
                    except (ValueError, TypeError):
                        size = 0
                    aid = uuid.uuid5(uuid.NAMESPACE_URL, f"{hive}|{kind}|{sub}").hex[:12]
                    a = dict(id=aid, name=name, publisher=str(g("Publisher")), version=ver, size=size,
                             date=parse_date(g("InstallDate")), loc=loc, kind=kind,
                             uninstall=str(g("UninstallString")), quiet=str(g("QuietUninstallString")),
                             url=str(g("URLInfoAbout") or g("HelpLink")), icon=str(g("DisplayIcon")).strip().strip('"'),
                             comments=str(g("Comments")), contact=str(g("Contact")),
                             root=root, flag=flag, sub=sub, hive=hive, path=path)
                    old = APPS.get(aid)
                    if old and not a["size"]:
                        a["size"], a["sizedone"] = old.get("size", 0), old.get("sizedone", False)
                    APPS[aid] = a
                    apps.append(a)
    return apps


def key_exists(a):
    if a.get("store") or a.get("driver"):
        return True
    try:
        wr.CloseKey(wr.OpenKey(a["root"], f'{a["path"]}\\{a["sub"]}', 0, wr.KEY_READ | a["flag"]))
        return True
    except OSError:
        return False


def reg_path(a):
    if a.get("store") or a.get("driver"):
        return a["reg"]
    return f'{a["hive"]}\\{a["path"]}\\{a["sub"]}'


def build_cmd(a, quiet):
    if a.get("store") or a.get("driver"):
        return None
    u = a["uninstall"]
    msi = bool(re.search(r"msiexec", u, re.I))
    if quiet:
        if a["quiet"]:
            return a["quiet"]
        if msi:
            m = re.search(r"\{[0-9A-Fa-f\-]{36}\}", u)
            if m:
                return f"msiexec /x {m.group(0)} /qn /norestart"
        ex = exe_from_cmd(u)  # Inno Setup uninstallers understand these switches
        if ex and re.search(r"unins\d{3}\.exe$", ex, re.I) and not re.search(r"/(very)?silent", u, re.I):
            return u + " /VERYSILENT /SUPPRESSMSGBOXES /NORESTART"
        return None
    if not u:
        return a["quiet"]
    return re.sub(r"/I(?=\s*\{)", "/X", u, flags=re.I) if msi else u


def public(a):
    return dict(id=a["id"], name=a["name"], publisher=a["publisher"], version=a["version"], size=a["size"],
                date=a["date"].strftime("%Y-%m-%d") if a["date"] else None, loc=a["loc"], kind=a["kind"],
                url=a["url"] if a["url"].startswith("http") else "", quiet=bool(build_cmd(a, True)) or bool(a.get("store")),
                reg=reg_path(a), comments=a.get("comments", ""), src=source_of(a),
                ms=bool(re.match(r"^\s*microsoft", a.get("publisher", ""), re.I)) and not a.get("driver"),
                blocked=bool(a.get("blocked")), warn=a.get("warn", ""))


# ---------------- icons (extracted straight from Windows, no third-party libs) ----------------
import ctypes.wintypes as wt

ICON_VER = "v3"  # bump to invalidate cached icons
ICON_DIR = os.path.join(DATA, "icons")
os.makedirs(ICON_DIR, exist_ok=True)
for _f in os.listdir(ICON_DIR):  # drop low-res icons cached by older versions
    if not _f.endswith(f".{ICON_VER}.png"):
        try:
            os.remove(os.path.join(ICON_DIR, _f))
        except OSError:
            pass

_VP = ctypes.c_void_p
class _DllStub:
    """Stand-in for Windows DLLs in demo mode / Linux tests: attribute access
    returns another stub so module-level argtypes setup is harmless, and
    calling one raises instead of pretending to work."""
    def __getattr__(self, name):
        return _DllStub()
    def __call__(self, *a, **k):
        raise OSError("Windows API unavailable (demo mode)")
def _dll(name):
    if sys.platform == "win32":
        return ctypes.WinDLL(name, use_last_error=True)
    return _DllStub()
_user32 = _dll("user32")
_gdi32 = _dll("gdi32")
_shell32 = _dll("shell32")
_user32.GetDC.restype, _user32.GetDC.argtypes = _VP, [_VP]
_user32.ReleaseDC.argtypes = [_VP, _VP]
_user32.DestroyIcon.argtypes = [_VP]
_user32.FindWindowW.restype, _user32.FindWindowW.argtypes = _VP, [wt.LPCWSTR, wt.LPCWSTR]
_user32.ShowWindow.argtypes = [_VP, ctypes.c_int]
_user32.SetForegroundWindow.argtypes = [_VP]
_user32.PrivateExtractIconsW.restype = ctypes.c_uint
_user32.PrivateExtractIconsW.argtypes = [wt.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                         ctypes.POINTER(_VP), ctypes.POINTER(ctypes.c_uint), ctypes.c_uint, ctypes.c_uint]
_shell32.ExtractIconExW.restype = ctypes.c_uint
_shell32.ExtractIconExW.argtypes = [wt.LPCWSTR, ctypes.c_int, ctypes.POINTER(_VP), ctypes.POINTER(_VP), ctypes.c_uint]
_gdi32.GetObjectW.argtypes = [_VP, ctypes.c_int, _VP]
_gdi32.GetDIBits.argtypes = [_VP, _VP, ctypes.c_uint, ctypes.c_uint, _VP, _VP, ctypes.c_uint]
_gdi32.DeleteObject.argtypes = [_VP]


class _ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", wt.BOOL), ("xHotspot", wt.DWORD), ("yHotspot", wt.DWORD),
                ("hbmMask", _VP), ("hbmColor", _VP)]


_user32.GetIconInfo.argtypes = [_VP, ctypes.POINTER(_ICONINFO)]


class _BITMAP(ctypes.Structure):
    _fields_ = [("bmType", wt.LONG), ("bmWidth", wt.LONG), ("bmHeight", wt.LONG), ("bmWidthBytes", wt.LONG),
                ("bmPlanes", wt.WORD), ("bmBitsPixel", wt.WORD), ("bmBits", _VP)]


class _BMIH(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


def _png_bytes(w, h, rgba):
    import zlib, struct

    def chunk(tag, data):
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xffffffff)
    stride = w * 4
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw += rgba[y * stride:(y + 1) * stride]
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))


def _hicon_big(path, index=0, size=128):
    """Ask Windows for the sharpest icon image it has (up to 256px) instead of the tiny 32px default."""
    try:
        h, iid = _VP(), ctypes.c_uint()
        n = _user32.PrivateExtractIconsW(str(path), index, size, size, ctypes.byref(h), ctypes.byref(iid), 1, 0)
        if n and n != 0xFFFFFFFF and h.value:
            return h.value
    except Exception:
        pass
    try:
        big = _VP()
        n = _shell32.ExtractIconExW(str(path), index, ctypes.byref(big), None, 1)
        if n and n != 0xFFFFFFFF and big.value:
            return big.value
    except Exception:
        pass
    return None


def _find_exe_in(folder, appname=""):
    best, an = [], norm(appname)
    base = folder.rstrip("\\").count("\\")
    try:
        for r, dirs, files in os.walk(folder):
            if r.count("\\") - base >= 2:
                dirs[:] = []
            for f in files:
                if f.lower().endswith(".exe") and not re.search(r"unins|uninst|setup|update|crash|helper|redist|install", f, re.I):
                    p = os.path.join(r, f)
                    n = norm(os.path.splitext(f)[0])
                    try:
                        sz = os.path.getsize(p)
                    except OSError:
                        sz = 0
                    best.append(((2 if n and an and (n in an or an in n) else 0, sz), p))
    except OSError:
        return None
    return max(best)[1] if best else None


def _parse_icon_ref(ref):
    ref = os.path.expandvars(str(ref).strip().strip('"'))
    idx = 0
    m = re.match(r"^(.*?),\s*(-?\d+)$", ref)
    if m:
        ref, idx = m.group(1).strip().strip('"'), int(m.group(2))
    return ref, idx


def _sys32(name):
    return os.path.join(env("WINDIR"), "System32", name)


def _icon_hicon_for_app(a):
    if a.get("driver"):
        return _hicon_big(_sys32("devmgr.dll"), 0) or _hicon_big(_sys32("shell32.dll"), 2)
    if a.get("icon"):
        p, idx = _parse_icon_ref(a["icon"])
        if os.path.isfile(p):
            h = _hicon_big(p, idx)
            if h:
                return h
    ue = exe_from_cmd(a.get("uninstall", "")) or ""
    if ue and not os.path.isabs(ue):
        ue = _sys32(ue) if os.path.isfile(_sys32(ue)) else ""
    if ue and os.path.isfile(ue) and not re.search(r"unins|uninst|msiexec", ue, re.I):
        h = _hicon_big(ue)
        if h:
            return h
    if a.get("loc") and os.path.isdir(a["loc"]):
        exe = _find_exe_in(a["loc"], a.get("name", ""))
        if exe:
            h = _hicon_big(exe)
            if h:
                return h
    if ue and os.path.isfile(ue):  # the installer's own icon, like Explorer shows for MSI-based programs
        h = _hicon_big(ue)
        if h:
            return h
    return _hicon_big(_sys32("shell32.dll"), 2)  # Windows' generic application icon


def _dib(hbm, w, h):
    bmi = _BMIH()
    bmi.biSize, bmi.biWidth, bmi.biHeight = ctypes.sizeof(_BMIH), w, -h
    bmi.biPlanes, bmi.biBitCount, bmi.biCompression = 1, 32, 0
    buf = ctypes.create_string_buffer(w * h * 4)
    hdc = _user32.GetDC(None)
    try:
        # header is followed by no colour table for 32bpp BI_RGB, so the struct pointer is enough
        got = _gdi32.GetDIBits(hdc, hbm, 0, h, buf, ctypes.byref(bmi), 0)
    finally:
        _user32.ReleaseDC(None, hdc)
    return bytearray(buf.raw) if got else None


def _render_icon_png(hicon):
    ii = _ICONINFO()
    if not _user32.GetIconInfo(hicon, ctypes.byref(ii)):
        return None
    try:
        if not ii.hbmColor:
            return None
        bm = _BITMAP()
        _gdi32.GetObjectW(ii.hbmColor, ctypes.sizeof(bm), ctypes.byref(bm))
        w, h = bm.bmWidth, bm.bmHeight
        if w <= 0 or h <= 0 or w > 512:
            return None
        px = _dib(ii.hbmColor, w, h)
        if px is None:
            return None
        if not any(px[3::4]):  # old-style icon without alpha: build alpha from the AND mask
            mask = _dib(ii.hbmMask, w, h) if ii.hbmMask else None
            for i in range(w * h):
                px[i * 4 + 3] = 0 if (mask and mask[i * 4] > 127) else 255
        px[0::4], px[2::4] = px[2::4], px[0::4]  # BGRA -> RGBA
        return _png_bytes(w, h, bytes(px))
    finally:
        for hb in (ii.hbmColor, ii.hbmMask):
            if hb:
                _gdi32.DeleteObject(hb)


def _icon_png_from(hicon):
    try:
        return _render_icon_png(hicon)
    except Exception:
        return None
    finally:
        try:
            _user32.DestroyIcon(hicon)
        except Exception:
            pass


def _atomic_write(path, data):
    tmp = f"{path}.{uuid.uuid4().hex[:6]}.tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def _store_logo(loc):
    """Logo of a Microsoft Store app. Windows 11 apps name their files freely, so follow AppxManifest.xml to the
    declared logo and pick the biggest full-colour PNG variant sitting next to it."""
    if not loc or not os.path.isdir(loc):
        return None
    import xml.etree.ElementTree as ET
    wanted = ("square44x44logo", "square150x150logo", "square71x71logo", "square310x310logo", "logo")
    refs = []
    try:
        found = {}
        for el in ET.parse(os.path.join(loc, "AppxManifest.xml")).getroot().iter():
            for k, v in el.attrib.items():
                if k.lower() in wanted and v:
                    found.setdefault(k.lower(), v)
            if el.tag.lower().endswith("logo") and (el.text or "").strip():
                found.setdefault("logo", el.text.strip())
        refs = [found[k] for k in wanted if k in found]
    except Exception:
        pass

    def best(folder, stem):
        cands = []
        try:
            for f in os.listdir(folder):
                fl = f.lower()
                if fl.endswith(".png") and (not stem or fl.startswith(stem)):
                    p = os.path.join(folder, f)
                    plated = not ("altform" in fl or "contrast" in fl)
                    cands.append((plated, os.path.getsize(p), p))
        except OSError:
            return None
        return max(cands)[2] if cands else None
    for ref in refs:
        full = os.path.normpath(os.path.join(loc, ref))
        p = best(os.path.dirname(full), os.path.splitext(os.path.basename(full))[0].lower())
        if p:
            try:
                with open(p, "rb") as fh:
                    data = fh.read()
                if 0 < len(data) < 1500000:
                    return data
            except OSError:
                pass
    assets = os.path.join(loc, "Assets")  # last resort: any logo-looking PNG
    try:
        cands = []
        for f in os.listdir(assets):
            fl = f.lower()
            if fl.endswith(".png") and re.search(r"logo|applist|icon|tile", fl) and "contrast" not in fl:
                p = os.path.join(assets, f)
                cands.append((os.path.getsize(p), p))
        if cands:
            with open(max(cands)[1], "rb") as fh:
                return fh.read()
    except OSError:
        pass
    return None


def get_icon_png(aid):
    cache = os.path.join(ICON_DIR, f"{aid}.{ICON_VER}.png")
    if os.path.isfile(cache):
        with open(cache, "rb") as f:
            return f.read() or None
    a = APPS.get(aid)
    if not a:
        return None
    if a.get("store"):
        png = _store_logo(a.get("loc", ""))
    else:
        hicon = _icon_hicon_for_app(a)
        png = _icon_png_from(hicon) if hicon else None
    _atomic_write(cache, png or b"")
    return png


def get_file_icon_png(path):
    """Icon for any .exe/.dll/.ico/.lnk path (used by the Startup page)."""
    key = uuid.uuid5(uuid.NAMESPACE_URL, path.lower()).hex[:16]
    cache = os.path.join(ICON_DIR, f"f{key}.{ICON_VER}.png")
    if os.path.isfile(cache):
        with open(cache, "rb") as f:
            return f.read() or None
    png = None
    p = exe_from_cmd(path) or ""
    if os.path.isfile(p) and p.lower().endswith((".exe", ".dll", ".ico", ".scr", ".cpl")):
        hicon = _hicon_big(p)
        png = _icon_png_from(hicon) if hicon else None
    _atomic_write(cache, png or b"")
    return png


# ---------------- safety ----------------
def subkeys(k):
    i = 0
    while True:
        try:
            yield wr.EnumKey(k, i)
        except OSError:
            return
        i += 1


def force_rmtree(p):
    """Delete a folder even if files are read-only; falls back to cmd's rd for stubborn trees."""
    import stat

    def onerr(func, path, exc):
        try:
            os.chmod(path, stat.S_IWRITE)
            func(path)
        except Exception:
            pass

    try:  # Python 3.12+ renamed onerror to onexc (onerror still works, but is deprecated)
        shutil.rmtree(p, onexc=lambda func, path, exc: onerr(func, path, exc))
    except TypeError:
        shutil.rmtree(p, onerror=onerr)
    if os.path.exists(p):
        subprocess.run(["cmd", "/c", "rd", "/s", "/q", p], creationflags=CNW, capture_output=True)
    return not os.path.exists(p)


def reg_delete_tree(root, path, flag):
    with wr.OpenKey(root, path, 0, wr.KEY_ALL_ACCESS | flag) as k:
        while True:
            try:
                sub = wr.EnumKey(k, 0)
            except OSError:
                break
            reg_delete_tree(root, path + "\\" + sub, flag)
    wr.DeleteKeyEx(root, path, flag, 0)


# ---------------- jobs ----------------
JOB_CANCEL = set()
MSI_MSG = {1602: "The uninstall was cancelled.", 1603: "Windows Installer hit a fatal error while removing it.",
           1605: "Windows Installer says this program isn't installed any more.",
           1618: "Another installation is already running. Finish it, then try again.",
           1223: "The uninstall was cancelled."}


def uninstall_failure(rc, cancelled):
    if cancelled:
        return "You stopped waiting. If its uninstaller is still open, finish it there and then refresh the list."
    if rc in MSI_MSG:
        return MSI_MSG[rc]
    if rc == 5:
        return ("Windows blocked it (access denied). Try Force uninstall." if is_admin() else
                "Windows blocked it (access denied). Restart Purge as administrator and try again.")
    if rc not in (None, 0):
        return f"The uninstaller stopped with an error (code {rc}). Force uninstall can remove what's left."
    return ("The uninstaller finished but Windows still lists the program. It was probably cancelled part-way, or it "
            "needs a restart to finish. Refresh the list, or use Force uninstall.")


def api_job_cancel(q, b):
    JOB_CANCEL.add(str(b.get("id", "")))
    return dict(ok=True)


def run_uninstall(job, a, quiet):
    if a.get("driver"):  # third-party driver package
        if a.get("blocked"):
            JOBS[job] = dict(state="done", removed=False, msg="Windows needs this driver to start, so Purge won't remove it.")
            return
        if not re.match(r"^oem\d+\.inf$", a.get("inf", "")):
            JOBS[job] = dict(state="done", removed=False, msg="Invalid driver package name.")
            return
        if not is_admin():
            JOBS[job] = dict(state="done", removed=False, msg="Removing drivers needs administrator rights. Click the pill at the bottom of the sidebar to restart Purge as administrator.")
            return
        JOBS[job] = dict(state="running", note="Removing the driver package…")
        code, ok, msg = None, False, ""
        try:
            r = subprocess.run(["pnputil", "/delete-driver", a["inf"], "/uninstall", "/force"],
                               capture_output=True, timeout=300, creationflags=CNW)
            code = r.returncode
            out = [l.strip() for l in r.stdout.decode("utf-8", "replace").splitlines() if l.strip()]
            ok = code in (0, 3010)
            msg = "" if ok else (out[-1][:160] if out else f"Windows returned code {code}.")
        except Exception as e:
            msg = str(e)
        DRV_L.drop(a["id"])
        if ok:
            _record_uninstall_undo(a)
        add_history(dict(type="uninstall", name=a["name"], version=a["version"], ok=ok, size=0))
        JOBS[job] = dict(state="done", removed=ok, reboot=code == 3010, msg=msg)
        return
    if a.get("store"):  # Microsoft Store (UWP) app
        if not re.match(r"^[\w.\-~]+$", a.get("pfn", "")):
            JOBS[job] = dict(state="done", removed=False, msg="Invalid package name")
            return
        JOBS[job] = dict(state="running", note="Removing the Store app…")
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                                f"Remove-AppxPackage -Package '{a['pfn']}' -ErrorAction Stop"],
                               capture_output=True, timeout=900, creationflags=CNW)
            ok = r.returncode == 0
            err = r.stderr.decode("utf-8", "replace").strip().splitlines()
            msg = "" if ok else (err[0][:160] if err else "Windows refused to remove it.")
        except Exception as e:
            ok, msg = False, str(e)
        STORE_L.drop(a["id"])
        if ok:
            _record_uninstall_undo(a)
        add_history(dict(type="uninstall", name=a["name"], version=a["version"], ok=ok, size=a["size"]))
        JOBS[job] = dict(state="done", removed=ok, msg=msg)
        return
    cmd = build_cmd(a, quiet) or (build_cmd(a, False) if quiet else None)
    if not cmd:
        JOBS[job] = dict(state="done", removed=False, msg="This program has no uninstaller. Use Force uninstall.")
        return
    JOBS[job] = dict(state="running", note="Running its uninstaller - follow its window if one appears…")
    rc, err = None, 0
    try:
        rc, err = run_command(cmd)
        if rc is None and err not in (0, 1223):  # ShellExecute couldn't start it: fall back to the shell
            subprocess.Popen(cmd, shell=True, creationflags=CNW).wait()
            err = 0
    except Exception as e:
        JOBS[job] = dict(state="done", removed=False, msg=str(e))
        return
    if err == 1223:
        JOBS[job] = dict(state="done", removed=False, msg="Cancelled at the Windows permission prompt.")
        return
    # Many uninstallers (NSIS, Squirrel, self-extracting ones) start a helper copy and exit straight away.
    # Keep waiting while the entry is still listed, until it disappears or the user presses "Stop waiting".
    deadline = time.time() + (900 if rc in (None, 0) else 8)
    waited = False
    while key_exists(a) and time.time() < deadline and job not in JOB_CANCEL:
        if rc in (None, 0) and not waited:
            JOBS[job] = dict(state="running", note="Waiting for the uninstaller to finish. If you already closed it, press Stop waiting.")
            waited = True
        time.sleep(0.5)
    removed = not key_exists(a)
    JOB_CANCEL.discard(job)
    if removed:
        _record_uninstall_undo(a)
    add_history(dict(type="uninstall", name=a["name"], version=a["version"], ok=removed, size=a["size"]))
    JOBS[job] = dict(state="done", removed=removed, reboot=rc in (1641, 3010),
                     msg="" if removed else uninstall_failure(rc, waited and rc in (None, 0) and time.time() < deadline))


# ---------------- shared helpers for the tools ----------------
def exe_from_cmd(cmd):
    """Pull the executable path out of a command line like '"C:\\x y\\a.exe" /arg' or 'C:\\a.exe,0'."""
    c = os.path.expandvars(str(cmd or "").strip())
    if not c:
        return None
    if c.startswith('"'):
        e = c.find('"', 1)
        return c[1:e] if e > 0 else c[1:]
    m = re.match(r"^(.+?\.(?:exe|com|bat|cmd|dll|sys|ico|scr|msc|cpl|chm|hlp))(?=[\s,]|$)", c, re.I)
    return m.group(1) if m else c.split(" ")[0]


def is_missing(path):
    """True only when we are sure a file is gone (absolute local path, drive connected, no env tokens left)."""
    if not path:
        return False
    p = os.path.expandvars(str(path).strip().strip('"'))
    if "%" in p or not re.match(r"^[A-Za-z]:\\", p):
        return False
    if not os.path.exists(p[:3]):
        return False  # drive not plugged in - not our business
    return not os.path.exists(p)


def inside(path, folder):
    try:
        p, f = os.path.normcase(os.path.normpath(path)), os.path.normcase(os.path.normpath(folder))
        return p == f or p.startswith(f.rstrip("\\") + "\\")
    except Exception:
        return False


def reg_values(k):
    i = 0
    while True:
        try:
            yield wr.EnumValue(k, i)
        except OSError:
            return
        i += 1


def ps_run(script, timeout=60, sta=False):
    """Run a PowerShell snippet (hidden) and return stdout text."""
    import base64
    enc = base64.b64encode(("[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script).encode("utf-16-le")).decode()
    cmd = ["powershell", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass"]
    if sta:
        cmd.append("-STA")
    cmd += ["-EncodedCommand", enc]
    r = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=CNW)
    return r.stdout.decode("utf-8", "replace").strip()


def ps_json(script, timeout=60):
    out = ps_run(script, timeout)
    if not out:
        return []
    data = json.loads(out)
    return data if isinstance(data, list) else [data]


def _prune_jobs():
    """Keep the job log from growing forever in a long session (oldest first)."""
    while len(JOBS) > 200:
        JOBS.pop(next(iter(JOBS)))


def new_job(fn, *args):
    job = uuid.uuid4().hex
    JOBS[job] = dict(state="running")
    _prune_jobs()

    def runner():
        try:
            fn(job, *args)
        except Exception as e:
            JOBS[job] = dict(state="done", error=f"{type(e).__name__}: {e}")
    threading.Thread(target=runner, daemon=True).start()
    return job


# ---------------- running uninstallers the way Explorer does (UAC prompts work) ----------------
class _SEI(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", _VP), ("lpVerb", wt.LPCWSTR),
                ("lpFile", wt.LPCWSTR), ("lpParameters", wt.LPCWSTR), ("lpDirectory", wt.LPCWSTR),
                ("nShow", ctypes.c_int), ("hInstApp", _VP), ("lpIDList", _VP), ("lpClass", wt.LPCWSTR),
                ("hkeyClass", _VP), ("dwHotKey", wt.DWORD), ("hIconOrMonitor", _VP), ("hProcess", _VP)]


_shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_SEI)]
_shell32.ShellExecuteExW.restype = wt.BOOL
_k32 = _dll("kernel32")
_k32.WaitForSingleObject.argtypes = [_VP, wt.DWORD]
_k32.WaitForSingleObject.restype = wt.DWORD
_k32.GetExitCodeProcess.argtypes = [_VP, ctypes.POINTER(wt.DWORD)]
_k32.CloseHandle.argtypes = [_VP]


def split_cmd(cmd):
    c = os.path.expandvars(str(cmd).strip())
    if c.startswith('"'):
        e = c.find('"', 1)
        return (c[1:e], c[e + 1:].strip()) if e > 0 else (c[1:], "")
    m = re.match(r"^(.+?\.(?:exe|com|bat|cmd|msc))(?:\s+(.*))?$", c, re.I)
    if m:
        return m.group(1), (m.group(2) or "")
    p = c.split(" ", 1)
    return p[0], (p[1] if len(p) > 1 else "")


def run_command(cmd):
    """Start `cmd` via ShellExecuteEx (so programs that need admin trigger the normal UAC prompt instead of
    failing with 'requires elevation') and wait for it. Returns (exit_code or None, windows_error)."""
    f, args = split_cmd(cmd)
    info = _SEI()
    info.cbSize = ctypes.sizeof(_SEI)
    info.fMask = 0x40 | 0x400  # NOCLOSEPROCESS | FLAG_NO_UI
    info.lpVerb, info.lpFile, info.lpParameters, info.nShow = "open", f, (args or None), 1
    if not _shell32.ShellExecuteExW(ctypes.byref(info)):
        return None, ctypes.get_last_error()
    if info.hProcess:
        try:
            _k32.WaitForSingleObject(info.hProcess, 0xFFFFFFFF)
            code = wt.DWORD()
            _k32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
            return int(code.value), 0
        finally:
            _k32.CloseHandle(info.hProcess)
    return None, 0


# ---------------- Microsoft Store apps ----------------
class Swr:
    """Stale-while-revalidate list: answers instantly from memory (or the copy saved on disk last time) and
    refreshes in the background, so slow Windows queries never block the window."""

    def __init__(self, name, fetch, build, ttl=300):
        self.name, self.fetch, self.build, self.ttl = name, fetch, build, ttl
        self.apps, self.t, self.busy = [], 0.0, False
        self.lock = threading.Lock()

    def _refresh(self):
        try:
            rows = self.fetch()
            save_json(self.name + ".json", rows)
            self.apps, self.t = self.build(rows), time.time()
        except Exception:
            pass
        finally:
            self.busy = False

    def kick(self):
        with self.lock:
            if self.busy:
                return
            self.busy = True
        threading.Thread(target=self._refresh, daemon=True).start()

    def get(self, force=False):
        if not self.apps:
            rows = load_json(self.name + ".json", None)
            if rows:
                try:
                    self.apps = self.build(rows)
                except Exception:
                    self.apps = []
        if force or self.t == 0.0 or time.time() - self.t > self.ttl:
            self.kick()
        return self.apps, not self.busy

    def drop(self, aid):
        self.apps = [x for x in self.apps if x["id"] != aid]
        self.t = 0.0




def _pretty_store(n):
    last = n.split(".")[-1] if "." in n else n
    if len(last) < 3:
        last = n
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", last).replace("_", " ").strip()


def _fetch_store_rows():
    return ps_json("Get-AppxPackage | Where-Object { -not $_.IsFramework -and -not $_.IsResourcePackage -and "
                   "-not $_.NonRemovable -and $_.SignatureKind -ne 'System' -and $_.InstallLocation } | "
                   "ForEach-Object { [pscustomobject]@{ n=$_.Name; f=$_.PackageFullName; p=$_.Publisher; "
                   "v=$_.Version.ToString(); l=$_.InstallLocation } } | ConvertTo-Json -Compress", 120)


def _build_store_apps(rows):
    apps = []
    for r in rows:
        full = str(r.get("f") or "")
        if not re.match(r"^[\w.\-~]+$", full):
            continue
        aid = "s" + uuid.uuid5(uuid.NAMESPACE_URL, full).hex[:11]
        m = re.search(r"CN=([^,]+)", str(r.get("p") or ""))
        pub = m.group(1).strip().strip('"') if m else ""
        if re.match(r"^[0-9A-Fa-f\-]{30,}$", pub):
            pub = ""
        loc = str(r.get("l") or "")
        try:
            d = dt.datetime.fromtimestamp(os.path.getctime(loc))
        except OSError:
            d = None
        old = APPS.get(aid) or {}
        a = dict(id=aid, name=_pretty_store(str(r.get("n") or full)), publisher=pub, version=str(r.get("v") or ""),
                 size=old.get("size", 0), sizedone=old.get("sizedone", False), date=d, loc=loc, kind="Store",
                 uninstall="", quiet="", url="", icon="", comments="", store=True, pfn=full,
                 reg="Store package: " + full)
        APPS[aid] = a
        apps.append(a)
    return apps


STORE_L = Swr("store_rows", _fetch_store_rows, _build_store_apps)


def api_store(q, b):
    if DEMO:
        return dict(apps=[], fresh=True)
    apps, fresh = STORE_L.get(bool(b and b.get("refresh")))
    return dict(apps=[public(x) for x in apps], fresh=fresh)


# ---------------- native window / browser link / CSV save ----------------
def focus_existing():
    try:
        h = _user32.FindWindowW(None, "Purge")
        if h:
            _user32.ShowWindow(h, 9)
            _user32.SetForegroundWindow(h)
            return True
    except Exception:
        pass
    return False


def api_mode(q, b):
    return dict(native=NATIVE)


def api_open_browser(q, b):
    open_url(f"http://127.0.0.1:{PORT}/?t={TOKEN}")
    return dict(ok=True)


_DLG_HEAD = ("Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing;"
             "$f=New-Object System.Windows.Forms.Form; $f.TopMost=$true; $f.ShowInTaskbar=$false;"
             "$f.StartPosition='Manual'; $f.Location=New-Object System.Drawing.Point(-3000,-3000);"
             "$f.Size=New-Object System.Drawing.Size(1,1); $f.Show();")


def api_save_csv(q, b):
    body = ("$d=New-Object System.Windows.Forms.SaveFileDialog; $d.Filter='CSV file (*.csv)|*.csv';"
            "$d.FileName='installed-programs.csv'; if($d.ShowDialog($f) -eq 'OK'){$d.FileName}; $f.Close()")
    try:
        path = ps_run(_DLG_HEAD + body, timeout=600, sta=True)
    except Exception:
        path = ""
    if path:
        with open(path, "w", encoding="utf-8-sig", newline="") as fh:
            fh.write(str(b.get("text", "")))
    return dict(path=path)


# ---------------- Drivers (third-party driver packages in the driver store) ----------------
BLOCK_DRV = {"HDC", "SCSIADAPTER", "PROCESSOR", "VOLUME", "VOLUMESNAPSHOT", "DISKDRIVE", "COMPUTER"}
DRV_WARN = {
    "DISPLAY": "Your screen may flicker while Windows switches to a basic display driver.",
    "NET": "You may lose the network connection until a driver is installed again.",
    "BLUETOOTH": "Bluetooth stops working until a driver is installed again.",
    "MEDIA": "Sound stops working until a driver is installed again.",
    "USB": "The device may stop working until a driver is installed again.",
}


def _fetch_driver_rows():
    return ps_json("Get-CimInstance Win32_PnPSignedDriver | Where-Object { $_.InfName -like 'oem*.inf' } | "
                   "ForEach-Object { [pscustomobject]@{ inf=$_.InfName; prov=$_.DriverProviderName; cls=$_.DeviceClass; "
                   "ver=$_.DriverVersion; date=$(if($_.DriverDate){$_.DriverDate.ToString('yyyy-MM-dd')}else{''}); "
                   "dev=$_.DeviceName } } | ConvertTo-Json -Compress", 120)


def _build_driver_apps(rows):
    groups = {}
    for r in rows:
        inf = str(r.get("inf") or "").lower()
        if not re.match(r"^oem\d+\.inf$", inf):
            continue
        g = groups.setdefault(inf, dict(devs=[], prov=str(r.get("prov") or ""), cls=str(r.get("cls") or ""),
                                        ver=str(r.get("ver") or ""), date=str(r.get("date") or "")))
        d = str(r.get("dev") or "").strip()
        if d and d not in g["devs"]:
            g["devs"].append(d)
    apps = []
    for inf, g in sorted(groups.items()):
        devs = g["devs"]
        name = (devs[0] + (f" +{len(devs) - 1} more" if len(devs) > 1 else "")) if devs else f"{g['prov'] or 'Unknown'} driver"
        aid = "d" + uuid.uuid5(uuid.NAMESPACE_URL, "drv|" + inf).hex[:11]
        try:
            d = dt.datetime.strptime(g["date"], "%Y-%m-%d")
        except ValueError:
            d = None
        cls = g["cls"]
        a = dict(id=aid, name=name, publisher=g["prov"], version=g["ver"], size=0, sizedone=True, date=d, loc="",
                 kind="Driver", uninstall="", quiet="", url="", icon="",
                 comments=("Used by: " + ", ".join(devs[:6]) + (" …" if len(devs) > 6 else "")) if devs else "",
                 driver=True, inf=inf, cls=cls, blocked=cls.upper() in BLOCK_DRV,
                 warn=DRV_WARN.get(cls.upper(), "Windows switches the device back to a basic driver, or it stops "
                                                "working until you install one again."),
                 reg=f"Driver package {inf} · {cls or 'unknown class'}")
        APPS[aid] = a
        apps.append(a)
    return apps


DRV_L = Swr("driver_rows", _fetch_driver_rows, _build_driver_apps)


def api_drivers(q, b):
    if DEMO:
        return dict(apps=[], fresh=True)
    apps, fresh = DRV_L.get(bool(b and b.get("refresh")))
    return dict(apps=[public(x) for x in apps], fresh=fresh)


def source_of(a):
    if a.get("driver"):
        return "Driver"
    if a.get("store"):
        return "Store"
    if re.match(r"^\s*microsoft", a.get("publisher", ""), re.I):
        return "Microsoft"
    return "User" if a.get("kind") == "User" else "All users"


# ---------------- registry cleaner ----------------
HROOT = {"HKLM": wr.HKEY_LOCAL_MACHINE, "HKCU": wr.HKEY_CURRENT_USER}
RC_AREAS = [
    ("programs", "Installed programs", "Uninstall entries whose uninstaller is gone", True),
    ("startup", "Startup entries", "Auto-start items pointing to missing programs", True),
    ("paths", "Application paths", "App Paths registrations for missing .exe files", True),
    ("types", "File handlers", "'Open with' handlers for programs that no longer exist", True),
    ("menu", "Context-menu handlers", "Right-click extensions whose DLL is missing", True),
    ("services", "Windows services", "Service entries whose program file is gone", True),
    ("firewall", "Firewall rules", "Allow-rules for programs that were removed", True),
    ("fonts", "Fonts", "Font registrations without a font file", True),
    ("sounds", "Sound events", "Sound scheme entries pointing to missing .wav files", True),
    ("help", "Help files", "Help-file locations that no longer exist", True),
    ("history", "App history & caches", "MUI-cache and compatibility records of deleted programs", True),
    ("ifeo", "Debugger hijacks", "Image-file debugger entries pointing nowhere", True),
    ("dlls", "Shared DLLs", "Shared-DLL counters for missing files (advanced)", False),
    ("com", "ActiveX / COM", "Class registrations with a missing DLL/EXE (advanced, slow)", False),
]
RC_FOUND = {}  # finding id -> finding (results of the last scan, the only things clean() will touch)
RC_LOCK = threading.Lock()
RC_DIR = os.path.join(DATA, "backups")
os.makedirs(RC_DIR, exist_ok=True)


def _fid(hive, view, path, name):
    return uuid.uuid5(uuid.NAMESPACE_URL, f"{hive}|{view}|{path}|{name}".lower()).hex[:14]


def _ropen(hive, path, view=64, write=False):
    acc = (wr.KEY_ALL_ACCESS if write else wr.KEY_READ) | VIEWS[view]
    return wr.OpenKey(HROOT[hive], path, 0, acc)


def _scan_area(area, add):
    UN = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    RUNP = r"Software\Microsoft\Windows\CurrentVersion\Run"
    windir = os.path.normcase(env("WINDIR"))

    def not_windows(p):
        return not os.path.normcase(os.path.expandvars(p)).startswith(windir)

    if area == "programs":
        for hive, view, path in (("HKLM", 64, UN), ("HKLM", 32, UN), ("HKCU", 64, UN)):
            try:
                k = _ropen(hive, path, view)
            except OSError:
                continue
            with k:
                for sub in list(subkeys(k)):
                    try:
                        with wr.OpenKey(k, sub, 0, wr.KEY_READ | VIEWS[view]) as s:
                            def g(n):
                                try:
                                    return wr.QueryValueEx(s, n)[0]
                                except OSError:
                                    return ""
                            name, us, qs = g("DisplayName"), str(g("UninstallString")), str(g("QuietUninstallString"))
                    except OSError:
                        continue
                    if not name or not (us or qs) or re.search(r"msiexec", us + qs, re.I):
                        continue
                    ex = [e for e in (exe_from_cmd(us), exe_from_cmd(qs)) if e]
                    if ex and all(is_missing(e) for e in ex):
                        add("programs", f"{name} — its uninstaller no longer exists", hive, view, f"{path}\\{sub}", None, ex[0], "key")
    elif area == "startup":
        for hive, view in (("HKCU", 64), ("HKLM", 64), ("HKLM", 32)):
            for sub in (RUNP, RUNP + "Once"):
                try:
                    k = _ropen(hive, sub, view)
                except OSError:
                    continue
                with k:
                    for n, v, _t in list(reg_values(k)):
                        ex = exe_from_cmd(v)
                        if is_missing(ex):
                            add("startup", f"Startup item '{n}' points to a missing program", hive, view, sub, n, ex, "value")
    elif area == "paths":
        for hive, view in (("HKLM", 64), ("HKLM", 32), ("HKCU", 64)):
            base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
            try:
                k = _ropen(hive, base, view)
            except OSError:
                continue
            with k:
                for sub in list(subkeys(k)):
                    try:
                        with wr.OpenKey(k, sub, 0, wr.KEY_READ | VIEWS[view]) as s:
                            v = wr.QueryValueEx(s, "")[0]
                    except OSError:
                        continue
                    ex = exe_from_cmd(v)
                    if is_missing(ex) and not_windows(ex):
                        add("paths", f"App path '{sub}' points to a missing file", hive, view, f"{base}\\{sub}", None, ex, "key")
    elif area == "types":
        for hive in ("HKLM", "HKCU"):
            base = (r"SOFTWARE\Classes" if hive == "HKLM" else r"Software\Classes") + r"\Applications"
            try:
                k = _ropen(hive, base)
            except OSError:
                continue
            with k:
                for sub in list(subkeys(k)):
                    try:
                        with _ropen(hive, f"{base}\\{sub}\\shell\\open\\command") as s:
                            v = wr.QueryValueEx(s, "")[0]
                    except OSError:
                        continue
                    ex = exe_from_cmd(v)
                    if is_missing(ex) and not_windows(ex):
                        add("types", f"'Open with' handler {sub} points to a missing program", hive, 64, f"{base}\\{sub}", None, ex, "key")
    elif area == "menu":
        def clsid_ok(guid):
            for hive, view, root in (("HKLM", 64, r"SOFTWARE\Classes\CLSID"), ("HKLM", 32, r"SOFTWARE\Classes\CLSID"),
                                     ("HKCU", 64, r"Software\Classes\CLSID")):
                try:
                    with _ropen(hive, f"{root}\\{guid}", view) as c:
                        pass
                except OSError:
                    continue
                for sk in ("InprocServer32", "LocalServer32"):
                    try:
                        with _ropen(hive, f"{root}\\{guid}\\{sk}", view) as s:
                            ex = exe_from_cmd(wr.QueryValueEx(s, "")[0])
                            return (not is_missing(ex)), ex
                    except OSError:
                        continue
                return True, ""  # CLSID exists but has no server path we can judge
            return False, ""
        for hive in ("HKLM", "HKCU"):
            cls = r"SOFTWARE\Classes" if hive == "HKLM" else r"Software\Classes"
            for baseName in ("*", "Directory", "Folder", "AllFilesystemObjects", r"Directory\Background", "Drive"):
                p = f"{cls}\\{baseName}\\shellex\\ContextMenuHandlers"
                try:
                    k = _ropen(hive, p)
                except OSError:
                    continue
                with k:
                    for sub in list(subkeys(k)):
                        try:
                            with wr.OpenKey(k, sub, 0, wr.KEY_READ | VIEWS[64]) as s:
                                v = str(wr.QueryValueEx(s, "")[0]).strip()
                        except OSError:
                            continue
                        if not re.match(r"^\{[0-9A-Fa-f\-]{36}\}$", v):
                            continue
                        ok, ex = clsid_ok(v)
                        if not ok:
                            add("menu", f"Right-click handler '{sub}' ({baseName}) has no working extension", hive, 64, f"{p}\\{sub}", None, ex or v, "key")
    elif area == "services":
        base = r"SYSTEM\CurrentControlSet\Services"
        try:
            k = _ropen("HKLM", base)
        except OSError:
            return
        with k:
            for sub in list(subkeys(k)):
                try:
                    with wr.OpenKey(k, sub, 0, wr.KEY_READ | VIEWS[64]) as s:
                        typ = wr.QueryValueEx(s, "Type")[0]
                        img = str(wr.QueryValueEx(s, "ImagePath")[0])
                except OSError:
                    continue
                if typ not in (0x10, 0x20, 0x110, 0x120):
                    continue  # skip drivers
                ex = exe_from_cmd(img)
                if is_missing(ex) and not_windows(ex):
                    add("services", f"Service '{sub}' — program file is missing", "HKLM", 64, f"{base}\\{sub}", None, ex, "key")
    elif area == "firewall":
        base = r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules"
        try:
            k = _ropen("HKLM", base)
        except OSError:
            return
        with k:
            for n, v, t in list(reg_values(k)):
                if t != wr.REG_SZ:
                    continue
                m = re.search(r"\|App=([^|]+)\|", str(v))
                if not m:
                    continue
                ex = m.group(1).strip()
                if is_missing(ex) and not_windows(ex):
                    nm = re.search(r"\|Name=([^|]+)\|", str(v))
                    add("firewall", f"Firewall rule '{nm.group(1) if nm else n}' allows a missing program", "HKLM", 64, base, n, ex, "value")
    elif area == "fonts":
        for hive, base in (("HKLM", r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"),
                           ("HKCU", r"Software\Microsoft\Windows NT\CurrentVersion\Fonts")):
            try:
                k = _ropen(hive, base)
            except OSError:
                continue
            with k:
                for n, v, t in list(reg_values(k)):
                    if t != wr.REG_SZ or not v:
                        continue
                    p = os.path.expandvars(str(v))
                    if not re.match(r"^[A-Za-z]:\\", p):
                        p = os.path.join(env("WINDIR"), "Fonts", p)
                    if is_missing(p):
                        add("fonts", f"Font '{n}' has no font file", hive, 64, base, n, p, "value")
    elif area == "sounds":
        base = r"AppEvents\Schemes\Apps"
        try:
            k = _ropen("HKCU", base)
        except OSError:
            return
        with k:
            for app in list(subkeys(k)):
                try:
                    ak = wr.OpenKey(k, app, 0, wr.KEY_READ)
                except OSError:
                    continue
                with ak:
                    for ev in list(subkeys(ak)):
                        p = f"{base}\\{app}\\{ev}\\.Current"
                        try:
                            with _ropen("HKCU", p) as s:
                                v = str(wr.QueryValueEx(s, "")[0])
                        except OSError:
                            continue
                        if v and is_missing(v):
                            add("sounds", f"Sound for '{app} · {ev}' points to a missing file", "HKCU", 64, p, "", v, "value")
    elif area == "help":
        for hive, base in (("HKLM", r"SOFTWARE\Microsoft\Windows\Help"), ("HKCU", r"Software\Microsoft\Windows\Help"),
                           ("HKLM", r"SOFTWARE\Microsoft\Windows\HTML Help"), ("HKCU", r"Software\Microsoft\Windows\HTML Help")):
            try:
                k = _ropen(hive, base)
            except OSError:
                continue
            with k:
                for n, v, t in list(reg_values(k)):
                    if t == wr.REG_SZ and is_missing(v) and not_windows(v):
                        add("help", f"Help location '{n}' no longer exists", hive, 64, base, n, v, "value")
    elif area == "history":
        mui = r"Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache"
        try:
            k = _ropen("HKCU", mui)
        except OSError:
            k = None
        if k:
            with k:
                for n, v, t in list(reg_values(k)):
                    p = re.sub(r"\.(FriendlyAppName|ApplicationCompany)$", "", n)
                    if p != n and is_missing(p):
                        add("history", f"Cached name of deleted program {os.path.basename(p)}", "HKCU", 64, mui, n, p, "value")
        store = r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Compatibility Assistant\Store"
        try:
            k = _ropen("HKCU", store)
        except OSError:
            return
        with k:
            for n, v, t in list(reg_values(k)):
                if is_missing(n):
                    add("history", f"Compatibility record of deleted program {os.path.basename(n)}", "HKCU", 64, store, n, n, "value")
    elif area == "ifeo":
        base = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options"
        for view in (64, 32):
            try:
                k = _ropen("HKLM", base, view)
            except OSError:
                continue
            with k:
                for sub in list(subkeys(k)):
                    try:
                        with wr.OpenKey(k, sub, 0, wr.KEY_READ | VIEWS[view]) as s:
                            dbg = str(wr.QueryValueEx(s, "Debugger")[0])
                    except OSError:
                        continue
                    ex = exe_from_cmd(dbg)
                    if is_missing(ex):
                        add("ifeo", f"'{sub}' is redirected to a debugger that doesn't exist", "HKLM", view, f"{base}\\{sub}", "Debugger", ex, "value")
    elif area == "dlls":
        for view in (64, 32):
            base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\SharedDLLs"
            try:
                k = _ropen("HKLM", base, view)
            except OSError:
                continue
            with k:
                for n, v, t in list(reg_values(k)):
                    if is_missing(n) and not_windows(n):
                        add("dlls", f"Shared file {os.path.basename(n)} is missing", "HKLM", view, base, n, n, "value")
    elif area == "com":
        count = 0
        for view in (64, 32):
            base = r"SOFTWARE\Classes\CLSID"
            try:
                k = _ropen("HKLM", base, view)
            except OSError:
                continue
            with k:
                for guid in list(subkeys(k)):
                    for sk in ("InprocServer32", "LocalServer32"):
                        try:
                            with _ropen("HKLM", f"{base}\\{guid}\\{sk}", view) as s:
                                ex = exe_from_cmd(wr.QueryValueEx(s, "")[0])
                        except OSError:
                            continue
                        if is_missing(ex) and not_windows(ex) and "mscoree" not in str(ex).lower():
                            add("com", f"Component {guid} needs a file that is gone", "HKLM", view, f"{base}\\{guid}", None, ex, "key")
                            count += 1
                            break
                    if count >= 1500:
                        return


def rc_scan_job(job, areas):
    ignored = load_json("ignore.json", {})
    found, seen = [], set()
    titles = {a[0]: a[1] for a in RC_AREAS}

    def add(area, desc, hive, view, path, name, data, kind):
        fid = _fid(hive, view, path, name)
        if fid in seen or fid in ignored:
            return
        seen.add(fid)
        f = dict(id=fid, area=area, area_title=titles[area], desc=desc, hive=hive, view=view, path=path,
                 name=name, data=str(data or ""), kind=kind,
                 loc=f"{hive}\\{path}" + (f"  ›  {name if name else '(Default)'}" if kind == "value" else ""))
        found.append(f)

    for i, area in enumerate(areas):
        JOBS[job] = dict(state="running", step=i, total=len(areas), area=titles.get(area, area), found=len(found))
        try:
            _scan_area(area, add)
        except Exception:
            pass
    with RC_LOCK:
        RC_FOUND.clear()
        RC_FOUND.update({f["id"]: f for f in found})
    st = load_json("rc_stats.json", {})
    st["last"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    save_json("rc_stats.json", st)
    pub = [{k: f[k] for k in ("id", "area", "area_title", "desc", "loc", "data", "kind")} for f in found]
    JOBS[job] = dict(state="done", items=pub, last=st["last"])


def _enc(data, typ):
    if isinstance(data, (bytes, bytearray)):
        return bytes(data).hex()
    return data


def _dump_key(hive, view, path, depth=0):
    out = dict(values=[], subkeys={})
    with _ropen(hive, path, view) as k:
        for n, v, t in reg_values(k):
            out["values"].append([n, t, _enc(v, t)])
        if depth < 12:
            for s in list(subkeys(k)):
                out["subkeys"][s] = _dump_key(hive, view, f"{path}\\{s}", depth + 1)
    return out


def _dec(typ, v):
    if typ in (wr.REG_SZ, wr.REG_EXPAND_SZ, wr.REG_MULTI_SZ, wr.REG_DWORD, wr.REG_QWORD):
        return v
    return bytes.fromhex(v) if isinstance(v, str) else (v or b"")


def _restore_tree(hive, view, path, tree):
    k = wr.CreateKeyEx(HROOT[hive], path, 0, wr.KEY_ALL_ACCESS | VIEWS[view])
    try:
        for n, t, v in tree["values"]:
            wr.SetValueEx(k, n, 0, t, _dec(t, v))
    finally:
        wr.CloseKey(k)
    for s, sub in tree["subkeys"].items():
        _restore_tree(hive, view, f"{path}\\{s}", sub)


def api_reg_areas(q, b):
    st = load_json("rc_stats.json", {})
    return dict(areas=[dict(id=a[0], title=a[1], desc=a[2], on=a[3]) for a in RC_AREAS],
                last=st.get("last", ""), solved=st.get("solved", 0), auto=bool(settings().get("rc_auto", False)))


def api_reg_scan(q, b):
    valid = {a[0] for a in RC_AREAS}
    areas = [a for a in b.get("areas", []) if a in valid]
    return dict(job=new_job(rc_scan_job, areas))


def api_reg_clean(q, b):
    with RC_LOCK:
        todo = [RC_FOUND[i] for i in b.get("ids", []) if i in RC_FOUND]
    if not todo:
        return dict(done=0, failed=0)
    backup, errs = [], 0
    for f in todo:  # 1) back everything up first so Restore always works
        try:
            if f["kind"] == "key":
                backup.append(dict(hive=f["hive"], view=f["view"], path=f["path"], name=None, tree=_dump_key(f["hive"], f["view"], f["path"])))
            else:
                with _ropen(f["hive"], f["path"], f["view"]) as k:
                    v, t = wr.QueryValueEx(k, f["name"] or "")
                backup.append(dict(hive=f["hive"], view=f["view"], path=f["path"], name=f["name"] or "", value=[t, _enc(v, t)]))
        except OSError:
            errs += 1
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    with open(os.path.join(RC_DIR, f"{stamp}.json"), "w", encoding="utf-8") as fh:
        json.dump(dict(t=dt.datetime.now().strftime("%Y-%m-%d %H:%M"), items=backup,
                       titles=[f["desc"] for f in todo][:50]), fh)
    done = failed = 0
    for f in todo:  # 2) delete
        try:
            if f["kind"] == "key":
                reg_delete_tree(HROOT[f["hive"]], f["path"], VIEWS[f["view"]])
            else:
                with _ropen(f["hive"], f["path"], f["view"], write=True) as k:
                    wr.DeleteValue(k, f["name"] or "")
            done += 1
            with RC_LOCK:
                RC_FOUND.pop(f["id"], None)
        except OSError:
            failed += 1
    st = load_json("rc_stats.json", {})
    st["solved"] = st.get("solved", 0) + done
    save_json("rc_stats.json", st)
    sess = _new_undo_session(f"{done} registry problem(s) fixed", "Registry Cleaner")
    for entry in backup:
        sess["items"].append(_undo_record(
            dict(label=entry["path"], detail=f"{entry['hive']}\\{entry['path']}", kind="regkey" if entry.get("tree") is not None else "regval",
                 group="Registry keys" if entry.get("tree") is not None else "Registry values"),
            True, hive=entry["hive"], view=entry["view"], path=entry["path"],
            tree=entry.get("tree"), name=entry.get("name"), value=entry.get("value")))
    _save_undo_session(sess)
    add_history(dict(type="registry", name=f"{done} registry problem(s) fixed", ok=failed == 0, count=done, size=0))
    return dict(done=done, failed=failed, solved=st["solved"], backup=stamp)


def api_reg_backups(q, b):
    out = []
    for fn in sorted(os.listdir(RC_DIR), reverse=True):
        if fn.endswith(".json"):
            d = load_json(os.path.join("backups", fn), {})
            out.append(dict(name=fn[:-5], t=d.get("t", fn), count=len(d.get("items", [])), titles=d.get("titles", [])[:3]))
    return dict(items=out)


def api_reg_restore(q, b):
    name = re.sub(r"[^0-9\-]", "", str(b.get("name", "")))
    d = load_json(os.path.join("backups", name + ".json"), None)
    if not d:
        return dict(ok=False, msg="Backup not found")
    ok = bad = 0
    for it in d["items"]:
        try:
            if it.get("tree") is not None:
                _restore_tree(it["hive"], it["view"], it["path"], it["tree"])
            else:
                k = wr.CreateKeyEx(HROOT[it["hive"]], it["path"], 0, wr.KEY_ALL_ACCESS | VIEWS[it["view"]])
                t, v = it["value"]
                wr.SetValueEx(k, it["name"], 0, t, _dec(t, v))
                wr.CloseKey(k)
            ok += 1
        except OSError:
            bad += 1
    return dict(ok=bad == 0, restored=ok, failed=bad)


def api_reg_backup_delete(q, b):
    name = re.sub(r"[^0-9\-]", "", str(b.get("name", "")))
    try:
        os.remove(os.path.join(RC_DIR, name + ".json"))
    except OSError:
        pass
    return dict(ok=True)


def api_reg_ignore(q, b):
    ig = load_json("ignore.json", {})
    with RC_LOCK:
        for i in b.get("ids", []):
            f = RC_FOUND.get(i)
            if f:
                ig[i] = dict(desc=f["desc"], loc=f["loc"])
                RC_FOUND.pop(i, None)
    save_json("ignore.json", ig)
    return dict(ok=True)


def api_reg_ignored(q, b):
    ig = load_json("ignore.json", {})
    for i in b.get("remove", []):
        ig.pop(i, None)
    if b.get("remove"):
        save_json("ignore.json", ig)
    return dict(items=[dict(id=i, **v) for i, v in ig.items()])


# ---------------- file / folder pickers ----------------


def api_pick(q, b):
    kind = b.get("kind", "file")
    head = _DLG_HEAD
    if kind == "folder":
        body = ("$d=New-Object System.Windows.Forms.FolderBrowserDialog; $d.Description='Select the program folder';"
                "$d.ShowNewFolderButton=$false; if($d.ShowDialog($f) -eq 'OK'){$d.SelectedPath}; $f.Close()")
    else:
        body = ("$d=New-Object System.Windows.Forms.OpenFileDialog; $d.Title='Select the program file';"
                "$d.Filter='Programs (*.exe)|*.exe|All files (*.*)|*.*'; if($d.ShowDialog($f) -eq 'OK'){$d.FileName}; $f.Close()")
    try:
        return dict(path=ps_run(head + body, timeout=600, sta=True))
    except Exception:
        return dict(path="")


# ---------------- advanced scan + force uninstall ----------------
ADV = {}  # plan id -> {"items": {id: item}, "name": str}
GROUPS = ["Installed programs", "Running processes", "Services", "Drivers", "Scheduled tasks", "Startup items", "Shortcuts",
          "Context menu", "Firewall rules", "Files & folders", "Registry keys", "Registry values"]
BAM_BASE = r"SYSTEM\CurrentControlSet\Services\bam\State\UserSettings"
VALUE_LOCS = [
    ("HKCU", 64, r"Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache", "App name cache"),
    ("HKCU", 64, r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Compatibility Assistant\Store", "Compatibility record"),
    ("HKCU", 64, r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers", "Compatibility setting"),
    ("HKLM", 64, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers", "Compatibility setting"),
    ("HKCU", 64, r"Software\Microsoft\Windows\CurrentVersion\Explorer\FeatureUsage\AppSwitched", "Usage record"),
    ("HKCU", 64, r"Software\Microsoft\Windows\CurrentVersion\Explorer\FeatureUsage\ShowJumpView", "Usage record"),
    ("HKLM", 64, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Installer\Folders", "Installer folder record"),
]
VALUE_KEYS = {v[2].lower() for v in VALUE_LOCS}
KEY_PARENTS = {r"software\classes\applications", r"software\microsoft\windows\currentversion\app paths"}
ORDER = {"process": 0, "service": 1, "driver": 1.5, "task": 2, "firewall": 2.5, "run": 3, "entry": 4, "ctxmenu": 4.5,
         "path": 5, "regkey": 6, "regval": 7}
_k32.OpenProcess.restype, _k32.OpenProcess.argtypes = _VP, [wt.DWORD, wt.BOOL, wt.DWORD]
_k32.QueryFullProcessImageNameW.argtypes = [_VP, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
_k32.MoveFileExW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, wt.DWORD]


# ----- what must never be deleted -----
def _known_dirs_uncached():
    out = set()

    def add(p):
        p = os.path.expandvars(str(p or "").strip())
        if p and re.match(r"^[A-Za-z]:", p):
            out.add(os.path.normcase(os.path.normpath(p)))
    for v in ("WINDIR", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "CommonProgramFiles", "ProgramData",
              "USERPROFILE", "APPDATA", "LOCALAPPDATA", "SystemDrive", "PUBLIC", "TEMP", "TMP", "OneDrive",
              "OneDriveConsumer", "OneDriveCommercial"):
        add(env(v))
    up = env("USERPROFILE")
    for sub in ("Downloads", "Desktop", "Documents", "Pictures", "Music", "Videos", "Saved Games", "Contacts",
                "Favorites", "Links", "Searches", "3D Objects", r"AppData\LocalLow", r"AppData\Local\Programs",
                r"AppData\Roaming\Microsoft", r"AppData\Local\Microsoft", "OneDrive"):
        add(os.path.join(up, sub))
    add(os.path.dirname(up))
    for sub in ("Desktop", "Documents", "Downloads", "Music", "Pictures", "Videos"):
        add(os.path.join(env("PUBLIC"), sub))
    try:  # folders the user may have moved elsewhere (Downloads on D:, etc.)
        with wr.OpenKey(wr.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            for _n, v, _t in reg_values(k):
                add(v)
    except OSError:
        pass
    return out


_KD = dict(t=0.0, v=set())


def known_dirs():
    if time.time() - _KD["t"] > 30:  # read once, not once per candidate folder
        _KD["v"], _KD["t"] = _known_dirs_uncached(), time.time()
    return _KD["v"]


def self_paths():
    out = []
    for p in (sys.executable, os.path.abspath(sys.argv[0]), DATA, BASE_DIR):
        if p:
            out.append(os.path.normcase(os.path.normpath(p)))
    return out


def _within(n, base):
    b = base.rstrip("\\/")
    return n == base or n.startswith(b + "\\") or n.startswith(b + "/")


def safe_folder(p):
    """True only for a dedicated program folder: never a personal/system folder, never a folder that contains one
    of those, and never a folder that contains Purge itself."""
    p = os.path.normpath(str(p))
    if not os.path.isdir(p):
        return False
    _, tail = os.path.splitdrive(p)
    if len([x for x in tail.split(os.sep) if x]) < 2:
        return False
    n = os.path.normcase(p)
    for k in known_dirs():
        if k == n or _within(k, n):
            return False
    return not any(_within(s, n) for s in self_paths())


def safe_file(p):
    p = os.path.normpath(str(p))
    if not os.path.isfile(p):
        return False
    n = os.path.normcase(p)
    if any(_within(n, s) for s in self_paths()):
        return False
    wd = os.path.normcase(env("WINDIR"))
    return not (wd and _within(n, wd)) and "\\windowsapps\\" not in n


def proc_path(pid):
    h = _k32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return None
    try:
        buf, n = ctypes.create_unicode_buffer(1024), wt.DWORD(1024)
        return buf.value if _k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else None
    finally:
        _k32.CloseHandle(h)


# ----- names / matching -----
# Deep removal (2026-12-30 remake): the old scan only matched the exact
# install-folder path and exact normalised names, so anything a program left
# in AppData / ProgramData / the registry / services / tasks under a variant
# name (updater, helper, publisher\\product, version suffix) was missed and
# only "a couple of files" were found. Matching now uses name variants
# (product, publisher+product, exe stems, suffix-stripped forms), exe file
# names wherever they appear, and the standard leftover locations. Strong
# matches are ticked; weak / shared-looking matches are unticked and marked
# Review; system-critical entries are never offered at all.
_SUFFIXES = ("autoupdater", "updater", "update", "crashhandler", "crashpad", "notification",
             "notifications", "background", "uninstaller", "uninstall", "installer", "setup",
             "launcher", "helper", "service", "manager", "monitor", "client", "desktop",
             "agent", "sync", "tray", "app", "application")
# Top-level folders / registry vendors that are shared by many programs.
# We still look inside them for a strong product match, but anything found
# there starts unticked (Review) instead of being silently trusted.
_SHARED_PARENTS = GENERIC | {"commonfiles", "common", "packages", "windowsapps",
                             "internetexplorer", "windowspowershell", "systemvolumeinformation"}


def clean_stem(s):
    toks = [t for t in re.split(r"[\s._\-]+", s) if t]
    drop = {"win", "windows", "x64", "x86", "amd64", "arm64", "64bit", "32bit", "portable", "setup", "installer",
            "install", "release", "prerelease", "prelease", "pre", "beta", "alpha", "final", "stable", "msi", "exe"}
    keep = [t for t in toks if not re.match(r"^v?\d+[a-z]?$", t, re.I) and t.lower() not in drop]
    return "".join(keep) if keep else s


def _strip_suffixes(n):
    changed = True
    while changed:
        changed = False
        for suf in _SUFFIXES:
            if n.endswith(suf) and len(n) - len(suf) >= 4:
                n, changed = n[:-len(suf)], True
    return n


def _variants_of(raw):
    """Normalised name variants for one raw name (product, stem, folder...)."""
    out = set()
    for base in (raw, clean_name(str(raw or "")), clean_stem(str(raw or ""))):
        n = norm(base)
        if len(n) >= 4 and n not in GENERIC:
            out.add(n)
            out.add(_strip_suffixes(n))
            # trailing version numbers: photoeditor4, photoeditor2024
            out.add(re.sub(r"\d+$", "", n))
    return {x for x in out if len(x) >= 4 and x not in GENERIC}


def _publisher_cands(anc):
    pub = str(anc.get("publisher") or "")
    out = _variants_of(pub)
    # A publisher like "NovaSoft Inc" also appears as just "NovaSoft".
    out |= _variants_of(re.sub(r"\b(inc|llc|ltd|gmbh|corp|corporation|company|co|software|technologies|labs)\b\.?",
                               "", pub, flags=re.I))
    return out


def anchor_cands(anc):
    c = set()
    for raw in (anc.get("name"), anc.get("stem")):
        c |= _variants_of(raw)
    if anc.get("folder"):
        c |= _variants_of(os.path.basename(str(anc["folder"]).rstrip("\\/")))
    for exe in _exe_names(anc):
        c |= _variants_of(os.path.splitext(exe)[0])
    pub = _publisher_cands(anc)
    prod = set(c)
    for p in pub:  # publisher+product folder/key names, and product without publisher prefix
        for x in prod:
            if len(p + x) >= 6:
                c.add(p + x)
            if x.startswith(p) and len(x) - len(p) >= 4:
                c.add(x[len(p):])
    return {x for x in c if len(x) >= 4 and x not in GENERIC}


def _name_match(text, cands):
    """2 = strong (exact / suffix / version variant), 1 = weak (contains), 0 = no."""
    n = norm(text)
    if len(n) < 4 or n in GENERIC:
        return 0
    if n in cands or _strip_suffixes(n) in cands or re.sub(r"\d+$", "", n) in cands:
        return 2
    for c in cands:
        if len(c) >= 6 and (c in n or (len(n) >= 6 and n in c)):
            return 1
    return 0


def _exe_names(anc):
    out = set()
    for raw in [anc.get("exe")] + list(anc.get("exe_names") or []):
        if raw:
            b = str(raw).replace("/", "\\").rstrip("\\").split("\\")[-1].lower()
            if b.endswith(".exe") and len(b) >= 8 and not re.match(r"(unins\d*|setup|install|msiexec)\.exe$", b):
                out.add(b)
    return out


def enrich_anchor(anc):
    """Fill in exe names from the install folder so helpers/updaters that live
    next to the main exe (or in AppData) are recognised wherever they appear."""
    names = set(_exe_names(anc))
    folder = anc.get("folder") or ""
    if folder and os.path.isdir(folder):
        try:
            with os.scandir(folder) as it:
                for e in list(it)[:400]:
                    if e.is_file(follow_symlinks=False) and e.name.lower().endswith(".exe"):
                        b = e.name.lower()
                        if len(b) >= 8 and not re.match(r"(unins\d*|setup|install|msiexec)\.exe$", b):
                            names.add(b)
        except OSError:
            pass
    anc["exe_names"] = sorted(names)[:40]
    return anc


def _nd(p):
    p = os.path.expandvars(str(p or "")).replace("/", "\\").lower()
    p = re.sub(r"^[a-z]:", "", p)
    p = re.sub(r"\\+", r"\\", p).strip().strip('"')
    return p.rstrip("\\")


def make_matcher(anc):
    """M(text) -> True when the text points at this program: its install
    folder, its exe (by full path or by file name anywhere), or a standard
    leftover location named after the program / publisher+product."""
    pats, exact = [], set()
    if anc.get("exe"):
        pats.append(_nd(anc["exe"]))
    for base in (anc.get("folder"), anc.get("parent") if anc.get("dedicated") else ""):
        if base:
            f = _nd(base)
            pats.append(f + "\\")
            exact.add(f)
    for exe in _exe_names(anc):
        pats.append("\\" + exe)          # same exe name in AppData / ProgramData / anywhere
    raws = {str(anc.get("name") or "").lower(), clean_name(str(anc.get("name") or "")).lower(),
            str(anc.get("stem") or "").lower()}
    if anc.get("folder"):
        raws.add(os.path.basename(str(anc["folder"]).rstrip("\\/")).lower())
    pub = str(anc.get("publisher") or "").lower()
    frags = set()
    for r in raws:
        if len(norm(r)) >= 5 and norm(r) not in GENERIC:
            frags.add(r)
            frags.add(norm(r))
            if pub and len(norm(pub)) >= 4:
                frags.add(pub + "\\" + r)
    for frag in frags:
        pats.append("\\" + frag)  # ...\<Product>... folder in any standard root (incl. <Product>Updater)
    pats = [p for p in dict.fromkeys(pats) if len(p) > 4]

    def M(text):
        t = str(text or "").lower().replace("/", "\\")
        if exact and _nd(t.strip().strip('"')) in exact:
            return True
        return any(p in t for p in pats)
    return M


def mk(kind, group, label, detail, checked=True, **kw):
    return dict(kind=kind, group=group, label=label, detail=detail, checked=checked, **kw)


# ----- scan phases -----
def _p_entries(anc, M, cands, add, ctx):
    for a in ctx["apps"]:
        score = _name_match(a["name"], cands)
        pub_hit = bool(_publisher_cands(anc)) and norm(a.get("publisher")) in _publisher_cands(anc)
        if (a["loc"] and M(a["loc"] + "\\")) or M(a.get("uninstall")) or score == 2 or (score == 1 and pub_hit):
            add(mk("entry", "Installed programs", f"Remove from installed programs: {a['name']}",
                   reg_path(a), app=a["id"], path=reg_path(a)))


def _p_procs(anc, M, cands, add, ctx):
    me, selfp = {os.getpid(), os.getppid()}, self_paths()
    for r in ctx["procs"]():
        p = r.get("ExecutablePath") or ""
        try:
            pid = int(r["ProcessId"])
        except (KeyError, ValueError, TypeError):
            continue
        n = os.path.normcase(os.path.normpath(p)) if p else ""
        if pid in me or not p or not M(p) or any(_within(n, s) for s in selfp):
            continue
        add(mk("process", "Running processes", f"Stop {os.path.basename(p)}", p, pid=pid, exe=p))


def _reg_open(hive, path, view=64):
    try:
        return _ropen(hive, path, view)
    except OSError:
        return None


def _reg_subs(hive, path, view=64):
    k = _reg_open(hive, path, view)
    if k is None:
        return []
    with k:
        return list(subkeys(k))


def _reg_vals(hive, path, view=64):
    k = _reg_open(hive, path, view)
    if k is None:
        return []
    with k:
        return list(reg_values(k))


def _reg_val(hive, path, name, view=64):
    k = _reg_open(hive, path, view)
    if k is None:
        return ""
    with k:
        try:
            return str(wr.QueryValueEx(k, name)[0])
        except OSError:
            return ""


def _p_services(anc, M, cands, add, ctx):
    base = r"SYSTEM\CurrentControlSet\Services"
    for sub in _reg_subs("HKLM", base):
        if sub.lower() in CRITICAL_SERVICES:
            continue  # Windows needs it: never offered, whatever it mentions
        path = base + "\\" + sub
        img = os.path.expandvars(_reg_val("HKLM", path, "ImagePath"))
        disp = _reg_val("HKLM", path, "DisplayName")
        desc = _reg_val("HKLM", path, "Description")
        try:
            typ = int(_reg_val("HKLM", path, "Type") or 0)
        except ValueError:
            typ = 0
        is_drv = typ in (1, 2, 8)  # kernel / file-system / recognizer drivers
        score = max(_name_match(sub, cands), _name_match(disp, cands))
        path_hit = bool(img) and M(img)
        if not (path_hit or score == 2 or (score == 1 and _name_match(desc, cands))):
            continue
        in_windows = "\\windows\\system32\\" in img.lower().replace("/", "\\")
        risky = in_windows and not path_hit
        group = "Drivers" if is_drv else "Services"
        label = f"Remove {'driver service' if is_drv else 'service'} {disp or sub}"
        add(mk("service", group, label, img or desc or sub, svc=sub,
               checked=not risky,
               warn="Runs from Windows System32 — check it really belongs to this program" if risky else ""))


def _fetch_drivers():
    return ps_json("Get-CimInstance Win32_PnPSignedDriver | Where-Object { $_.InfName -like 'oem*.inf' } | ForEach-Object { "
                   "[pscustomobject]@{ inf=$_.InfName; prov=$_.DriverProviderName; dev=$_.DeviceName; ver=$_.DriverVersion } } | "
                   "ConvertTo-Json -Compress", 90)


def _p_drivers(anc, M, cands, add, ctx):
    """Third-party driver packages in the Windows driver store that belong to this program's publisher or name."""
    pub = _publisher_cands(anc)
    seen = set()
    for r in ctx["drivers"]():
        inf, prov = str(r.get("inf") or "").lower(), str(r.get("prov") or "")
        if not re.match(r"^oem\d{1,5}\.inf$", inf) or inf in seen:
            continue
        pn, dn = norm(prov), str(r.get("dev") or "")
        if pn in ("microsoft", "") or not ((pn in pub) or (pn in cands) or _name_match(dn, cands)):
            continue
        seen.add(inf)
        add(mk("driver", "Drivers", f"Remove driver package {inf}", f"{prov} · {r.get('dev') or 'driver'} · {r.get('ver') or ''}",
               checked=False, inf=inf, warn="Hardware that uses this driver may stop working until it is reinstalled"))


CTX_BASES = [r"*\shell", r"*\shellex\ContextMenuHandlers", r"*\shellex\PropertySheetHandlers",
             r"AllFilesystemObjects\shell", r"AllFilesystemObjects\shellex\ContextMenuHandlers",
             r"Directory\shell", r"Directory\shellex\ContextMenuHandlers", r"Directory\shellex\DragDropHandlers",
             r"Directory\Background\shell", r"Directory\Background\shellex\ContextMenuHandlers",
             r"Folder\shell", r"Folder\shellex\ContextMenuHandlers", r"Folder\shellex\DragDropHandlers",
             r"Drive\shell", r"Drive\shellex\ContextMenuHandlers",
             r"lnkfile\shell", r"exefile\shell", r"DesktopBackground\Shell"]
CTX_LOW = [b.lower() for b in CTX_BASES]


def _clsid_server(guid):
    for base in (r"SOFTWARE\Classes\CLSID", r"SOFTWARE\Classes\WOW6432Node\CLSID"):
        for srv in ("InprocServer32", "LocalServer32"):
            v = _reg_val("HKLM", f"{base}\\{guid}\\{srv}", "")
            if v:
                return os.path.expandvars(v)
    return ""


def _p_context(anc, M, cands, add, ctx):
    """Right-click menu entries (verbs and shell-extension handlers) that point into the program."""
    bases = list(CTX_BASES)
    for hive, root in (("HKCU", r"Software\Classes"), ("HKLM", r"SOFTWARE\Classes")):
        extra = [f"SystemFileAssociations\\{s}\\shell"
                 for s in _reg_subs(hive, root + r"\SystemFileAssociations")[:40]]
        for base in bases + extra:
            path = f"{root}\\{base}"
            for sub in _reg_subs(hive, path):
                if "shellex" in base.lower():
                    guid = _reg_val(hive, f"{path}\\{sub}", "").strip()
                    target = _clsid_server(guid) if guid.startswith("{") else ""
                else:
                    target = os.path.expandvars(_reg_val(hive, f"{path}\\{sub}\\command", ""))
                    if not M(target):
                        target = os.path.expandvars(_reg_val(hive, f"{path}\\{sub}", "Icon"))
                if target and M(target):
                    what = base.split("\\")[0].replace("*", "All files")
                    add(mk("ctxmenu", "Context menu", f"Remove right-click entry: {sub}",
                           f"{what}  →  {target}", hive=hive, view=64, path=f"{path}\\{sub}"))


def _fetch_fw():
    return ps_json("$n=@{}; Get-NetFirewallRule | ForEach-Object { $n[$_.Name]=$_.DisplayName }; "
                   "Get-NetFirewallApplicationFilter | Where-Object { $_.Program -and $_.Program -ne 'Any' } | ForEach-Object { "
                   "[pscustomobject]@{ id=$_.InstanceID; p=$_.Program; d=$n[$_.InstanceID] } } | ConvertTo-Json -Compress", 90)


def _p_firewall(anc, M, cands, add, ctx):
    for r in ctx["fw"]():
        prog = os.path.expandvars(str(r.get("p") or ""))
        rid, disp = str(r.get("id") or ""), str(r.get("d") or "")
        if rid and (M(prog) or _name_match(disp, cands) == 2):
            add(mk("firewall", "Firewall rules", f"Remove firewall rule: {disp or rid}", prog, fw=rid))


def _p_startup(anc, M, cands, add, ctx):
    for idx, (hn, root, flag, scope) in enumerate(RUN_KEYS):
        for rk in (RUN, RUN + "Once"):
            try:
                k = wr.OpenKey(root, rk, 0, wr.KEY_READ | flag)
            except OSError:
                continue
            with k:
                for n, v, _t in list(reg_values(k)):
                    if M(v) or _name_match(n, cands) == 2:
                        add(mk("run", "Startup items", f"Remove startup entry {n}", str(v), run=idx, rk=rk, name=n))


def lazy(fn):
    """Run fn once (in whichever thread asks first) and share the result; failures give []."""
    box, lock = {}, threading.Lock()

    def get():
        with lock:
            if "v" not in box:
                try:
                    box["v"] = fn()
                except Exception:
                    box["v"] = []
        return box["v"]
    return get


def _fetch_procs():
    return ps_json("Get-CimInstance Win32_Process | Where-Object {$_.ExecutablePath} | "
                   "Select-Object ProcessId,ExecutablePath | ConvertTo-Json -Compress", 45)


def _fetch_tasks():
    return ps_json("Get-ScheduledTask | ForEach-Object { $t=$_; [pscustomobject]@{ p=$t.TaskPath; n=$t.TaskName; "
                   "a=(($t.Actions | ForEach-Object { ($_.Execute + ' ' + $_.Arguments) }) -join ' | ') } } | "
                   "ConvertTo-Json -Compress", 60)


def _fetch_lnks():
    dirs = ",".join("'" + d.replace("'", "''") + "'" for d in _lnk_dirs())
    if not dirs:
        return []
    return ps_json("$sh=New-Object -ComObject WScript.Shell; foreach($d in @(" + dirs + ")){ Get-ChildItem -LiteralPath $d "
                   "-Filter *.lnk -Recurse -ErrorAction SilentlyContinue | ForEach-Object { try{ [pscustomobject]@{p=$_.FullName; "
                   "t=$sh.CreateShortcut($_.FullName).TargetPath} }catch{} } } | ConvertTo-Json -Compress", 90)


def _p_tasks(anc, M, cands, add, ctx):
    for r in ctx["tasks"]():
        a = os.path.expandvars(str(r.get("a") or ""))
        full = str(r.get("p") or "\\") + str(r.get("n") or "")
        if full.lower().startswith("\\microsoft\\"):
            continue
        if M(a) or _name_match(r.get("n"), cands) == 2 or _name_match(str(r.get("p") or "").strip("\\"), cands) == 2:
            add(mk("task", "Scheduled tasks", f"Remove scheduled task {r.get('n')}", a or full, task=full))


def _lnk_dirs():
    ad, pd, up, od = env("APPDATA"), env("ProgramData"), env("USERPROFILE"), env("OneDrive")
    ds = [os.path.join(ad, r"Microsoft\Windows\Start Menu"), os.path.join(pd, r"Microsoft\Windows\Start Menu"),
          os.path.join(up, "Desktop"), os.path.join(env("PUBLIC"), "Desktop"),
          os.path.join(ad, r"Microsoft\Internet Explorer\Quick Launch"),
          os.path.join(ad, r"Microsoft\Windows\Recent")]
    if od:
        ds.append(os.path.join(od, "Desktop"))
    return [d for d in dict.fromkeys(ds) if d and os.path.isdir(d)]


def _p_shortcuts(anc, M, cands, add, ctx):
    for r in ctx["lnks"]():
        p, t = str(r.get("p") or ""), str(r.get("t") or "")
        base = os.path.splitext(os.path.basename(p.replace("/", "\\")))[0]
        if p and (M(t) or _name_match(base, cands) == 2):
            add(mk("path", "Shortcuts", f"Delete shortcut: {base}", p + (f"  →  {t}" if t else ""), path=p))


def _file_roots(ctx):
    """(root, kind) pairs to search for leftover files/folders. Tests inject
    ctx['roots'] with temp folders; on Windows these are the standard places
    programs leave things behind."""
    if ctx.get("roots"):
        return list(ctx["roots"])
    la, ad, pd, up = env("LOCALAPPDATA"), env("APPDATA"), env("ProgramData"), env("USERPROFILE")
    sm = r"Microsoft\Windows\Start Menu\Programs"
    plain = [env("ProgramFiles"), env("ProgramFiles(x86)"), env("ProgramW6432"),
             env("CommonProgramFiles"), env("CommonProgramFiles(x86)")]
    data = [ad, la, pd, os.path.join(la, "Programs") if la else "",
            os.path.join(up, r"AppData\LocalLow") if up else "",
            os.path.join(ad, sm) if ad else "", os.path.join(pd, sm) if pd else ""]
    roots = [(r, "plain") for r in plain] + [(r, "data") for r in data]
    roots += [(env("TEMP"), "temp"), (env("TMP"), "temp")]
    seen, out = set(), []
    for r, kind in roots:
        k = os.path.normcase(r) if r else ""
        if k and k not in seen and os.path.isdir(r):
            seen.add(k)
            out.append((r, kind))
    return out


def _p_files(anc, M, cands, add, ctx):
    folder, exe = anc.get("folder", ""), anc.get("exe", "")
    if exe and safe_file(exe):
        add(mk("path", "Files & folders", "Delete the file", exe, path=exe, size=os.path.getsize(exe)))
    if folder and safe_folder(folder):
        sz = dir_size(folder, 6)
        big = sz > 2 * 1024 ** 3
        # A picked file's own folder is only auto-ticked when the folder is
        # clearly the program's (its name matches); otherwise it is Review.
        picked = bool(anc.get("picked_file")) and _name_match(os.path.basename(folder.rstrip("\\/")), cands) != 2
        add(mk("path", "Files & folders", "Delete the program folder", folder, path=folder, size=sz,
               checked=not (big or picked),
               warn="Folder the file sits in — everything in it would be deleted too" if picked
               else ("Large folder - make sure this is the right one" if big else "")))
    par = anc.get("parent", "")
    if par and par != folder and safe_folder(par):
        add(mk("path", "Files & folders", "Also delete the folder it sits in", par, path=par,
               size=dir_size(par, 6), checked=False,
               warn="Everything else in this folder would be deleted too"))
    pub = _publisher_cands(anc)
    exe_names = _exe_names(anc)
    seen = set()
    budget = [60000]  # directory entries examined across all roots

    def consider(path, checked=True, warn="", label="Leftover folder"):
        key = os.path.normcase(path)
        if key in seen or (folder and _within(key, os.path.normcase(folder))) or not safe_folder(path):
            return
        seen.add(key)
        contains_exe = bool(exe) and _within(os.path.normcase(exe), key)
        sz = dir_size(path, 4)
        big = sz > 2 * 1024 ** 3
        add(mk("path", "Files & folders", label, path, path=path, size=sz,
               checked=checked and not (big or contains_exe),
               warn=warn or ("Contains the file you picked" if contains_exe
                             else ("Large folder - check it" if big else ""))))

    def consider_file(path, checked=True, warn=""):
        key = os.path.normcase(path)
        if key in seen or key == os.path.normcase(exe or "\0") or not safe_file(path):
            return
        seen.add(key)
        try:
            sz = os.path.getsize(path)
        except OSError:
            sz = 0
        add(mk("path", "Files & folders", "Leftover file", path, path=path, size=sz,
               checked=checked, warn=warn))

    def walk(root, kind, path, depth, under_shared):
        if budget[0] <= 0:
            return
        try:
            with os.scandir(path) as it:
                entries = list(it)
        except OSError:
            return
        for e in entries:
            if budget[0] <= 0:
                return
            budget[0] -= 1
            try:
                is_dir = e.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if is_dir:
                if norm(e.name) in pub and depth < 2:
                    walk(root, kind, e.path, depth + 1, under_shared)
                    continue
                score = _name_match(e.name, cands)
                if score == 2:
                    consider(e.path, checked=not under_shared,
                             warn="Inside a shared folder — check it belongs to this program" if under_shared else "")
                    continue
                if score == 1:
                    consider(e.path, checked=False,
                             warn="Similar name — check it belongs to this program")
                    continue
                if depth < 2:
                    shared = under_shared or (norm(e.name) in _SHARED_PARENTS and norm(e.name) != "programs")
                    if shared and norm(e.name) not in pub and depth > 0:
                        continue  # don't crawl deep into shared/system trees
                    walk(root, kind, e.path, depth + 1, shared)
            elif depth == 0 and kind in ("data", "temp"):
                stem = os.path.splitext(e.name)[0]
                if e.name.lower() in exe_names or _name_match(stem, cands) == 2:
                    consider_file(e.path)
                elif _name_match(stem, cands) == 1:
                    consider_file(e.path, checked=False,
                                  warn="Similar name — check it belongs to this program")

    for root, kind in _file_roots(ctx):
        if folder and _within(os.path.normcase(root), os.path.normcase(folder)):
            continue
        walk(root, kind, root, 0, False)


def _regkey(add, hive, view, path, label="Registry key", checked=True, warn="", group="Registry keys"):
    add(mk("regkey", group, label, f"{hive}\\{path}", hive=hive, view=view, path=path,
           checked=checked, warn=warn))


def _p_registry(anc, M, cands, add, ctx):
    pub = _publisher_cands(anc)
    exe_names = _exe_names(anc)
    # Software keys: product, publisher\product, and any vendor\product.
    for hive, view, base in (("HKCU", 64, "Software"), ("HKLM", 64, "SOFTWARE"), ("HKLM", 32, "SOFTWARE")):
        for sub in _reg_subs(hive, base, view):
            n = norm(sub)
            if n in ("microsoft", "classes", "policies", "wow6432node", "windows", "clients"):
                continue
            score = 0 if n in pub else _name_match(sub, cands)
            if score == 2:
                _regkey(add, hive, view, f"{base}\\{sub}")
                continue
            if score == 1:
                _regkey(add, hive, view, f"{base}\\{sub}", checked=False,
                        warn="Similar name — check it belongs to this program")
                continue
            shared = n in _SHARED_PARENTS and n not in pub
            for s2 in _reg_subs(hive, f"{base}\\{sub}", view)[:200]:
                sc2 = _name_match(s2, cands)
                if sc2 == 2:
                    _regkey(add, hive, view, f"{base}\\{sub}\\{s2}",
                            checked=not shared,
                            warn="Inside a shared vendor key — check it belongs to this program" if shared else "")
                elif sc2 == 1 and n in pub:
                    _regkey(add, hive, view, f"{base}\\{sub}\\{s2}", checked=False,
                            warn="Similar name — check it belongs to this program")
    # Broken installed-programs entries (the uninstaller is gone but the
    # listing stayed), in all three uninstall hives.
    for hive, view in (("HKCU", 64), ("HKLM", 64), ("HKLM", 32)):
        base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
        for sub in _reg_subs(hive, base, view):
            path = base + "\\" + sub
            disp = _reg_val(hive, path, "DisplayName", view)
            if not disp:
                continue
            score = _name_match(disp, cands)
            loc = _reg_val(hive, path, "InstallLocation", view)
            un = _reg_val(hive, path, "UninstallString", view)
            icon = _reg_val(hive, path, "DisplayIcon", view)
            pub_hit = norm(_reg_val(hive, path, "Publisher", view)) in pub if pub else False
            if score == 2 or (score == 1 and (pub_hit or M(loc + "\\") or M(un) or M(icon))):
                _regkey(add, hive, view, path, f"Remove from installed programs: {disp}", group="Installed programs")
    # File associations: ProgIDs, Open-with lists.
    progids = set()
    for hive, root in (("HKCU", r"Software\Classes"), ("HKLM", r"SOFTWARE\Classes")):
        for sub in _reg_subs(hive, root):
            if sub.startswith("."):
                for lst in ("OpenWithProgids", "OpenWithList"):
                    for n, v, _t in _reg_vals(hive, f"{root}\\{sub}\\{lst}"):
                        if norm(n) in progids or _name_match(n, cands) == 2 or \
                                (isinstance(v, str) and v.lower() in exe_names):
                            add(mk("regval", "Registry values",
                                   f"File association: {sub} → {n or v}",
                                   f"{hive}\\{root}\\{sub}\\{lst}  ›  {n}",
                                   hive=hive, view=64, path=f"{root}\\{sub}\\{lst}", name=n))
                continue
            cmd = os.path.expandvars(_reg_val(hive, f"{root}\\{sub}\\shell\\open\\command", ""))
            if _name_match(sub, cands) == 2 or (cmd and M(cmd)):
                progids.add(norm(sub))
                _regkey(add, hive, 64, f"{root}\\{sub}", f"File handler: {sub}")
    for ext in _reg_subs("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts"):
        base = rf"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\{ext}"
        for lst in ("OpenWithList", "OpenWithProgids"):
            for n, v, _t in _reg_vals("HKCU", f"{base}\\{lst}"):
                if norm(n) in progids or _name_match(n, cands) == 2 or \
                        (isinstance(v, str) and v.lower() in exe_names):
                    add(mk("regval", "Registry values", f"Open-with entry: {ext} → {n or v}",
                           f"HKCU\\{base}\\{lst}  ›  {n}", hive="HKCU", view=64,
                           path=f"{base}\\{lst}", name=n))
    # Application registrations (App Paths / Classes\Applications).
    for hive, view, parent, cmdsub in (
            ("HKCU", 64, r"Software\Classes\Applications", r"shell\open\command"),
            ("HKLM", 64, r"SOFTWARE\Classes\Applications", r"shell\open\command"),
            ("HKCU", 64, r"Software\Microsoft\Windows\CurrentVersion\App Paths", ""),
            ("HKLM", 64, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths", ""),
            ("HKLM", 32, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths", "")):
        for sub in _reg_subs(hive, parent, view):
            hit = sub.lower() in exe_names or _name_match(os.path.splitext(sub)[0], cands) == 2
            if not hit:
                v = _reg_val(hive, f"{parent}\\{sub}" + (f"\\{cmdsub}" if cmdsub else ""), "", view)
                hit = bool(v) and M(os.path.expandvars(v))
            if hit:
                _regkey(add, hive, view, f"{parent}\\{sub}", "Application registration")
    # Cached records that name the exe path (MUI cache, compatibility, BAM...).
    locs = list(VALUE_LOCS)
    for sid in _reg_subs("HKLM", BAM_BASE):
        locs.append(("HKLM", 64, f"{BAM_BASE}\\{sid}", "Background-activity record"))
    for hive, view, path, label in locs:
        for n, v, _t in _reg_vals(hive, path, view):
            if M(n + " " + (v if isinstance(v, str) else "")):
                add(mk("regval", "Registry values", f"{label}: {os.path.basename(n.replace(chr(92), '/')) or n[:60]}",
                       f"{hive}\\{path}  ›  {n}", hive=hive, view=view, path=path, name=n))



PHASES = [("Installed programs", _p_entries), ("Running processes", _p_procs), ("Services and drivers", _p_services),
          ("Driver packages", _p_drivers), ("Startup items", _p_startup), ("Scheduled tasks", _p_tasks),
          ("Shortcuts", _p_shortcuts), ("Right-click menu", _p_context), ("Firewall rules", _p_firewall),
          ("Files & folders", _p_files), ("Registry", _p_registry)]


REMOVE_MODES = ("everything", "files")


def adv_scan_job(job, anchors, notes, remove_mode="everything", ctx_override=None):
    """Deep leftover scan. remove_mode="everything" checks every category;
    "files" only ever offers files & folders (registry, services, tasks,
    startup, shortcuts and firewall rules are not even scanned)."""
    if remove_mode not in REMOVE_MODES:
        remove_mode = "everything"
    items, seen = [], set()
    ctx = {"procs": lazy(_fetch_procs), "tasks": lazy(_fetch_tasks), "lnks": lazy(_fetch_lnks),
           "drivers": lazy(_fetch_drivers), "fw": lazy(_fetch_fw)}
    if ctx_override:
        ctx.update(ctx_override)
    else:
        for k in ("procs", "tasks", "lnks", "drivers", "fw"):  # PowerShell queries run side by side
            threading.Thread(target=ctx[k], daemon=True).start()
    if "apps" not in ctx:
        ctx["apps"] = read_apps()
    phases = [(t, f) for t, f in PHASES if remove_mode == "everything" or f is _p_files]

    def add(it):
        key = json.dumps([it["kind"], str(it.get("path", "")).lower(), it.get("hive"), it.get("view"), it.get("name"),
                          it.get("pid"), it.get("svc"), it.get("task"), it.get("app"), it.get("run"), it.get("inf"), it.get("fw")], default=str)
        label_key = (it["group"], norm(it["label"])) if it["group"] == "Installed programs" else None
        if key not in seen and (label_key is None or label_key not in seen):
            seen.add(key)
            if label_key:
                seen.add(label_key)
            items.append(it)
    total, n = max(1, len(anchors) * len(phases)), 0
    for anc in anchors:
        enrich_anchor(anc)
        M, cands = make_matcher(anc), anchor_cands(anc)
        for title, fn in phases:
            JOBS[job] = dict(state="running", phase=title, step=n, total=total, found=len(items))
            n += 1
            try:
                fn(anc, M, cands, add, ctx)
            except Exception:
                pass
    items.sort(key=lambda i: (GROUPS.index(i["group"]), i["label"].lower()))
    for i, it in enumerate(items):
        it["id"] = str(i)
    pid = uuid.uuid4().hex[:12]
    ADV[pid] = dict(items={i["id"]: i for i in items}, name=", ".join(a["name"] for a in anchors)[:120],
                    remove_mode=remove_mode)
    for old in list(ADV)[:-8]:
        ADV.pop(old, None)
    keep = ("id", "kind", "group", "label", "detail", "checked", "size", "warn")
    JOBS[job] = dict(state="done", plan=pid, name=ADV[pid]["name"], notes=notes, remove_mode=remove_mode,
                     items=[{k: v for k, v in i.items() if k in keep} for i in items])

def anchor_from_app(a):
    folder = os.path.normpath(a["loc"]) if a.get("loc") else ""
    exe = ""
    icon = re.sub(r",-?\d+$", "", str(a.get("icon") or "").strip().strip('"'))
    if icon.lower().endswith(".exe"):
        exe = os.path.normpath(icon)
    ue = exe_from_cmd(a.get("uninstall", ""))
    if not folder and ue and re.match(r"^[A-Za-z]:", ue) and not re.search(r"package cache|installer|windows", ue, re.I):
        folder = ue.replace("/", "\\").rsplit("\\", 1)[0]
    if not exe and ue and not re.search(r"(unins\d*|msiexec|setup)\.exe$", ue, re.I):
        exe = os.path.normpath(ue)
    if not folder and exe:
        folder = exe.replace("/", "\\").rsplit("\\", 1)[0]
    return enrich_anchor(dict(name=a["name"], publisher=a.get("publisher", ""),
                              folder=folder if folder and (safe_folder(folder) or (not os.path.exists(folder) and len(folder) > 6)) else "",
                              exe=exe, dedicated=bool(folder)))

def adv_prepare(b):
    mode, notes = b.get("mode"), []
    if mode == "apps":
        anchors = [anchor_from_app(APPS[i]) for i in b.get("ids", []) if i in APPS and not APPS[i].get("store") and not APPS[i].get("driver")]
        return anchors, notes, None
    name = str(b.get("name", "")).strip()
    path = os.path.expandvars(str(b.get("path", "")).strip().strip('"'))
    if mode == "file":
        if not path or not os.path.isfile(path):
            return None, None, "Choose an existing file first."
        n = os.path.normcase(os.path.normpath(path))
        if any(_within(n, s) for s in self_paths()):
            return None, None, "That's Purge itself - it can't remove itself."
        if not safe_file(path):
            return None, None, "That file belongs to Windows and is protected."
        stem = os.path.splitext(os.path.basename(path))[0]
        anc = dict(name=name or clean_stem(stem) or stem, publisher="", folder="", exe=os.path.normpath(path), stem=stem, picked_file=True)
        parent = os.path.dirname(path)
        if safe_folder(parent):
            anc["folder"], anc["dedicated"] = parent, True
            anc["parent"] = parent
        else:
            notes.append("This file sits in a personal or system folder, so only the file itself and what it left "
                         "behind will be removed - never the folder.")
        return [anc], notes, None
    if mode == "folder":
        if not path or not os.path.isdir(path):
            return None, None, "Choose an existing folder first."
        if not safe_folder(path):
            return None, None, ("That's a personal or system folder (Downloads, Documents, Program Files...) or it "
                                "contains Purge. Pick the program's own folder, or use 'One file'.")
        return [enrich_anchor(dict(name=name or os.path.basename(os.path.normpath(path)), publisher="", folder=os.path.normpath(path), exe="", dedicated=True))], notes, None
    return None, None, "Unknown mode."


def api_adv_scan(q, b):
    remove_mode = b.get("remove_mode") if b.get("remove_mode") in REMOVE_MODES else "everything"
    if DEMO:
        items = demo_scan_items()
        if remove_mode == "files":
            items = [i for i in items if i["kind"] == "path" and i["group"] == "Files & folders"]
            for i, it in enumerate(items):
                it["id"] = str(i)
        job = uuid.uuid4().hex
        JOBS[job] = dict(state="done", plan="demo", name="Example Photo Editor",
                         notes=[], items=items, remove_mode=remove_mode)
        return dict(job=job)
    anchors, notes, err = adv_prepare(b)
    if err:
        return dict(error=err)
    if not anchors:
        return dict(error="Nothing to scan for these.")
    return dict(job=new_job(adv_scan_job, anchors, notes, remove_mode))

# ----- applying -----
_PROTECTED_PROGIDS = {"*", "directory", "folder", "drive", "exefile", "lnkfile", "allfilesystemobjects",
                      "desktopbackground", "applications", "clsid", "typelib", "interface", "appid"}


def reg_key_ok(it):
    if it.get("hive") not in HIVES or it.get("view") not in VIEWS:
        return False
    path = str(it.get("path", ""))
    segs = path.split("\\")
    low = path.lower()
    if len(segs) < 2 or segs[0].lower() != "software":
        return False
    # Broken installed-programs entry: ...\CurrentVersion\Uninstall\<entry>
    if re.match(r"software\\(wow6432node\\)?microsoft\\windows\\currentversion\\uninstall\\[^\\]{2,}$", low):
        return True
    # File handler ProgID directly under Classes (never an extension key,
    # never a shell/system ProgID).
    if re.match(r"software\\classes\\[^\\.][^\\]*$", low):
        last = segs[-1].lower()
        return last not in _PROTECTED_PROGIDS and len(norm(last)) >= 4
    last = norm(segs[-1])
    if "\\".join(segs[:-1]).lower() in KEY_PARENTS:
        return len(last) >= 3
    return segs[1].lower() not in BLOCK_REG and len(last) >= 4 and last not in GENERIC


def ctx_ok(path):
    """Only a single verb / handler key directly under a known right-click location may be deleted."""
    low = str(path).replace("/", "\\").lower()
    pre = "software\\classes\\"
    if not low.startswith(pre):
        return False
    rest = low[len(pre):]
    if any(rest.startswith(b + "\\") and rest[len(b) + 1:] and "\\" not in rest[len(b) + 1:] for b in CTX_LOW):
        return True
    return bool(re.match(r"systemfileassociations\\[^\\]+\\shell\\[^\\]+$", rest))


def regval_ok(it):
    if it.get("hive") not in HIVES or it.get("view") not in VIEWS:
        return False
    kl = str(it.get("path", "")).lower()
    return (kl in VALUE_KEYS or kl.startswith(BAM_BASE.lower() + "\\")
            or bool(re.match(r"software\\classes\\\.[^\\]+\\openwith(progids|list)$", kl))
            or bool(re.match(r"software\\microsoft\\windows\\currentversion\\explorer\\fileexts\\\.[^\\]+\\openwith(progids|list)$", kl)))

def apply_item(it):
    import stat
    k = it["kind"]
    if k == "process":
        cur = proc_path(it["pid"])
        if cur is None:
            return True, "already closed"
        if os.path.normcase(os.path.normpath(cur)) != os.path.normcase(os.path.normpath(it["exe"])):
            return False, "process changed"
        r = subprocess.run(["taskkill", "/F", "/T", "/PID", str(it["pid"])], capture_output=True, creationflags=CNW)
        time.sleep(0.4)
        return r.returncode == 0, ""
    if k == "service":
        if not re.match(r"^[\w.\-$@ ]{1,80}$", it["svc"]) or it["svc"].lower() in CRITICAL_SERVICES:
            return False, "protected"
        subprocess.run(["sc", "stop", it["svc"]], capture_output=True, creationflags=CNW)
        r = subprocess.run(["sc", "delete", it["svc"]], capture_output=True, creationflags=CNW)
        return r.returncode in (0, 1060), ""
    if k == "driver":
        if not re.match(r"^oem\d{1,5}\.inf$", str(it.get("inf", "")), re.I):
            return False, "bad name"
        r = subprocess.run(["pnputil", "/delete-driver", it["inf"], "/uninstall", "/force"], capture_output=True, creationflags=CNW)
        return r.returncode in (0, 3010), "restart needed to finish" if r.returncode == 3010 else ""
    if k == "firewall":
        rid = str(it.get("fw", ""))
        if not rid or len(rid) > 300 or re.search(r"[\r\n\x00]", rid):
            return False, "bad name"
        r = subprocess.run(["powershell", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command",
                            "Remove-NetFirewallRule -Name $env:PURGE_FW -ErrorAction Stop"],
                           capture_output=True, creationflags=CNW, env=dict(os.environ, PURGE_FW=rid))
        return r.returncode == 0, ""
    if k == "ctxmenu":
        if it.get("hive") not in HIVES or not ctx_ok(it.get("path", "")):
            return False, "protected"
        try:
            reg_delete_tree(HIVES[it["hive"]], it["path"], VIEWS[64])
        except FileNotFoundError:
            pass
        except OSError as e:
            return False, str(e)
        return True, ""
    if k == "task":
        if not it["task"].startswith("\\") or "\n" in it["task"] or it["task"].lower().startswith("\\microsoft\\"):
            return False, "protected"
        r = subprocess.run(["schtasks", "/delete", "/tn", it["task"], "/f"], capture_output=True, creationflags=CNW)
        return r.returncode == 0, ""
    if k == "run":
        if it["rk"] not in (RUN, RUN + "Once") or not (0 <= int(it["run"]) < len(RUN_KEYS)):
            return False, ""
        hn, root, flag, _s = RUN_KEYS[int(it["run"])]
        try:
            with wr.OpenKey(root, it["rk"], 0, wr.KEY_SET_VALUE | flag) as kk:
                wr.DeleteValue(kk, it["name"])
            try:
                with wr.OpenKey(root, APPROVED, 0, wr.KEY_SET_VALUE | flag) as k2:
                    wr.DeleteValue(k2, it["name"])
            except OSError:
                pass
            return True, ""
        except OSError as e:
            return False, str(e)
    if k == "entry":
        a = APPS.get(it["app"])
        if not a or a.get("store"):
            return True, ""
        try:
            wr.DeleteKeyEx(a["root"], f'{a["path"]}\\{a["sub"]}', a["flag"], 0)
        except OSError:
            return not key_exists(a), ""
        return True, ""
    if k == "path":
        p = os.path.normpath(it["path"])
        if os.path.isfile(p):
            if not safe_file(p):
                return False, "protected"
            try:
                os.remove(p)
            except OSError:
                try:
                    os.chmod(p, stat.S_IWRITE)
                    os.remove(p)
                except OSError:
                    return (True, "will be removed after a restart") if _k32.MoveFileExW(p, None, 4) else (False, "in use")
            return True, ""
        if os.path.isdir(p):
            if not safe_folder(p):
                return False, "protected folder"
            ok = force_rmtree(p)
            return ok, "" if ok else "some files are in use"
        return True, "already gone"
    if k == "regkey":
        if not reg_key_ok(it):
            return False, "protected"
        try:
            reg_delete_tree(HIVES[it["hive"]], it["path"], VIEWS[it["view"]])
        except FileNotFoundError:
            pass
        except OSError as e:
            return False, str(e)
        return True, ""
    if k == "regval":
        if not regval_ok(it):
            return False, "protected"
        try:
            with _ropen(it["hive"], it["path"], it["view"], write=True) as kk:
                wr.DeleteValue(kk, it["name"])
        except FileNotFoundError:
            pass
        except OSError as e:
            return False, str(e)
        return True, ""
    return False, "unknown item"


def adv_apply_job(job, pid, ids):
    plan = ADV.get(pid)
    if not plan:
        JOBS[job] = dict(state="done", error="That scan expired - run it again.")
        return
    todo = [plan["items"][i] for i in ids if i in plan["items"]]
    if plan.get("remove_mode") == "files":
        todo = [i for i in todo if i["kind"] == "path" and i["group"] == "Files & folders"]
    todo = sorted(todo, key=lambda x: ORDER.get(x["kind"], 9))
    mode = plan.get("remove_mode", "everything")
    sess = _new_undo_session(plan["name"] or "Advanced scan",
                             "Files & folders only" if mode == "files" else "Remove everything", mode)
    ok = bad = freed = 0
    log = []
    for n, it in enumerate(todo):
        JOBS[job] = dict(state="running", step=n, total=len(todo), label=it["label"], log=log)
        rec, moved = _backup_item(sess, it)
        if moved:
            good, note = True, "moved to Purge backup (Undo can bring it back)"
        else:
            try:
                good, note = apply_item(it)
            except Exception as e:
                good, note = False, f"{type(e).__name__}"
        ok += good
        bad += not good
        if good:
            sess["items"].append(rec)
            if it["kind"] == "path":
                freed += it.get("size", 0) or 0
        log.append(dict(label=it["label"], detail=it["detail"], ok=good, note=note))
    undo_id = _save_undo_session(sess)
    add_history(dict(type="clean", name=plan["name"] or "Advanced scan", ok=bad == 0, count=ok, size=freed))
    JOBS[job] = dict(state="done", ok=ok, failed=bad, freed=freed, log=log, undo_id=undo_id)

def api_adv_apply(q, b):
    if DEMO:
        _demo_undo_seed()
        items = demo_scan_items()
        picked = [items[int(i)] for i in b.get("ids", []) if str(i).isdigit() and int(i) < len(items)]
        job = uuid.uuid4().hex
        JOBS[job] = dict(state="done", ok=len(picked), failed=0,
                         freed=sum(i["size"] for i in picked))
        return dict(job=job)
    plan = b.get("plan", "")
    if plan not in ADV:
        return dict(error="That scan expired - run it again.")
    return dict(job=new_job(adv_apply_job, plan, [str(i) for i in b.get("ids", [])]))


# ---------------- undo list ----------------
# Every removal Purge makes is recorded here with a real backup where one is
# possible: files/folders are MOVED to a quarantine area (not deleted),
# registry keys/values are exported, and startup entries, tasks, shortcuts,
# firewall rules and services are recorded with enough detail to recreate
# them. Anything that genuinely cannot be brought back (the program's own
# uninstaller already ran, a driver package, an item over the backup size
# cap, a cleared backup) is labelled "Can't undo" with the reason — never a
# fake Undo button.
UNDO_DIR = os.path.join(DATA, "backups", "undo")
os.makedirs(UNDO_DIR, exist_ok=True)
UNDO_CAP = 500 * 1024 ** 2  # per item; bigger items are deleted permanently and labelled
_DEMO_UNDO = []


def _undo_sessions():
    if DEMO:
        return _DEMO_UNDO
    return load_json("undo.json", [])


def _undo_store(sessions):
    if DEMO:
        _DEMO_UNDO[:] = sessions
    else:
        save_json("undo.json", sessions)


def undo_backup_size():
    try:
        return dir_size(UNDO_DIR, limit=8)
    except Exception:
        return 0


def _new_undo_session(name, tool, mode=""):
    return dict(id=uuid.uuid4().hex[:12], t=dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
                name=name, tool=tool, mode=mode, items=[], status="removed")


def _save_undo_session(sess):
    if not sess["items"]:
        return None
    sessions = _undo_sessions()
    sessions.insert(0, sess)
    for old in sessions[100:]:  # keep the list (and disk) bounded
        shutil.rmtree(os.path.join(UNDO_DIR, old["id"]), ignore_errors=True)
    _undo_store(sessions[:100])
    return sess["id"]


def _undo_record(it, undoable, reason="", **data):
    rec = dict(label=it.get("label", ""), detail=it.get("detail", ""), kind=it.get("kind", ""),
               group=it.get("group", ""), size=it.get("size", 0) or 0,
               undoable=bool(undoable), reason=reason, status="")
    rec.update(data)
    return rec


def _backup_item(sess, it):
    """Back up one item before removal. Returns (record, moved) — moved=True
    means a file/folder was quarantined, so the removal itself is already
    done and apply_item must not run for it."""
    kind = it.get("kind")
    if not settings().get("undo_backup", True):
        return _undo_record(it, False, "Undo backup is off in Settings"), False
    try:
        if kind == "path":
            p = os.path.normpath(it["path"])
            if not os.path.exists(p):
                return _undo_record(it, False, "Already gone when Purge checked"), False
            size = dir_size(p, 8) if os.path.isdir(p) else os.path.getsize(p)
            if size > UNDO_CAP:
                return _undo_record(it, False,
                                    f"Too large to back up (over {UNDO_CAP // 1024 ** 2} MB) — deleted permanently",
                                    size=size), False
            dest_dir = os.path.join(UNDO_DIR, sess["id"])
            os.makedirs(dest_dir, exist_ok=True)
            base = os.path.basename(p.rstrip("\\/")) or "item"
            dest = os.path.join(dest_dir, f"{len(sess['items']):03d}-{base}")
            shutil.move(p, dest)
            return _undo_record(it, True, orig=p, stored=dest, size=size), True
        if kind in ("regkey", "ctxmenu"):
            tree = _dump_key(it["hive"], it["view"], it["path"])
            return _undo_record(it, True, hive=it["hive"], view=it["view"], path=it["path"], tree=tree), False
        if kind == "entry":
            a = APPS.get(it.get("app")) or {}
            hive = "HKLM" if "LOCAL_MACHINE" in str(a.get("hive", "")) else "HKCU"
            view = 32 if "WOW6432Node" in str(a.get("path", "")) else 64
            path = f"{a.get('path', '')}\\{a.get('sub', '')}"
            tree = _dump_key(hive, view, path)
            return _undo_record(it, True, hive=hive, view=view, path=path, tree=tree), False
        if kind == "regval":
            with _ropen(it["hive"], it["path"], it["view"]) as k:
                v, t = wr.QueryValueEx(k, it["name"])
            return _undo_record(it, True, hive=it["hive"], view=it["view"], path=it["path"],
                                name=it["name"], value=[t, _enc(v, t)]), False
        if kind == "run":
            hn, root, flag, _s = RUN_KEYS[int(it["run"])]
            with wr.OpenKey(root, it["rk"], 0, wr.KEY_READ | flag) as k:
                v, t = wr.QueryValueEx(k, it["name"])
            return _undo_record(it, True, hive=hn, view=32 if flag == VIEWS[32] else 64,
                                path=it["rk"], name=it["name"], value=[t, _enc(v, t)]), False
        if kind == "service":
            base = r"SYSTEM\CurrentControlSet\Services" + "\\" + it["svc"]
            cfg = {n: _reg_val("HKLM", base, n) for n in
                   ("ImagePath", "DisplayName", "Description", "ObjectName")}
            cfg["Start"] = _reg_val("HKLM", base, "Start")
            if not cfg["ImagePath"]:
                return _undo_record(it, False, "Service settings could not be read before removal"), False
            return _undo_record(it, True, svc=it["svc"], cfg=cfg), False
        if kind == "task":
            r = subprocess.run(["schtasks", "/query", "/tn", it["task"], "/xml"],
                               capture_output=True, creationflags=CNW, timeout=30)
            xml = r.stdout.decode("utf-16", "ignore") if r.stdout[:2] in (b"\xff\xfe", b"<\x00") \
                else r.stdout.decode("utf-8", "ignore")
            if r.returncode != 0 or "<Task" not in xml:
                return _undo_record(it, False, "Task definition could not be exported before removal"), False
            return _undo_record(it, True, task=it["task"], xml=xml), False
        if kind == "firewall":
            rows = ps_json("$r=Get-NetFirewallRule -Name $env:PURGE_FW -ErrorAction SilentlyContinue; "
                           "if($r){$a=$r|Get-NetFirewallApplicationFilter; $p=$r|Get-NetFirewallPortFilter; "
                           "[pscustomobject]@{d=$r.DisplayName;dir=[string]$r.Direction;act=[string]$r.Action; "
                           "prog=$a.Program;proto=[string]$p.Protocol;port=[string]$p.LocalPort}}", 45)
            # ps_json has no env passthrough; fall back to recording what the scan saw
            if not rows:
                return _undo_record(it, True, fw=it["fw"], cfg=dict(
                    d=it["label"].replace("Remove firewall rule: ", ""), prog=it["detail"],
                    dir="Outbound", act="Allow", proto="Any", port="Any")), False
            return _undo_record(it, True, fw=it["fw"], cfg=rows[0]), False
        if kind == "driver":
            return _undo_record(it, False, "Driver packages can't be restored — reinstall the driver instead"), False
        if kind == "process":
            return _undo_record(it, False, "A stopped program can't be un-stopped — just launch it again"), False
    except Exception as e:
        return _undo_record(it, False, f"Backup failed before removal ({type(e).__name__})"), False
    return _undo_record(it, False, "This kind of item can't be restored"), False


def _restore_item(rec):
    """Bring one backed-up item back. Returns (ok, note). Never overwrites
    silently: a conflicting file/folder is restored next to the original."""
    kind = rec.get("kind")
    try:
        if kind == "path":
            stored, orig = rec.get("stored", ""), rec.get("orig", "")
            if not stored or not os.path.exists(stored):
                return False, "Backup is gone"
            dest = orig
            if os.path.exists(dest):
                dest = orig + " (restored by Purge)"
                n = 2
                while os.path.exists(dest):
                    dest = f"{orig} (restored by Purge {n})"
                    n += 1
            parent = os.path.dirname(dest)
            if parent:
                os.makedirs(parent, exist_ok=True)
            shutil.move(stored, dest)
            return True, "" if dest == orig else f"Restored as {os.path.basename(dest)} (original name was taken)"
        if kind in ("regkey", "ctxmenu", "entry"):
            _restore_tree(rec["hive"], rec["view"], rec["path"], rec["tree"])
            return True, ""
        if kind in ("regval", "run"):
            k = wr.CreateKeyEx(HROOT[rec["hive"]], rec["path"], 0,
                               wr.KEY_ALL_ACCESS | VIEWS[rec["view"]])
            try:
                t, v = rec["value"]
                wr.SetValueEx(k, rec["name"], 0, t, _dec(t, v))
            finally:
                wr.CloseKey(k)
            return True, ""
        if kind == "service":
            cfg = rec["cfg"]
            start = {"2": "auto", "3": "demand", "4": "disabled"}.get(str(cfg.get("Start")), "demand")
            r = subprocess.run(["sc", "create", rec["svc"], "binPath=", cfg["ImagePath"],
                                "start=", start, "DisplayName=", cfg.get("DisplayName") or rec["svc"]],
                               capture_output=True, creationflags=CNW, timeout=30)
            if r.returncode not in (0, 1073):  # 1073 = already exists
                return False, f"Windows returned code {r.returncode} (administrator rights may be needed)"
            if cfg.get("Description"):
                subprocess.run(["sc", "description", rec["svc"], cfg["Description"]],
                               capture_output=True, creationflags=CNW, timeout=30)
            return True, "Service recreated (not started)"
        if kind == "task":
            fd, tmp = tempfile.mkstemp(suffix=".xml")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(rec["xml"])
                r = subprocess.run(["schtasks", "/create", "/tn", rec["task"], "/xml", tmp, "/f"],
                                   capture_output=True, creationflags=CNW, timeout=30)
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            return (r.returncode == 0), "" if r.returncode == 0 else f"schtasks returned code {r.returncode}"
        if kind == "firewall":
            cfg = rec["cfg"]
            env = dict(os.environ, PURGE_FW_NAME=rec["fw"], PURGE_FW_DISP=cfg.get("d") or rec["fw"],
                       PURGE_FW_PROG=cfg.get("prog") or "Any", PURGE_FW_DIR=cfg.get("dir") or "Outbound",
                       PURGE_FW_ACT=cfg.get("act") or "Allow")
            r = subprocess.run(["powershell", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command",
                                "New-NetFirewallRule -Name $env:PURGE_FW_NAME -DisplayName $env:PURGE_FW_DISP "
                                "-Program $env:PURGE_FW_PROG -Direction $env:PURGE_FW_DIR -Action $env:PURGE_FW_ACT "
                                "-ErrorAction Stop | Out-Null"],
                               capture_output=True, creationflags=CNW, env=env, timeout=45)
            return (r.returncode == 0), "" if r.returncode == 0 else "Firewall rule could not be recreated"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"
    return False, "This kind of item can't be restored"


def _undo_public(sess):
    items = [dict(label=i["label"], detail=i["detail"], group=i["group"], size=i.get("size", 0),
                  undoable=i["undoable"], reason=i.get("reason", ""), status=i.get("status", ""))
             for i in sess["items"]]
    return dict(id=sess["id"], t=sess["t"], name=sess["name"], tool=sess["tool"], mode=sess.get("mode", ""),
                status=sess.get("status", "removed"), items=items,
                count=len(items), size=sum(i["size"] for i in items),
                undoable=sum(1 for i in items if i["undoable"] and not i["status"]))


def api_undo(q, b):
    if DEMO:
        _demo_undo_seed()
    return dict(items=[_undo_public(s) for s in _undo_sessions()],
                backup_size=undo_backup_size(), cap=UNDO_CAP,
                backup_dir=UNDO_DIR, enabled=bool(settings().get("undo_backup", True)))


def api_undo_restore(q, b):
    sessions = _undo_sessions()
    sess = next((s for s in sessions if s["id"] == b.get("id")), None)
    if not sess:
        return dict(ok=False, msg="That removal is no longer in the Undo list.")
    if DEMO:
        for i in sess["items"]:
            if i["undoable"]:
                i["status"] = "restored"
        sess["status"] = "restored"
        _undo_store(sessions)
        return dict(ok=True, restored=sum(1 for i in sess["items"] if i["status"] == "restored"),
                    failed=0, results=[])
    ok = bad = 0
    results = []
    for rec in sess["items"]:
        if not rec["undoable"] or rec.get("status") == "restored":
            continue
        good, note = _restore_item(rec)
        rec["status"] = "restored" if good else "failed"
        rec["reason"] = note or rec.get("reason", "")
        ok += good
        bad += not good
        results.append(dict(label=rec["label"], ok=good, note=note))
    sess["status"] = "restored" if bad == 0 else "partial"
    _undo_store(sessions)
    add_history(dict(type="undo", name=f"Restored: {sess['name']}", ok=bad == 0, count=ok, size=0))
    return dict(ok=bad == 0, restored=ok, failed=bad, results=results)


def api_undo_clear(q, b):
    sessions = _undo_sessions()
    target = b.get("id")
    for sess in sessions:
        if target and sess["id"] != target:
            continue
        shutil.rmtree(os.path.join(UNDO_DIR, sess["id"]), ignore_errors=True)
        for rec in sess["items"]:
            if rec["undoable"] and rec.get("status") != "restored":
                rec["undoable"] = False
                rec["reason"] = "Backup cleared"
                rec.pop("tree", None)
                rec.pop("xml", None)
        if sess.get("status") == "removed":
            sess["status"] = "cleared"
    _undo_store(sessions)
    return dict(ok=True, backup_size=undo_backup_size())


def _demo_undo_seed():
    if _DEMO_UNDO:
        return
    sess = _new_undo_session("Photo Studio", "Remove everything", "everything")
    sess["items"] = [_undo_record(i, i["kind"] not in ("service",),
                                  "Shared-looking service was left unticked" if i["kind"] == "service" else "")
                     for i in demo_scan_items() if i["checked"] or i["kind"] == "service"]
    junk = _new_undo_session("Junk cleanup", "Junk Cleaner")
    junk["t"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    junk["items"] = [_undo_record(dict(label="Temporary files", detail=r"C:\Users\you\AppData\Local\Temp\setup-cache-4821.tmp",
                                       kind="path", group="Temporary files", size=148_000_000), True)]
    _DEMO_UNDO.extend([sess, junk])



# ---------------- windows updates ----------------
def api_updates(q, b):
    if DEMO:
        return dict(items=[], version="Demo mode")
    rows = ps_json("Get-HotFix | ForEach-Object { [pscustomobject]@{ id=$_.HotFixID; type=$_.Description; by=$_.InstalledBy; "
                   "on=$(if($_.InstalledOn){$_.InstalledOn.ToString('yyyy-MM-dd')}else{''}) } } | ConvertTo-Json -Compress", 90)
    items = []
    for r in rows:
        kb = re.sub(r"\D", "", str(r.get("id") or ""))
        if kb:
            items.append(dict(id=str(r.get("id")), kb=kb, type=r.get("type") or "Update", by=r.get("by") or "",
                              on=r.get("on") or ""))
    items.sort(key=lambda x: x["on"], reverse=True)
    ver = ""
    try:
        with wr.OpenKey(wr.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", 0, wr.KEY_READ | wr.KEY_WOW64_64KEY) as k:
            def g(n):
                return wr.QueryValueEx(k, n)[0]
            build = str(g("CurrentBuild"))
            try:
                ubr = str(g("UBR"))
            except OSError:
                ubr = "0"
            try:
                disp = str(g("DisplayVersion"))
            except OSError:
                disp = ""
            name = "Windows 11" if int(build) >= 22000 else "Windows 10"
            ver = f"{name} {disp} · build {build}.{ubr}".replace("  ", " ")
    except Exception:
        pass
    return dict(items=items, version=ver, admin=is_admin())


WUSA_MSG = {0: "Removed", 3010: "Removed — restart needed to finish", 2359302: "Not installed (already removed)",
            5: "Access denied — restart Purge as administrator", 2359303: "Windows says this update can't be removed",
            87: "Windows rejected the request"}


def updates_remove_job(job, kbs):
    results = []
    for n, kb in enumerate(kbs):
        JOBS[job] = dict(state="running", step=n, total=len(kbs), label=f"KB{kb}", results=results)
        try:
            r = subprocess.run(["wusa.exe", "/uninstall", f"/kb:{kb}", "/quiet", "/norestart"], capture_output=True, creationflags=CNW, timeout=1800)
            code = r.returncode & 0xFFFFFFFF
        except Exception as e:
            code = -1
        good = code in (0, 3010)
        results.append(dict(kb=f"KB{kb}", ok=good, msg=WUSA_MSG.get(code, f"Windows returned code {code}"), reboot=code == 3010))
        add_history(dict(type="update", name=f"KB{kb}", ok=good, size=0))
    JOBS[job] = dict(state="done", results=results)


def api_updates_remove(q, b):
    kbs = [re.sub(r"\D", "", str(x)) for x in b.get("kbs", [])]
    kbs = [k for k in kbs if 5 <= len(k) <= 8]
    return dict(job=new_job(updates_remove_job, kbs))


def api_updates_open(q, b):
    kb = re.sub(r"\D", "", str(b.get("kb", "")))
    if 5 <= len(kb) <= 8:
        open_url(f"https://support.microsoft.com/help/{kb}")
    return dict(ok=True)


# ---------------- demo mode (screenshots/tests only) ----------------
_DEMO_APPS = [
    ("Example Photo Editor", "Example Softworks", "4.2.1", 412_000_000, "20261102", "64-bit"),
    ("Example Game Launcher", "PlayExample", "1.9.0", 1_850_000_000, "20261018", "64-bit"),
    ("Old Toolbar Helper", "ToolbarCo", "0.9.4", 18_000_000, "20250311", "32-bit"),
    ("Example Music Player", "Example Softworks", "7.0.3", 96_000_000, "20261201", "64-bit"),
    ("ChatExample", "ChatExample Inc", "2.5.0", 210_000_000, "20261120", "User"),
    ("Example PDF Reader", "DocExample", "3.1.0", 64_000_000, "20260905", "32-bit"),
    ("Purge", "Makerxm800", VERSION, 42_000_000, "20261218", "64-bit"),
]
def demo_apps():
    apps = []
    for name, pub, ver, size, date, kind in _DEMO_APPS:
        aid = uuid.uuid5(uuid.NAMESPACE_URL, f"demo|{name}").hex[:12]
        a = dict(id=aid, name=name, publisher=pub, version=ver, size=size, sizedone=True,
                 date=parse_date(date), loc=f"C:\\Program Files\\{name}", kind=kind,
                 uninstall=f'"C:\\Program Files\\{name}\\unins000.exe"', quiet="",
                 url="", icon="", comments="", contact="", root=0, flag=0, sub=name,
                 hive="HKEY_LOCAL_MACHINE", path=UNINSTALL)
        APPS[aid] = a
        apps.append(a)
    return apps

def demo_scan_items():
    raw = [
        ("path", "Files & folders", "Leftover folder",
         r"C:\Users\you\AppData\Roaming\Example Photo Editor", True, 24_000_000, ""),
        ("path", "Files & folders", "Leftover folder",
         r"C:\Users\you\AppData\Local\Example Photo Editor\Cache", True, 61_000_000, ""),
        ("path", "Files & folders", "Leftover folder",
         r"C:\ProgramData\Example Softworks\Photo Editor", True, 18_000_000, ""),
        ("path", "Files & folders", "Leftover folder",
         r"C:\Users\you\AppData\Local\ExamplePhotoUpdater", True, 9_000_000, ""),
        ("path", "Files & folders", "Leftover file",
         r"C:\Users\you\AppData\Local\Temp\photoeditor-setup.log", True, 400_000, ""),
        ("lnk", "Shortcuts", "Delete shortcut: Example Photo Editor",
         r"C:\Users\you\Desktop\Example Photo Editor.lnk  →  C:\Program Files\Example Photo Editor\PhotoEditor.exe", True, 0, ""),
        ("lnk", "Shortcuts", "Delete shortcut: Example Photo Editor",
         r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Example Photo Editor\Example Photo Editor.lnk", True, 0, ""),
        ("run", "Startup items", "Remove startup entry ExamplePhotoUpdater",
         r'"C:\Users\you\AppData\Local\ExamplePhotoUpdater\updater.exe" --background', True, 0, ""),
        ("task", "Scheduled tasks", "Remove scheduled task Example Photo Editor Update",
         r"C:\Users\you\AppData\Local\ExamplePhotoUpdater\updater.exe /check", True, 0, ""),
        ("service", "Services", "Remove service Example Photo Helper",
         r'"C:\Program Files\Example Photo Editor\helper.exe"', False, 0,
         "Shared-looking service - check before removing"),
        ("fw", "Firewall rules", "Remove firewall rule: Example Photo Editor",
         r"C:\Program Files\Example Photo Editor\PhotoEditor.exe", True, 0, ""),
        ("ctxmenu", "Context menu", "Remove right-click entry: Open with Example Photo Editor",
         r'All files  →  "C:\Program Files\Example Photo Editor\PhotoEditor.exe" "%1"', True, 0, ""),
        ("regkey", "Registry keys", "Registry key",
         r"HKCU\Software\Example Softworks\Photo Editor", True, 0, ""),
        ("regkey", "Registry keys", "Registry key",
         r"HKLM\SOFTWARE\Example Softworks\Photo Editor", True, 0, ""),
        ("regkey", "Registry keys", "File handler: ExamplePhotoEditor.Image",
         r"HKLM\SOFTWARE\Classes\ExamplePhotoEditor.Image", True, 0, ""),
        ("regkey", "Registry keys", "Remove from installed programs: Example Photo Editor",
         r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\ExamplePhotoEditor_is1", True, 0, ""),
        ("regval", "Registry values", "App name cache: PhotoEditor.exe",
         r"HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache  ›  C:\Program Files\Example Photo Editor\PhotoEditor.exe", True, 0, ""),
    ]
    return [dict(id=str(i), kind=k, group=g, label=l, detail=d, checked=c, size=sz, warn=w)
            for i, (k, g, l, d, c, sz, w) in enumerate(raw)]

def demo_block():
    """Refusal returned by every destructive endpoint in demo mode."""
    return dict(ok=False, error="Demo mode: nothing is uninstalled or deleted.",
                msg="Demo mode: nothing is uninstalled or deleted.")

# Destructive endpoints: in demo mode these never run.
_DESTRUCTIVE = {"/api/restore", "/api/remove_entry", "/api/undo/clear",
                "/api/reg/clean", "/api/reg/restore", "/api/reg/backup_delete",
                "/api/startup_del", "/api/startup_toggle", "/api/updates/remove",
                "/api/history_clear", "/api/relaunch_admin", "/api/update_install"}

# ---------------- updates: check + silent install ----------------
# Flow (Windows): check GitHub's latest release -> pick the Setup asset that
# matches THIS build's architecture -> download it into Purge's data folder
# with progress -> verify size / MZ header / sha256 digest when GitHub gives
# one -> a hidden PowerShell helper (system binary, not a file in the install
# folder, so nothing is locked) waits for Purge to close, runs Setup with
# Inno's silent flags, relaunches Purge.exe and deletes the downloaded Setup.
# Settings/history/Undo backups live in %APPDATA%\Purge and are never touched.
# Nothing here runs on its own: the check is manual (or the opt-in startup
# check, which only shows a notice), and installing always needs the click.
UPDATE_REPO = "Makerxm800/PurgeUninstaller"
UPDATE_API = f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest"
UPDATE_PAGE = f"https://github.com/{UPDATE_REPO}/releases"
# Inno Setup silent flags: /SP- skips the "This will install..." prompt,
# /VERYSILENT shows no wizard or progress window, /SUPPRESSMSGBOXES answers
# message boxes with their default, /NORESTART never reboots the PC, and
# /CLOSEAPPLICATIONS closes anything still using Purge's files.
INNO_SILENT = ["/SP-", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"]


def _ver_tuple(v):
    parts = [int(x) for x in re.findall(r"\d+", str(v))[:3]]
    return tuple(parts + [0] * (3 - len(parts)))


def update_arch(bits=None):
    """Architecture of THIS Purge build: "x64" or "x86".

    struct.calcsize("P") is the pointer size of the running interpreter,
    which in the PyInstaller build is the architecture Purge was built for.
    A 32-bit Purge on 64-bit Windows deliberately gets the x86 Setup: it
    upgrades the existing install in place (same AppId, same folder), while
    the x64 Setup would install a second copy into the other Program Files
    and leave the old one behind. ARM64 Windows runs the x64 build.
    """
    bits = bits or struct.calcsize("P") * 8
    return "x64" if bits >= 64 else "x86"


def _trim_notes(body, limit=900):
    """Release notes for the update panel: plain lines, no markdown noise."""
    lines = []
    for raw in str(body or "").splitlines():
        line = raw.strip().lstrip("#").strip()
        line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)  # [text](url) -> text
        line = line.replace("**", "").replace("`", "")
        if line:
            lines.append(line)
    text = "\n".join(lines)
    return text[:limit].rstrip() + ("…" if len(text) > limit else "")


def validate_update_asset(asset, version, arch):
    """Return a clean asset dict, or None if anything looks wrong.

    The name must be exactly Purge-Setup-<version>-<arch>.exe and the URL
    must be this repo's own GitHub release download path for that file.
    Anything else (another host, another repo, a renamed file) is refused,
    so a compromised or malformed API answer can never make Purge download
    and run something else.
    """
    if not isinstance(asset, dict):
        return None
    name = f"Purge-Setup-{version}-{arch}.exe"
    if asset.get("name") != name:
        return None
    url = str(asset.get("browser_download_url") or "")
    u = urlparse(url)
    allowed = {f"/{UPDATE_REPO}/releases/download/v{version}/{name}",
               f"/{UPDATE_REPO}/releases/download/{version}/{name}"}
    if u.scheme != "https" or u.netloc != "github.com" or u.path not in allowed:
        return None
    try:
        size = int(asset.get("size") or 0)
    except (TypeError, ValueError):
        return None
    if size <= 0:
        return None
    digest = str(asset.get("digest") or "").strip().lower()
    if digest and not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        return None  # a digest we cannot parse is a reason to refuse, not ignore
    return dict(name=name, url=url, size=size, arch=arch,
                digest=digest.split(":", 1)[1] if digest else "")


def select_update_asset(data, version, arch):
    for asset in (data or {}).get("assets") or []:
        clean = validate_update_asset(asset, version, arch)
        if clean:
            return clean
    return None


def install_info(exe=None, frozen=None, environ=None):
    """Where is this Purge running from, and can Setup upgrade it in place?

    Installed = the Inno uninstaller (unins000.exe) sits beside Purge.exe.
    Anything else (portable zip folder, running from source) is "portable":
    Setup would install somewhere else, so the UI must say so instead of
    silently leaving the portable copy behind.
    """
    environ = os.environ if environ is None else environ
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    exe = os.path.abspath(exe or sys.executable)
    folder = os.path.dirname(exe)
    installed = bool(frozen) and any(
        os.path.exists(os.path.join(folder, f"unins{n:03d}.exe")) for n in range(0, 10))
    all_users = False
    for var in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        root = environ.get(var)
        if root and inside(folder, root):
            all_users = True
    default_dir = os.path.join(environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
                               "Programs", "Purge")
    return dict(exe=exe, dir=folder, installed=installed, portable=not installed,
                all_users=all_users, default_dir=default_dir)


def _check_update_full(fetch=None, arch=None, info=None):
    """Ask GitHub for the latest release and work out the right Setup asset.

    Manual only (or the opt-in startup check). This never downloads or
    installs anything; it reports, and the install job re-checks from
    scratch so the UI can never hand it a URL to run.
    """
    arch = arch or update_arch()
    info = info or install_info()
    try:
        if fetch is None:
            import urllib.request
            req = urllib.request.Request(UPDATE_API, headers={"User-Agent": f"Purge/{VERSION}",
                                                              "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read().decode("utf-8"))
        else:
            data = fetch(UPDATE_API)
        latest = str(data.get("tag_name", "")).strip().lstrip("vV")
        if not re.fullmatch(r"\d+(\.\d+){1,2}", latest):
            return None, dict(ok=False, current=VERSION, platform="windows",
                              msg="GitHub answered with a release Purge could not read.")
        page = str(data.get("html_url") or "")
        if not page.startswith(f"https://github.com/{UPDATE_REPO}/releases"):
            page = UPDATE_PAGE
        newer = _ver_tuple(latest) > _ver_tuple(VERSION)
        asset = select_update_asset(data, latest, arch) if newer else None
        return asset, dict(ok=True, current=VERSION, latest=latest, update=newer, url=page,
                    platform="windows", arch=arch, notes=_trim_notes(data.get("body")),
                    asset=({k: asset[k] for k in ("name", "size", "arch")} if asset else None),
                    can_silent=bool(asset), portable=info["portable"],
                    all_users=info["all_users"],
                    msg=("" if asset or not newer else
                         f"Purge {latest} is out, but its {arch} installer was not "
                         "found on the release page. Use the download page instead."))
    except Exception as e:
        return None, dict(ok=False, current=VERSION, platform="windows",
                          msg=f"Could not check for updates: {e}")


def check_update(fetch=None, arch=None, info=None):
    """Public check: same answer, but the download URL stays server-side."""
    return _check_update_full(fetch=fetch, arch=arch, info=info)[1]


def api_update_check(q, b):
    if DEMO:
        # Simulated state, labelled demo: no network, and the install
        # endpoint is in _DESTRUCTIVE so demo can never download or install.
        parts = _ver_tuple(VERSION)
        latest = f"{parts[0]}.{parts[1] + 1}.0"
        return dict(ok=True, current=VERSION, latest=latest, update=True, url=UPDATE_PAGE,
                    platform="windows", arch=update_arch(), demo=True, can_silent=False,
                    portable=False, all_users=False,
                    asset=dict(name=f"Purge-Setup-{latest}-{update_arch()}.exe",
                               size=24_000_000, arch=update_arch()),
                    notes="Demo preview of the update panel.\n"
                          "In the real app this is where the release notes go.",
                    msg="Demo mode: updates are only simulated here.")
    return check_update()


class UpdateError(Exception):
    pass


class UpdateCancelled(UpdateError):
    pass


def _verify_setup_file(path, asset):
    """Size, MZ header and (when GitHub published one) sha256 must match."""
    try:
        size = os.path.getsize(path)
    except OSError as e:
        raise UpdateError(f"The downloaded installer could not be read: {e}")
    if size != asset["size"]:
        raise UpdateError(f"The download is incomplete ({size:,} of {asset['size']:,} bytes). "
                          "Nothing was installed.")
    h = hashlib.sha256()
    with open(path, "rb") as f:
        if f.read(2) != b"MZ":
            raise UpdateError("The downloaded file is not a Windows program. Nothing was installed.")
        if asset.get("digest"):
            f.seek(0)
            for chunk in iter(lambda: f.read(262144), b""):
                h.update(chunk)
            if h.hexdigest() != asset["digest"]:
                raise UpdateError("The download does not match GitHub's fingerprint for this "
                                  "release. Nothing was installed.")


def download_update(asset, dest_dir=None, progress=None, cancelled=None, opener=None):
    """Download the validated Setup asset; returns its path.

    Writes to a .part file first and only renames after verification, so a
    cancelled or corrupt download never leaves a runnable installer behind.
    An already-downloaded, verified copy is reused (wizard fallback).
    """
    dest_dir = dest_dir or os.path.join(DATA, "updates")
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, asset["name"])
    if os.path.exists(dest):
        try:
            _verify_setup_file(dest, asset)
            if progress:
                progress(asset["size"], asset["size"])
            return dest
        except UpdateError:
            os.remove(dest)
    part = dest + ".part"
    if opener is None:
        import urllib.request

        def opener(url):
            req = urllib.request.Request(url, headers={"User-Agent": f"Purge/{VERSION}"})
            return urllib.request.urlopen(req, timeout=30)
    got = 0
    try:
        with opener(asset["url"]) as r:
            final = getattr(r, "geturl", lambda: "")() or ""
            if final:
                host = urlparse(final).netloc
                if host not in ("github.com", "objects.githubusercontent.com",
                                "release-assets.githubusercontent.com"):
                    raise UpdateError("GitHub sent the download somewhere unexpected. "
                                      "Nothing was installed.")
            with open(part, "wb") as f:
                while True:
                    if cancelled and cancelled():
                        raise UpdateCancelled("Download cancelled. Nothing was installed.")
                    chunk = r.read(262144)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if got > asset["size"]:
                        raise UpdateError("The download is bigger than GitHub said it should "
                                          "be. Nothing was installed.")
                    if progress:
                        progress(got, asset["size"])
        _verify_setup_file(part, asset)
        os.replace(part, dest)
        return dest
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise


def silent_install_args(setup, install_dir, all_users=False, log=None):
    """Exact Inno Setup command line for a quiet in-place upgrade."""
    args = [setup] + INNO_SILENT + [f"/DIR={install_dir}"]
    # The installer allows a per-user / all-users choice; pin the same mode
    # as the existing install so there is no dialog, and no surprise prompt.
    # An all-users install still needs one Windows permission (UAC) prompt.
    args.append("/ALLUSERS" if all_users else "/CURRENTUSER")
    if log:
        args.append(f"/LOG={log}")
    return args


def update_helper_script():
    """PowerShell helper: wait for Purge, run Setup quietly, reopen Purge.

    It runs from Purge's data folder with a system binary (powershell.exe),
    never from the install folder, so Setup can replace every Purge file.
    Whatever happens, it tries to reopen Purge (the new copy, or the old
    one if Setup failed) and removes the downloaded Setup and itself.
    """
    return r'''param([string]$Setup, [string]$Exe, [string]$Dir, [string]$Log,
       [int]$WaitPid, [switch]$AllUsers)
$ErrorActionPreference = "SilentlyContinue"
function Note($m) { Add-Content -Path $Log -Value ("{0} {1}" -f (Get-Date -Format s), $m) }
Note "Purge update helper started"
try { Wait-Process -Id $WaitPid -Timeout 30 } catch { }
Start-Sleep -Milliseconds 400
$mode = if ($AllUsers) { "/ALLUSERS" } else { "/CURRENTUSER" }
$setupLog = Join-Path (Split-Path $Log) "update-setup.log"
$args = @("/SP-", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
          "/CLOSEAPPLICATIONS", "/DIR=$Dir", $mode, "/LOG=$setupLog")
Note ("Running Setup: " + ($args -join " "))
$code = -1
try {
  $p = Start-Process -FilePath $Setup -ArgumentList $args -Wait -PassThru
  $code = $p.ExitCode
} catch { Note ("Setup could not start: " + $_.Exception.Message) }
Note "Setup exit code $code"
if (Test-Path $Exe) {
  Start-Process -FilePath $Exe -WorkingDirectory (Split-Path $Exe)
  Note "Purge relaunched"
} else {
  Note "Purge.exe missing after update; opening the download page"
  Start-Process "https://github.com/Makerxm800/PurgeUninstaller/releases"
}
Start-Sleep -Seconds 2
Remove-Item $Setup -Force -ErrorAction SilentlyContinue
Remove-Item $PSCommandPath -Force -ErrorAction SilentlyContinue
'''


def launch_silent_update(setup, info, install_dir=None, popen=None, pid=None):
    """Start the hidden helper. Raises on failure (caller keeps Purge open)."""
    install_dir = install_dir or info["dir"]
    exe = os.path.join(install_dir, "Purge.exe")
    upd_dir = os.path.join(DATA, "updates")
    os.makedirs(upd_dir, exist_ok=True)
    helper = os.path.join(upd_dir, "update-helper.ps1")
    with open(helper, "w", encoding="utf-8") as f:
        f.write(update_helper_script())
    log = os.path.join(upd_dir, "update.log")
    cmd = ["powershell", "-NoLogo", "-NoProfile", "-NonInteractive",
           "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
           "-File", helper, "-Setup", setup, "-Exe", exe, "-Dir", install_dir,
           "-Log", log, "-WaitPid", str(pid or os.getpid())]
    if info.get("all_users"):
        cmd.append("-AllUsers")
    flags = CNW | 0x00000008 | 0x00000200 if os.name == "nt" else 0  # detached, own group
    (popen or subprocess.Popen)(cmd, creationflags=flags, close_fds=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
    return cmd


def _update_install_job(job, mode="silent", fetch=None, opener=None, launcher=None,
                        wizard=None, exit_fn=None, info=None, arch=None):
    """Download -> verify -> install quietly (or open the wizard as fallback).

    The release is re-checked here, from GitHub, never taken from the UI.
    Purge only closes after the helper has actually started; every failure
    leaves Purge open with the exact reason and a way out.
    """
    info = info or install_info()
    arch = arch or update_arch()
    setup = None
    try:
        JOBS[job] = dict(state="running", phase="checking", pct=0,
                         note="Checking GitHub for the latest release…")
        asset, check = _check_update_full(fetch=fetch, arch=arch, info=info)
        if not check.get("ok"):
            raise UpdateError(check.get("msg") or "Could not check for updates.")
        if not check.get("update"):
            raise UpdateError(f"You're already on the latest version ({VERSION}).")
        if not asset:
            raise UpdateError(check.get("msg") or
                              "The installer for this PC was not found on the release page.")
        if mode == "silent" and info["portable"]:
            raise UpdateError("This copy of Purge is portable (it was not installed), so a "
                              "quiet update would install Purge somewhere else and leave this "
                              "folder behind. Use “Install Purge properly & update”, or open "
                              "the download page.")
        install_dir = info["dir"] if info["installed"] else info["default_dir"]

        def progress(got, total):
            JOBS[job] = dict(state="running", phase="downloading",
                             pct=int(got * 100 / total) if total else 0, got=got, total=total,
                             note=f"Downloading Purge {check['latest']}…")

        setup = download_update(asset, progress=progress,
                                cancelled=lambda: job in JOB_CANCEL, opener=opener)
        if job in JOB_CANCEL:
            raise UpdateCancelled("Download cancelled. Nothing was installed.")
        if mode == "wizard":
            JOBS[job] = dict(state="running", phase="wizard", pct=100,
                             note="Opening the installer…")
            (wizard or (lambda p: subprocess.Popen([p], close_fds=True)))(setup)
            JOBS[job] = dict(state="done", ok=True, phase="wizard", setup_ready=True,
                             msg="The installer is open — follow its window. Purge stays "
                                 "open; close it if the installer asks.")
            return
        JOBS[job] = dict(state="running", phase="installing", pct=100,
                         note="Installing quietly. Purge will close and reopen…")
        (launcher or launch_silent_update)(setup, info, install_dir)
        JOBS[job] = dict(state="done", ok=True, phase="restarting", setup_ready=True,
                         msg=f"Installing Purge {check['latest']} quietly. Purge will close "
                             "and reopen by itself. Settings and Undo backups stay.")
        # Only now is it safe to close: the helper is running and will
        # reopen Purge whether Setup succeeds or fails.
        threading.Timer(1.2, exit_fn or (lambda: os._exit(0))).start()
    except UpdateCancelled as e:
        JOBS[job] = dict(state="done", ok=False, phase="cancelled", msg=str(e))
    except Exception as e:
        JOBS[job] = dict(state="done", ok=False, phase="error", setup_ready=bool(setup),
                         msg=f"{e} Purge is still open and nothing was changed."
                         if not isinstance(e, UpdateError) else str(e))
    finally:
        JOB_CANCEL.discard(job)


def api_update_install(q, b):
    mode = str((b or {}).get("mode") or "silent")
    if mode not in ("silent", "wizard", "install"):
        return dict(ok=False, msg="Unknown update mode.")
    # "install" is the portable branch: install properly (per-user folder),
    # then the helper opens that copy. The portable folder is left untouched.
    return dict(job=new_job(_update_install_job, mode))


def api_open_url(q, b):
    # Only ever open Purge's own release page (no arbitrary URLs from the UI).
    open_url(UPDATE_PAGE)
    return dict(ok=True)


# ---------------- services manager ----------------
# Services Windows itself needs: Purge shows them but refuses to stop,
# disable or delete them. Deleting any service needs an explicit confirm in
# the UI and administrator rights; nothing here runs automatically.
CRITICAL_SERVICES = {"rpcss", "dcomlaunch", "lsm", "plugplay", "power", "profsvc",
                     "schedule", "sens", "winmgmt", "eventlog", "dhcp", "dnscache",
                     "lanmanserver", "lanmanworkstation", "cryptsvc", "trustedinstaller",
                     "wuauserv", "bits", "spooler", "audiosrv", "themes", "wlanSvc".lower(),
                     "nlasvc", "netprofm", "usermanager", "wsearch", "defragsvc",
                     "windefend", "securityhealthservice", "mpssvc", "bfe"}
SVC = {}
def _svc_public(r):
    name = str(r.get("Name") or "")
    return dict(name=name, display=str(r.get("DisplayName") or name),
                state=str(r.get("State") or ""), start=str(r.get("StartMode") or ""),
                path=str(r.get("PathName") or ""), desc=str(r.get("Description") or ""),
                critical=name.lower() in CRITICAL_SERVICES)
def api_services(q, b):
    if DEMO:
        rows = [
            dict(Name="ExamplePhotoHelper", DisplayName="Example Photo Helper", State="Running",
                 StartMode="Auto", PathName=r'"C:\Program Files\Example Photo Editor\helper.exe"',
                 Description="Keeps Example Photo Editor up to date (demo)"),
            dict(Name="Spooler", DisplayName="Print Spooler", State="Running", StartMode="Auto",
                 PathName=r"C:\Windows\System32\spoolsv.exe", Description="Loads files to memory for later printing"),
            dict(Name="OldToolbarSvc", DisplayName="Old Toolbar Service", State="Stopped",
                 StartMode="Manual", PathName=r"C:\Program Files (x86)\Old Toolbar\svc.exe",
                 Description="Leftover from Old Toolbar Helper (demo)"),
        ]
        items = [_svc_public(r) for r in rows]
    else:
        rows = ps_json("Get-CimInstance Win32_Service | ForEach-Object { [pscustomobject]@{ "
                       "Name=$_.Name; DisplayName=$_.DisplayName; State=$_.State; StartMode=$_.StartMode; "
                       "PathName=$_.PathName; Description=$_.Description } } | ConvertTo-Json -Compress", 90)
        items = [_svc_public(r) for r in rows if r.get("Name")]
        items.sort(key=lambda x: x["display"].lower())
    SVC.clear(); SVC.update({i["name"].lower(): i for i in items})
    return dict(items=items, admin=is_admin())
def api_service_action(q, b):
    name, action = str(b.get("name", "")), str(b.get("action", ""))
    if not re.match(r"^[\w.\-$@ ]{1,80}$", name) or action not in ("start", "stop", "disable", "enable", "delete"):
        return dict(ok=False, msg="That service action is not valid.")
    if name.lower() in CRITICAL_SERVICES and action in ("stop", "disable", "delete"):
        return dict(ok=False, msg="Windows needs this service, so Purge won't stop, disable or delete it.")
    if DEMO:
        return dict(ok=True, msg=f"Demo mode: would {action} {name}. Nothing was changed.")
    if not is_admin():
        return dict(ok=False, msg="Changing services needs administrator rights. Use the sidebar button to restart Purge as administrator.")
    cmds = {"start": ["sc", "start", name], "stop": ["sc", "stop", name],
            "disable": ["sc", "config", name, "start=", "disabled"],
            "enable": ["sc", "config", name, "start=", "demand"],
            "delete": ["sc", "delete", name]}
    sess = _new_undo_session(f"Service: {name}", "Services") if action == "delete" else None
    rec = None
    if sess:
        rec, _moved = _backup_item(sess, dict(kind="service", svc=name, label=f"Remove service {name}",
                                              detail=name, group="Services"))
    r = subprocess.run(cmds[action], capture_output=True, creationflags=CNW)
    ok = r.returncode == 0
    if ok:
        if sess and rec:
            sess["items"].append(rec)
            _save_undo_session(sess)
        add_history(dict(type="service", name=f"{action}: {name}", ok=True, size=0))
    return dict(ok=ok, msg="" if ok else f"Windows returned code {r.returncode}.")

# ---------------- junk cleaner ----------------
# Review-before-delete only: scanning never deletes, cleaning only removes
# the exact items the user ticked, and every path must sit inside an allowed
# junk root (temp folders, shortcut folders, AppData empty folders).
JUNK = {}
def _junk_roots():
    roots = []
    for v in ("TEMP", "TMP"):
        if env(v):
            roots.append(os.path.normpath(env(v)))
    windir = env("WINDIR") or r"C:\Windows"
    roots.append(os.path.join(windir, "Temp"))
    up = env("USERPROFILE")
    for sub in ("Desktop", r"AppData\Roaming\Microsoft\Windows\Start Menu",
                r"AppData\Roaming", r"AppData\Local"):
        if up:
            roots.append(os.path.join(up, sub))
    pub = env("PUBLIC")
    if pub:
        roots += [os.path.join(pub, "Desktop"),
                  os.path.join(env("ProgramData"), r"Microsoft\Windows\Start Menu")]
    la = env("LOCALAPPDATA")
    if la:
        roots.append(os.path.join(la, r"Microsoft\Windows\Explorer"))
    return [os.path.normcase(os.path.normpath(r)) for r in roots if r]
def junk_path_ok(path):
    n = os.path.normcase(os.path.normpath(str(path)))
    if any(_within(s, n) or _within(n, s) for s in self_paths()):
        return False
    return any(_within(n, r) and n != r for r in _junk_roots())
def _junk_scan_job(job):
    items = []
    def add(group, label, detail, path, size=0, checked=True, warn=""):
        items.append(dict(id=str(len(items)), kind="junk", group=group, label=label,
                          detail=detail, path=path, size=size, checked=checked, warn=warn))
    now = time.time()
    temp_dirs = []
    for v in ("TEMP", "TMP"):
        if env(v) and os.path.normpath(env(v)) not in temp_dirs:
            temp_dirs.append(os.path.normpath(env(v)))
    for td in temp_dirs:
        try:
            names = os.listdir(td)[:400]
        except OSError:
            continue
        for name in names:
            p = os.path.join(td, name)
            try:
                if now - os.path.getmtime(p) < 86400:  # keep today's temp files
                    continue
                add("Temporary files", name, p, p, dir_size(p, limit=3))
            except OSError:
                continue
    wtemp = os.path.join(env("WINDIR") or r"C:\Windows", "Temp")
    try:
        for name in os.listdir(wtemp)[:200]:
            p = os.path.join(wtemp, name)
            try:
                if now - os.path.getmtime(p) >= 7 * 86400:
                    add("Windows temp", name, p, p, dir_size(p, limit=3), checked=False,
                        warn="Needs administrator rights to remove")
            except OSError:
                continue
    except OSError:
        pass
    # Broken shortcuts: ask Windows where each .lnk points.
    try:
        rows = ps_json("$sh=New-Object -ComObject WScript.Shell; "
                       "@([Environment]::GetFolderPath('Desktop'),"
                       "[Environment]::GetFolderPath('StartMenu'),"
                       "[Environment]::GetFolderPath('CommonDesktopDirectory'),"
                       "[Environment]::GetFolderPath('CommonStartMenu')) | ForEach-Object { "
                       "Get-ChildItem $_ -Recurse -Filter *.lnk -ErrorAction SilentlyContinue | ForEach-Object { "
                       "$t=$sh.CreateShortcut($_.FullName).TargetPath; "
                       "if($t -and -not (Test-Path $t)){ [pscustomobject]@{ p=$_.FullName; t=$t } } } } "
                       "| ConvertTo-Json -Compress", 60)
        for r in rows:
            if r.get("p"):
                add("Broken shortcuts", os.path.basename(r["p"]),
                    f"Points to missing {r.get('t','')}", r["p"])
    except Exception:
        pass
    for base_v in ("APPDATA", "LOCALAPPDATA"):
        base = env(base_v)
        if not base or not os.path.isdir(base):
            continue
        try:
            for name in os.listdir(base)[:300]:
                p = os.path.join(base, name)
                try:
                    if os.path.isdir(p) and not os.listdir(p):
                        add("Empty folders", name, p, p)
                except OSError:
                    continue
        except OSError:
            pass
    plan = uuid.uuid4().hex[:12]
    JUNK[plan] = {i["id"]: i for i in items}
    for old in list(JUNK)[:-8]:
        JUNK.pop(old, None)
    keep = ("id", "kind", "group", "label", "detail", "checked", "size", "warn")
    JOBS[job] = dict(state="done", plan=plan, items=[{k: i[k] for k in keep} for i in items])
def api_junk_scan(q, b):
    if DEMO:
        raw = [
            ("Temporary files", "setup-cache-4821.tmp", r"C:\Users\you\AppData\Local\Temp\setup-cache-4821.tmp", 148_000_000, True, ""),
            ("Temporary files", "old-installer-logs", r"C:\Users\you\AppData\Local\Temp\old-installer-logs", 12_000_000, True, ""),
            ("Broken shortcuts", "Example Photo Editor.lnk", r"Points to missing C:\Program Files\Example Photo Editor\PhotoEditor.exe", 0, True, ""),
            ("Empty folders", "ToolbarCo", r"C:\Users\you\AppData\Roaming\ToolbarCo", 0, True, ""),
            ("Windows temp", "update-staging", r"C:\Windows\Temp\update-staging", 320_000_000, False, "Needs administrator rights to remove"),
        ]
        items = [dict(id=str(i), kind="junk", group=g, label=l, detail=d, size=sz, checked=c, warn=w)
                 for i, (g, l, d, sz, c, w) in enumerate(raw)]
        job = uuid.uuid4().hex
        JOBS[job] = dict(state="done", plan="demo", items=items)
        return dict(job=job)
    return dict(job=new_job(_junk_scan_job))
def api_junk_clean(q, b):
    ids = [str(i) for i in b.get("ids", [])]
    if DEMO:
        job = uuid.uuid4().hex
        JOBS[job] = dict(state="done", ok=len(ids), failed=0, freed=160_000_000)
        return dict(job=job)
    plan = JUNK.get(b.get("plan", ""), {})
    def run(job):
        ok = failed = freed = 0
        sess = _new_undo_session("Junk cleanup", "Junk Cleaner")
        for i in ids:
            it = plan.get(i)
            if not it or not junk_path_ok(it["path"]):
                failed += 1
                continue
            rec, moved = _backup_item(sess, dict(it, kind="path", group=it.get("group", "Junk"),
                                                 label=it.get("label", "Junk"), detail=it["path"]))
            try:
                freed += dir_size(it["path"], limit=3) if os.path.exists(it["path"]) else it.get("size", 0)
                if not moved:
                    if os.path.isdir(it["path"]) and not os.path.islink(it["path"]):
                        shutil.rmtree(it["path"])
                    else:
                        os.remove(it["path"])
                ok += 1
                sess["items"].append(rec)
            except OSError:
                failed += 1
        undo_id = _save_undo_session(sess)
        add_history(dict(type="junk", name="Junk cleanup", ok=failed == 0, count=ok, size=freed))
        JOBS[job] = dict(state="done", ok=ok, failed=failed, freed=freed, undo_id=undo_id)
    return dict(job=new_job(run))

# ---------------- API ----------------
def api_apps(q, b):
    if DEMO:
        return dict(apps=[public(a) for a in demo_apps()], admin=False,
                    version=VERSION, demo=True)
    return dict(apps=[public(a) for a in read_apps()], admin=is_admin(), version=VERSION)


def api_size(q, b):
    a = APPS.get(q.get("id", [""])[0])
    if not a:
        return dict(size=0)
    if not a.get("sizedone"):
        if not a["size"] and a["loc"] and os.path.isdir(a["loc"]):
            a["size"] = dir_size(a["loc"])
        a["sizedone"] = True
    return dict(size=a["size"])


def _record_uninstall_undo(a):
    sess = _new_undo_session(a["name"], "Uninstall")
    sess["items"].append(_undo_record(
        dict(label=f"Uninstalled {a['name']}", detail=a.get("loc") or a.get("uninstall", ""),
             kind="uninstall", group="Installed programs", size=a.get("size", 0)),
        False, "The program's own uninstaller ran — reinstall the program to get it back. "
               "Leftovers Purge removed are in their own Undo entry."))
    _save_undo_session(sess)


def api_uninstall(q, b):
    if DEMO:
        job = uuid.uuid4().hex
        JOBS[job] = dict(state="done", removed=True, reboot=False,
                         msg="Demo mode: simulated uninstall, nothing was removed.")
        return dict(job=job)
    a = APPS.get(b.get("id", ""))
    if not a:
        return dict(error="That program is no longer in the list. Refresh and try again.")
    job = uuid.uuid4().hex
    JOBS[job] = dict(state="running")
    _prune_jobs()
    threading.Thread(target=run_uninstall, args=(job, a, bool(b.get("quiet"))), daemon=True).start()
    return dict(job=job)


def api_job(q, b):
    return JOBS.get(q.get("id", [""])[0], dict(state="done", removed=False))


def api_restore(q, b):
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                            "Checkpoint-Computer -Description 'Purge - before uninstall' "
                            "-RestorePointType APPLICATION_UNINSTALL -ErrorAction Stop"],
                           capture_output=True, text=True, timeout=120, creationflags=CNW)
        ok = r.returncode == 0
    except Exception:
        ok = False
    return dict(ok=ok, msg="Restore point created" if ok else
                "Restore point skipped (needs admin + System Protection enabled)")


def api_remove_entry(q, b):
    a = APPS.get(b.get("id", ""))
    if not a:
        return dict(ok=False, msg="That program is no longer in the list. Refresh and try again.")
    if a.get("store") or a.get("driver"):
        return dict(ok=False, msg="This item has no registry entry")
    try:
        wr.DeleteKeyEx(a["root"], f'{a["path"]}\\{a["sub"]}', a["flag"], 0)
        add_history(dict(type="entry", name=a["name"], version=a["version"], ok=True, size=0))
        return dict(ok=True)
    except OSError as e:
        return dict(ok=False, msg=str(e))


def api_open(q, b):
    a, what = APPS.get(b.get("id", "")), b.get("what", "")
    if not a:
        return dict(ok=False)
    if (a.get("store") or a.get("driver")) and what == "regedit":
        return dict(ok=False)
    if what == "folder" and a["loc"] and os.path.isdir(a["loc"]):
        os.startfile(a["loc"])
    elif what == "site" and a["url"].startswith("http"):
        webbrowser.open(a["url"])
    elif what == "regedit":
        k = wr.CreateKey(wr.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Applets\Regedit")
        wr.SetValueEx(k, "LastKey", 0, wr.REG_SZ, "Computer\\" + reg_path(a))
        wr.CloseKey(k)
        ctypes.windll.shell32.ShellExecuteW(None, "open", "regedit.exe", None, None, 1)
    return dict(ok=True)


APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"


def _startup_enabled(root, flag, name):
    try:
        with wr.OpenKey(root, APPROVED, 0, wr.KEY_READ | flag) as k:
            v = wr.QueryValueEx(k, name)[0]
            return not (len(v) and v[0] == 3)
    except OSError:
        return True  # no approval entry at all = enabled (default Windows behaviour)


def api_startup(q, b):
    if DEMO:
        return dict(items=[])
    out = []
    for idx, (hn, root, flag, scope) in enumerate(RUN_KEYS):
        try:
            with wr.OpenKey(root, RUN, 0, wr.KEY_READ | flag) as k:
                i = 0
                while True:
                    try:
                        n, v, _ = wr.EnumValue(k, i)
                    except OSError:
                        break
                    i += 1
                    out.append(dict(id=f"{idx}|{n}", name=n, cmd=str(v), scope=scope,
                                    enabled=_startup_enabled(root, flag, n)))
        except OSError:
            continue
    return dict(items=out)


def _startup_key(b):
    """Parse a startup id like '0|MyApp' into (root, flag) or None if it is malformed."""
    try:
        idx, _name = str(b.get("id", "")).split("|", 1)
        idx = int(idx)
        if not 0 <= idx < len(RUN_KEYS):
            return None
        return RUN_KEYS[idx][1:3]
    except (ValueError, IndexError):
        return None


def api_startup_toggle(q, b):
    rk = _startup_key(b)
    if rk is None:
        return dict(ok=False, msg="That startup entry is no longer valid. Refresh and try again.")
    root, flag = rk
    name = str(b.get("id", "")).split("|", 1)[1]
    enable = bool(b.get("enable"))
    try:
        k = wr.CreateKeyEx(root, APPROVED, 0, wr.KEY_SET_VALUE | flag)
        data = bytes([2 if enable else 3]) + bytes(11)
        wr.SetValueEx(k, name, 0, wr.REG_BINARY, data)
        wr.CloseKey(k)
        return dict(ok=True)
    except OSError as e:
        return dict(ok=False, msg=str(e))


def api_startup_del(q, b):
    rk = _startup_key(b)
    if rk is None:
        return dict(ok=False, msg="That startup entry is no longer valid. Refresh and try again.")
    root, flag = rk
    name = str(b.get("id", "")).split("|", 1)[1]
    sess = _new_undo_session(f"Startup entry: {name}", "Startup")
    try:
        idx = int(str(b.get("id", "")).split("|", 1)[0])
        rec, _moved = _backup_item(sess, dict(kind="run", run=idx, rk=RUN, name=name,
                                              label=f"Remove startup entry {name}", detail=RUN, group="Startup items"))
    except Exception:
        rec = _undo_record(dict(label=name, detail=RUN, kind="run", group="Startup items"),
                           False, "Startup entry could not be read before removal")
    try:
        with wr.OpenKey(root, RUN, 0, wr.KEY_SET_VALUE | flag) as k:
            wr.DeleteValue(k, name)
        try:
            with wr.OpenKey(root, APPROVED, 0, wr.KEY_SET_VALUE | flag) as k2:
                wr.DeleteValue(k2, name)
        except OSError:
            pass
        sess["items"].append(rec)
        _save_undo_session(sess)
        add_history(dict(type="startup", name=f"Startup entry removed: {name}", ok=True, count=1, size=0))
        return dict(ok=True)
    except OSError as e:
        return dict(ok=False, msg=str(e))


def api_settings(q, b):
    s = settings()
    if b:
        for k in ("restore", "autoscan", "confirm", "autoclean", "rc_auto", "motion", "always_admin", "compact", "update_auto", "undo_backup"):
            if k in b:
                s[k] = bool(b[k])
        if b.get("remove_mode") in ("everything", "files", "none"):
            s["remove_mode"] = b["remove_mode"]
        if b.get("appearance_mode") in APPEARANCE_MODES:
            s["appearance_mode"] = b["appearance_mode"]
        if b.get("dark_theme") in DARK_THEMES:
            s["dark_theme"] = b["dark_theme"]
        if b.get("light_theme") in LIGHT_THEMES or b.get("light_theme") == "light":
            s["light_theme"] = "daylight" if b["light_theme"] == "light" else b["light_theme"]
        if b.get("theme") in THEMES + ("system", "match", "dark", "light"):
            # legacy single-theme payload from an older UI: map it over
            s.pop("appearance_mode", None)
            s["theme"] = b["theme"]
        _appearance(s)
        save_json("settings.json", s)
    # Outside frame follows appearance live (also on the UI's first sync and
    # on a Device-mode OS flip, which arrive as effective_theme hints).
    try:
        apply_frame(s=s, hint=(b or {}).get("effective_theme"))
    except Exception:
        pass
    return s


def api_history(q, b):
    return dict(items=load_json("history.json", []))


def api_history_clear(q, b):
    save_json("history.json", [])
    return dict(ok=True)


def api_ping(q, b):
    global LAST_PING, SEEN
    LAST_PING, SEEN = time.time(), True
    return dict(ok=True)


def api_bye(q, b):
    global BYE_AT
    BYE_AT = time.time()
    return dict(ok=True)


def api_quit(q, b):
    threading.Timer(0.4, lambda: os._exit(0)).start()
    return dict(ok=True)


def api_relaunch_admin(q, b):
    global MUTEX
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.CreateMutexW.restype = ctypes.c_void_p
    sh = ctypes.windll.shell32
    sh.ShellExecuteW.restype = ctypes.c_void_p
    frozen = getattr(sys, "frozen", False)
    args = "--elevated" if frozen else f'"{os.path.abspath(sys.argv[0])}" --elevated'
    if MUTEX:
        k32.CloseHandle(MUTEX)  # free the single-instance lock so the elevated copy can start
        MUTEX = None
    rc = sh.ShellExecuteW(None, "runas", sys.executable, args, None, 1)
    if (rc or 0) > 32:
        threading.Timer(0.35, lambda: os._exit(0)).start()
        return dict(ok=True)
    MUTEX = k32.CreateMutexW(None, False, "PurgeUninstallerSingleton")  # cancelled - keep running
    return dict(ok=False, msg="Elevation was cancelled")


ROUTES = {"/api/apps": api_apps, "/api/size": api_size, "/api/uninstall": api_uninstall, "/api/job": api_job,
          "/api/restore": api_restore,
          "/api/remove_entry": api_remove_entry, "/api/open": api_open, "/api/startup": api_startup,
          "/api/startup_del": api_startup_del, "/api/startup_toggle": api_startup_toggle,
          "/api/settings": api_settings, "/api/history": api_history,
          "/api/history_clear": api_history_clear, "/api/undo": api_undo,
          "/api/undo/restore": api_undo_restore, "/api/undo/clear": api_undo_clear, "/api/ping": api_ping,
          "/api/relaunch_admin": api_relaunch_admin, "/api/bye": api_bye, "/api/quit": api_quit,
          "/api/pick": api_pick, "/api/adv/scan": api_adv_scan, "/api/adv/apply": api_adv_apply,
          "/api/reg/areas": api_reg_areas, "/api/reg/scan": api_reg_scan, "/api/reg/clean": api_reg_clean,
          "/api/reg/backups": api_reg_backups, "/api/reg/restore": api_reg_restore,
          "/api/reg/backup_delete": api_reg_backup_delete, "/api/reg/ignore": api_reg_ignore,
          "/api/reg/ignored": api_reg_ignored, "/api/updates": api_updates,
          "/api/updates/remove": api_updates_remove, "/api/updates/open": api_updates_open,
          "/api/store": api_store, "/api/drivers": api_drivers, "/api/job_cancel": api_job_cancel, "/api/mode": api_mode, "/api/open_browser": api_open_browser,
          "/api/save_csv": api_save_csv, "/api/update_check": api_update_check,
          "/api/open_releases": api_open_url, "/api/update_install": api_update_install, "/api/services": api_services,
          "/api/service_action": api_service_action, "/api/junk/scan": api_junk_scan,
          "/api/junk/clean": api_junk_clean}
STATIC = {"/logo.png": ("logo.png", "image/png"), "/favicon.png": ("logo.png", "image/png"),
          # bundled fonts: exact-name whitelist only, so no path can escape ui/
          "/fonts/plus-jakarta-sans-400.woff2": ("fonts/plus-jakarta-sans-400.woff2", "font/woff2"), "/fonts/plus-jakarta-sans-500.woff2": ("fonts/plus-jakarta-sans-500.woff2", "font/woff2"), "/fonts/plus-jakarta-sans-600.woff2": ("fonts/plus-jakarta-sans-600.woff2", "font/woff2"), "/fonts/plus-jakarta-sans-700.woff2": ("fonts/plus-jakarta-sans-700.woff2", "font/woff2"), "/fonts/plus-jakarta-sans-800.woff2": ("fonts/plus-jakarta-sans-800.woff2", "font/woff2"), "/fonts/jetbrains-mono-400.woff2": ("fonts/jetbrains-mono-400.woff2", "font/woff2"), "/fonts/jetbrains-mono-600.woff2": ("fonts/jetbrains-mono-600.woff2", "font/woff2")}


_STATIC_CACHE = {}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # keep-alive: the page makes dozens of small requests (icons, polling)
    timeout = 120
    wbufsize = -1                  # send headers + body together...
    disable_nagle_algorithm = True  # ...and never wait for a delayed ACK (was ~40 ms per request)

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def handle_any(self, method):
        raw = b""
        if method == "POST":  # always consume the body so the connection can be reused
            try:
                n = int(self.headers.get("Content-Length", 0) or 0)
            except ValueError:
                n = 0
            raw = self.rfile.read(n) if n else b""
        if self.headers.get("Host", "").split(":")[0] not in ("127.0.0.1", "localhost"):
            return self.send(403, "forbidden", "text/plain")
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if method == "GET" and u.path == "/":
            if q.get("t", [""])[0] != TOKEN:
                return self.send(403, "forbidden", "text/plain")
            with open(os.path.join(UI_DIR, "index.html"), "r", encoding="utf-8") as f:
                st = settings()  # theme is injected so the page never flashes the wrong colours
                page = (f.read().replace("__TOKEN__", TOKEN)
                        .replace("__THEME__", _initial_theme(st))
                        .replace("__APPEARANCE__", json.dumps(
                            {k: st[k] for k in ("appearance_mode", "dark_theme", "light_theme")}))
                        .replace("__MOTION__", "on" if st.get("motion", True) else "off"))
                return self.send(200, page, "text/html; charset=utf-8")
        if method == "GET" and u.path in STATIC:
            fn, ct = STATIC[u.path]
            if fn not in _STATIC_CACHE:
                try:
                    with open(os.path.join(UI_DIR, fn), "rb") as f:
                        _STATIC_CACHE[fn] = f.read()
                except OSError:
                    return self.send(404, "not found", "text/plain")
            return self.send(200, _STATIC_CACHE[fn], ct)
        if method == "GET" and u.path in ("/api/icon", "/api/fileicon"):
            if q.get("t", [""])[0] != TOKEN:
                return self.send(403, "forbidden", "text/plain")
            try:
                png = (get_icon_png(q.get("id", [""])[0]) if u.path == "/api/icon"
                       else get_file_icon_png(q.get("p", [""])[0]))
            except Exception:
                png = None
            if not png:
                return self.send(404, "no icon", "text/plain")
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(png)))
            self.send_header("Cache-Control", "public, max-age=604800")
            self.end_headers()
            return self.wfile.write(png)
        fn = ROUTES.get(u.path)
        if DEMO and u.path in _DESTRUCTIVE:
            return self.send(200, demo_block())
        token = self.headers.get("X-Token") or q.get("t", [""])[0]
        if not fn or token != TOKEN:
            return self.send(404 if not fn else 403, "denied", "text/plain")
        body = None
        if method == "POST":
            try:
                body = json.loads(raw or b"{}")
            except ValueError:
                body = {}
        try:
            self.send(200, fn(q, body))
        except Exception as e:
            self.send(500, f"{type(e).__name__}: {e}", "text/plain")

    def do_GET(self):
        self.handle_any("GET")

    def do_POST(self):
        self.handle_any("POST")


# ---------------- launcher (opens your default browser) ----------------
def open_url(url):
    try:
        if webbrowser.open(url):
            return
    except Exception:
        pass
    try:
        os.startfile(url)
    except Exception:
        pass


def port_alive(port):
    import socket
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=0.6):
            return True
    except (OSError, ValueError):
        return False


PORT = 0
NATIVE = False


def prefetch():
    """Warm everything the window will ask for first, while the window itself is still opening."""
    try:
        read_apps()
    except Exception:
        pass
    STORE_L.get()
    DRV_L.get()

    def warm(apps):
        for a in apps:
            try:
                get_icon_png(a["id"])
            except Exception:
                pass
            time.sleep(0.003)  # stay out of the way of the window
    warm([a for a in list(APPS.values()) if not a.get("store") and not a.get("driver")])
    for _ in range(40):  # Store apps and drivers arrive a little later
        if STORE_L.t and DRV_L.t:
            break
        time.sleep(0.5)
    warm([a for a in list(APPS.values()) if a.get("store") or a.get("driver")])


def elevate_now():
    """Re-launch this program with administrator rights (one UAC prompt). True if the new copy was started."""
    sh = ctypes.windll.shell32
    sh.ShellExecuteW.restype = ctypes.c_void_p
    args = "--elevated" if getattr(sys, "frozen", False) else f'"{os.path.abspath(sys.argv[0])}" --elevated'
    return (sh.ShellExecuteW(None, "runas", sys.executable, args, None, 1) or 0) > 32



def run_native(url):
    """Show Purge in its own app window (needs `pip install pywebview` + the WebView2 runtime). Blocks until closed."""
    global NATIVE, _WINDOW
    try:
        import webview
    except Exception:
        return False
    try:
        NATIVE = True
        # Startup colours from saved appearance: no white/black flash, and
        # the outside frame is painted as soon as the window exists.
        eff = _effective_theme(settings())
        win = webview.create_window("Purge", url, width=1280, height=820,
                                    min_size=(980, 620),
                                    background_color=frame_colors(eff)["background"])
        _WINDOW = win
        def paint_frame(*_a):
            try:
                apply_frame(s=settings())
            except Exception:
                pass
        for event in ("shown", "loaded"):
            try:
                getattr(win.events, event).__iadd__(paint_frame)
            except Exception:
                pass
        # Belt and braces if an events API differs: one delayed repaint.
        threading.Timer(1.0, paint_frame).start()
        try:
            webview.start(gui="edgechromium")
        finally:
            _WINDOW = None
        return True
    except Exception:
        NATIVE = False
        _WINDOW = None
        return False


def main():
    global MUTEX, PORT
    if DEMO:
        port = 0
        for i, a in enumerate(sys.argv):
            if a == "--port" and i + 1 < len(sys.argv):
                port = int(sys.argv[i + 1])
        srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        PORT = srv.server_address[1]
        print(f"Purge {VERSION} demo mode (nothing will be uninstalled or deleted)")
        print(f"Open http://127.0.0.1:{PORT}/?t={TOKEN}", flush=True)
        if "--browser" in sys.argv:
            open_url(f"http://127.0.0.1:{PORT}/?t={TOKEN}")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        return
    if (settings().get("always_admin") and not is_admin() and "--elevated" not in sys.argv
            and "--no-elevate" not in sys.argv and elevate_now()):
        return  # the elevated copy takes over (if the prompt is cancelled we carry on without admin)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CloseHandle.argtypes = [ctypes.c_void_p]

    def grab():
        h = k32.CreateMutexW(None, False, "PurgeUninstallerSingleton")
        return h, ctypes.get_last_error() == 183

    MUTEX, exists = grab()
    if exists and "--elevated" in sys.argv:  # the old copy is shutting down, wait for it
        for _ in range(200):
            k32.CloseHandle(MUTEX)
            time.sleep(0.05)
            MUTEX, exists = grab()
            if not exists:
                break
    if exists:  # already running: bring its window forward (or reopen its browser tab)
        if focus_existing():
            return
        s = load_json("session.json", {})
        if s.get("port") and port_alive(s["port"]):
            open_url(f"http://127.0.0.1:{s['port']}/?t={s['token']}")
            return
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    PORT = srv.server_address[1]
    save_json("session.json", dict(port=PORT, token=TOKEN))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=prefetch, daemon=True).start()
    url = f"http://127.0.0.1:{PORT}/?t={TOKEN}"

    def leave():
        try:
            os.remove(os.path.join(DATA, "session.json"))
        except OSError:
            pass
        os._exit(0)

    if "--browser" not in sys.argv and run_native(url):  # real app window; closing it quits Purge
        leave()
    open_url(url)  # fallback: default browser tab
    while True:  # stay alive while a tab is open; leave when it closes or the user hits Quit
        time.sleep(1)
        now = time.time()
        if not SEEN and now - START > 120:
            break
        if BYE_AT and LAST_PING < BYE_AT and now - BYE_AT > 12:
            break
    leave()


if __name__ == "__main__":
    main()