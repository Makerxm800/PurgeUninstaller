"""
PURGE for macOS - backend + window launcher.

This is the same Purge interface (ui/index.html) driven by a macOS backend.
It does the Mac equivalents of what the Windows version does:

  Windows                                   macOS
  ----------------------------------------  ------------------------------------------
  Uninstall registry (HKLM/HKCU)            /Applications, ~/Applications, Homebrew
                                            casks & formulae, Setapp, Chrome apps
  Add/Remove Programs entry                 app bundle (remove -> Trash)
  Microsoft Store apps                      Mac App Store apps (receipts)
  Driver packages (pnputil)                 not applicable - kernel extensions need a
                                            reboot to unload, so they are only reported
  Services (Win32 services)                 launchd agents & daemons (LaunchAgents/
                                            LaunchDaemons plists)
  Startup Run keys                          Login items (launchd RunAtLoad + macOS
                                            Login Items)
  Scheduled tasks                           launchd StartInterval/StartCalendarInterval
  Shortcuts / Start menu                    .app bundles, ~/Applications, Dock items
  Registry keys/values                      preference files, LaunchAgents/Daemons,
                                            Application Support / Caches / Logs
  Windows Update (wusa)                     softwareupdate (list only - Apple controls it)
  Registry cleaner                          leftover-preference cleaner (.plist files
                                            whose app is gone)

Safety follows the Windows version: personal folders, /System, /Library and Purge
itself are never deleted, nothing is removed without you confirming, and a backup is
written before preference cleanup.
"""

import os, sys, re, json, time, uuid, plistlib, subprocess, threading, secrets, shutil, signal
import datetime as dt
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

VERSION = "2.1.1"
APP = "Purge"
BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
UI_DIR = os.path.join(BASE_DIR, "ui")
DATA = os.path.join(os.path.expanduser("~"), "Library", "Application Support", APP)
os.makedirs(DATA, exist_ok=True)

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


_OS_LIGHT_CACHE = [0.0, None]


def _os_light():
    """True if macOS is in light appearance. Cached briefly: this runs on
    settings saves, and a live OS flip arrives from the UI as a hint."""
    now = time.time()
    if now - _OS_LIGHT_CACHE[0] < 5 and _OS_LIGHT_CACHE[1] is not None:
        return _OS_LIGHT_CACHE[1]
    light = True  # no AppleInterfaceStyle key == light appearance
    try:
        r = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"],
                           capture_output=True, text=True, timeout=2)
        light = "dark" not in (r.stdout or "").strip().lower()
    except Exception:
        pass
    _OS_LIGHT_CACHE[0], _OS_LIGHT_CACHE[1] = now, light
    return light


_WINDOW = None  # pywebview window while the native window is open


def apply_frame(theme=None, s=None, hint=None, window=None, appkit=None):
    """Match the macOS window appearance (titlebar/traffic-light area) to the
    mode: Dark forces dark aqua, Light forces aqua, Device clears the
    override so the window follows macOS live. macOS has no per-style
    caption tint API, so the style colours stay inside the app there.
    Non-fatal: failures are logged to frame.log and the app carries on."""
    st = s if s is not None else settings()
    if theme is None:
        theme = _effective_theme(st, hint=hint)
    mode = st.get("appearance_mode")
    name = ("NSAppearanceNameDarkAqua" if mode == "dark" else
            "NSAppearanceNameAqua" if mode == "light" else None)
    result = {"ok": False, "theme": theme, "mode": mode, "appearance": name,
              "colors": frame_colors(theme)}
    win = window if window is not None else _WINDOW
    native = getattr(win, "native", None)
    if native is None:
        result["skipped"] = "no-window"
        return result
    try:
        if appkit is None:
            import AppKit as appkit  # pyobjc, bundled with pywebview on macOS
        appearance = (appkit.NSAppearance.appearanceNamed_(name)
                      if name else None)
        native.setAppearance_(appearance)
        result["ok"] = True
        return result
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
        _frame_log(f"frame {theme}/{mode}: {result['error']}")
        return result

APPS, JOBS = {}, {}
LAST_PING = 0.0
BYE_AT = 0.0
SEEN = False
START = time.time()
TOKEN = secrets.token_urlsafe(24)
PORT = 0
NATIVE = False

HOME = os.path.expanduser("~")
IS_ADMIN = os.geteuid() == 0 if hasattr(os, "geteuid") else False


# ---------------------------------------------------------------- tiny helpers
def load_json(name, default):
    try:
        with open(os.path.join(DATA, name), "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(name, obj):
    p = os.path.join(DATA, name)
    tmp = p + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        os.replace(tmp, p)
    except OSError:
        pass


def settings():
    s = {"restore": False, "autoscan": True, "confirm": True, "autoclean": False,
         "rc_auto": False, "always_admin": False, "dark_theme": "midnight",
         "light_theme": "daylight", "motion": True, "compact": False, "update_auto": False,
         "remove_mode": "everything", "undo_backup": True}
    s.update(load_json("settings.json", {}))
    _appearance(s)
    return s


def add_history(entry):
    h = load_json("history.json", [])
    entry["t"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    h.insert(0, entry)
    save_json("history.json", h[:300])


def run(cmd, timeout=25):
    """Run a command, return (code, stdout, stderr) as text; never raises."""
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        out = r.stdout.decode("utf-8", "replace") if isinstance(r.stdout, bytes) else (r.stdout or "")
        err = r.stderr.decode("utf-8", "replace") if isinstance(r.stderr, bytes) else (r.stderr or "")
        return r.returncode, out, err
    except Exception as e:
        return -1, "", str(e)


def plist_read(path):
    try:
        with open(path, "rb") as f:
            return plistlib.load(f)
    except Exception:
        return None


def mdfind(query, timeout=20):
    code, out, _ = run(["mdfind", query], timeout=timeout)
    return [l for l in out.splitlines() if l.strip()] if code == 0 else []


# Absolute paths that must never be deleted or used as a scan target.
SYSTEM_ROOTS = ("/System", "/Library", "/usr", "/bin", "/sbin", "/etc", "/var",
                "/dev", "/cores", "/opt/homebrew", "/private", "/Applications/Utilities")
SYSTEM_EXACT = ("/", "/tmp", "/private/tmp", "/Users", "/Applications", "/opt")
PERSONAL = ["Desktop", "Documents", "Downloads", "Pictures", "Music", "Movies", "Public",
            "Library/CloudStorage", "Library/Mobile Documents"]


def self_paths():
    me = os.path.abspath(sys.executable)
    root = os.path.abspath(BASE_DIR)
    out = [os.path.normpath(me), os.path.normpath(root)]
    if getattr(sys, "frozen", False):
        # Purge.app/Contents/MacOS/Purge -> protect the whole bundle
        out.append(os.path.normpath(os.path.dirname(os.path.dirname(os.path.dirname(me)))))
    return out


def _within(path, root):
    p, r = os.path.normpath(path), os.path.normpath(root)
    return p == r or p.startswith(r + os.sep)


def safe_path(p, want_dir=None):
    """True if p may be deleted or used as a scan target.

    Refuses: Purge itself, absolute system areas, and the user's personal folders
    (Desktop, Documents, Downloads...). Both the path as written and its resolved
    real path are checked, because macOS symlinks /etc, /var, /tmp and /private.
    """
    if not p:
        return False
    p = os.path.normpath(os.path.abspath(os.path.expanduser(p)))
    if len(p) < 8 or p in ("/", HOME):
        return False

    def blocked(x):
        if any(_within(x, s) for s in self_paths()):
            return True
        if x in SYSTEM_EXACT:
            return True
        for root in SYSTEM_ROOTS:
            if _within(x, root):
                return True
        for rel in PERSONAL:
            if _within(x, os.path.join(HOME, rel)):
                return True
        return False

    if blocked(p):
        return False
    try:
        real = os.path.realpath(p)
    except OSError:
        return False
    if real != p and (blocked(real) or _within(real, "/private")):
        return False
    if want_dir is True and not os.path.isdir(p):
        return False
    if want_dir is False and not os.path.isfile(p):
        return False
    return True


def norm(s):
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


GENERIC = {"app", "apps", "helper", "helpers", "update", "updater", "service", "agent",
           "uninstall", "uninstaller", "install", "installer", "launcher", "daemon"}


def clean_name(s):
    s = re.sub(r"\.app$", "", str(s or ""), flags=re.I)
    s = re.sub(r"\s*\(.*?\)$", "", s)
    return s.strip()


def bundle_info(path):
    """Read Name / bundle id / version / executable from a .app bundle."""
    info = os.path.join(path, "Contents", "Info.plist")
    d = plist_read(info) or {}
    name = d.get("CFBundleDisplayName") or d.get("CFBundleName") or os.path.splitext(os.path.basename(path))[0]
    exe = d.get("CFBundleExecutable") or ""
    exe_path = os.path.join(path, "Contents", "MacOS", exe) if exe else ""
    return dict(name=clean_name(name), bid=d.get("CFBundleIdentifier", ""),
                version=str(d.get("CFBundleShortVersionString") or d.get("CFBundleVersion") or ""),
                exe=exe_path, minos=str(d.get("LSMinimumSystemVersion") or ""))


def dir_size(p, limit=60000):
    """Folder size in bytes, bounded so the UI stays responsive."""
    total, n = 0, 0
    for root, _dirs, files in os.walk(p, onerror=lambda e: None):
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
            n += 1
            if n > limit:
                return total
    return total


# ---------------------------------------------------------------- app list
def read_apps():
    """Everything installed: .app bundles, Homebrew packages, Mac App Store apps."""
    apps, seen = [], set()

    def add(a):
        key = (norm(a["name"]), a.get("loc") or a["id"])
        if key in seen:
            return
        seen.add(key)
        a.setdefault("size", 0)
        a.setdefault("sizedone", False)
        a.setdefault("date", None)
        a.setdefault("comments", "")
        a.setdefault("url", "")
        a.setdefault("uninstall", "")
        APPS[a["id"]] = a
        apps.append(a)

    # 1) .app bundles in the usual places
    dirs = ["/Applications", os.path.join(HOME, "Applications"), "/Applications/Utilities",
            os.path.join(HOME, "Applications", "Setapp")]
    for folder in dirs:
        if not os.path.isdir(folder):
            continue
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for n in names:
            if not n.lower().endswith(".app"):
                continue
            p = os.path.join(folder, n)
            if not os.path.isdir(p):
                continue
            if any(_within(p, s) for s in self_paths()):
                continue
            try:
                info = bundle_info(p)
            except Exception:
                continue
            try:
                mtime = os.path.getmtime(p)
                date = dt.datetime.fromtimestamp(mtime)
            except OSError:
                date = None
            kind = "User" if folder.startswith(HOME) or "Setapp" in folder else "All users"
            # Mac App Store apps carry a receipt
            store = os.path.exists(os.path.join(p, "Contents", "_MASReceipt", "receipt"))
            src_size = 0
            try:
                src_size = dir_size(p)
            except Exception:
                pass
            add(dict(id="app:" + p, name=info["name"], publisher=info.get("bid", "").split(".")[1]
                     if info.get("bid", "").count(".") >= 1 else "",
                     version=info["version"], size=src_size, date=date, loc=p,
                     kind="Store" if store else kind, root=None, path=None, sub=None, flag=0,
                     url="", store=store, driver=False, blocked=False, quiet=False,
                     uninstall="", comments=info.get("bid", ""), exe=info.get("exe", ""),
                     reg="Mac App Store" if store else p))

    # 2) Homebrew casks and formulae (they have their own uninstall command)
    for brew in ("/opt/homebrew/bin/brew", "/usr/local/bin/brew"):
        if not os.path.isfile(brew):
            continue
        code, out, _ = run([brew, "list", "--cask", "--versions"], timeout=40)
        if code == 0:
            for line in out.splitlines():
                parts = line.split()
                if len(parts) < 2:
                    continue
                name, ver = parts[0], parts[1]
                add(dict(id="brew-cask:" + name, name=name.replace("-", " ").title(), publisher="Homebrew cask",
                         version=ver.split(",")[0], size=0, date=None, loc="/Applications",
                         kind="Homebrew", root=None, path=None, sub=None, flag=0, url="",
                         store=False, driver=False, blocked=False, quiet=True,
                         uninstall=brew + " uninstall --cask --zap " + name,
                         comments="brew uninstall --cask --zap " + name, reg="brew cask " + name,
                         exe="", brew=True))
        code, out, _ = run([brew, "leaves"], timeout=40)
        if code == 0:
            for name in out.splitlines():
                name = name.strip()
                if not name:
                    continue
                _c, ver, _e = run([brew, "list", "--versions", name], timeout=20)
                add(dict(id="brew:" + name, name=name, publisher="Homebrew",
                         version=(ver.split()[-1] if ver.split() else ""), size=0, date=None,
                         loc="/opt/homebrew/Cellar/" + name if os.path.isdir("/opt/homebrew/Cellar/" + name)
                         else "/usr/local/Cellar/" + name,
                         kind="Homebrew", root=None, path=None, sub=None, flag=0, url="",
                         store=False, driver=False, blocked=False, quiet=True,
                         uninstall=brew + " uninstall " + name, comments="brew uninstall " + name,
                         reg="brew formula " + name, exe="", brew=True))

    # 3) Chrome / Edge web apps installed as app bundles
    for base in (os.path.join(HOME, "Applications"), "/Applications"):
        if not os.path.isdir(base):
            continue
        try:
            names = os.listdir(base)
        except OSError:
            continue
        for n in names:
            if not n.endswith(".app"):
                continue
            p = os.path.join(base, n)
            marker = os.path.join(p, "Contents", "Resources", "app.asar")
            if os.path.exists(marker):
                continue  # already handled above
    return apps


def public(a):
    kind = a.get("kind", "User")
    return dict(id=a["id"], name=a["name"], publisher=a.get("publisher", ""), version=a.get("version", ""),
                size=a.get("size", 0), date=a["date"].strftime("%Y-%m-%d") if a.get("date") else None,
                loc=a.get("loc", ""), kind=kind, url=a.get("url", "") if str(a.get("url", "")).startswith("http") else "",
                quiet=bool(a.get("quiet")), reg=a.get("reg", ""), comments=a.get("comments", ""),
                src=kind if kind in ("Store", "User", "All users") else kind,
                ms=kind == "Microsoft", blocked=bool(a.get("blocked")), warn=a.get("warn", ""))


def api_apps(q, b):
    return dict(apps=[public(a) for a in read_apps()], admin=IS_ADMIN, version=VERSION)


def api_store(q, b):
    """Mac App Store apps are already in the main list; answer at once."""
    return dict(apps=[public(a) for a in APPS.values() if a.get("store")], fresh=True)


def api_drivers(q, b):
    """Kernel extensions: reported only. Unloading one needs a reboot and can stop hardware."""
    items = []
    code, out, _ = run(["kmutil", "showloaded", "--list-only"], timeout=20)
    if code != 0:
        code, out, _ = run(["kextstat", "-l"], timeout=20)
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 6:
            continue
        bid = parts[5] if parts[0].startswith(("com.apple",)) is False else parts[5]
        if bid.startswith("com.apple"):
            continue
        items.append(dict(id="kext:" + bid, name=bid.split(".")[-1], publisher=bid.rsplit(".", 1)[0],
                          version="", size=0, date=None, loc="", kind="Driver", url="", quiet=False,
                          reg=bid, comments="Loaded kernel extension — turn it off in its installer or reboot with it disabled",
                          src="Driver", ms=False, blocked=True, warn="Kernel extensions cannot be removed safely while loaded."))
    return dict(apps=items, fresh=True)


# ---------------------------------------------------------------- uninstall
def _trash(path):
    """Move to the Trash (recoverable), falling back to delete."""
    if not os.path.exists(path):
        return True
    trash = os.path.join(HOME, ".Trash")
    try:
        dest = os.path.join(trash, os.path.basename(path))
        if os.path.exists(dest):
            dest = os.path.join(trash, f"{os.path.basename(path)} {int(time.time())}")
        shutil.move(path, dest)
        return True
    except Exception:
        try:
            shutil.rmtree(path)
            return True
        except Exception:
            return False


def run_uninstall(job, a, quiet):
    JOBS[job] = dict(state="running", note="Working…")
    try:
        if a.get("driver"):
            JOBS[job] = dict(state="done", removed=False,
                             msg="Kernel extensions need macOS itself to unload — reboot with Shift held, or use the driver's own uninstaller.")
            return
        if a.get("brew") and a.get("uninstall"):
            JOBS[job] = dict(state="running", note="Running Homebrew…")
            code, out, err = run(a["uninstall"].split(), timeout=900)
            ok = code == 0
            add_history(dict(type="uninstall", name=a["name"], version=a.get("version", ""), ok=ok, size=0))
            JOBS[job] = dict(state="done", removed=ok, msg="" if ok else (err.strip().splitlines()[-1] if err.strip() else "Homebrew could not remove it"))
            return
        loc = a.get("loc") or ""
        if loc.endswith(".app") and os.path.isdir(loc):
            JOBS[job] = dict(state="running", note="Moving to the Trash…")
            ok = _trash(loc)
            add_history(dict(type="uninstall", name=a["name"], version=a.get("version", ""), ok=ok, size=a.get("size", 0)))
            JOBS[job] = dict(state="done", removed=ok, msg="" if ok else "macOS would not let it be moved — try Force remove")
            return
        JOBS[job] = dict(state="done", removed=False, msg="Nothing to remove for this item.")
    except Exception as e:
        JOBS[job] = dict(state="done", removed=False, msg=f"{type(e).__name__}: {e}")


def api_uninstall(q, b):
    a = APPS.get(b.get("id", ""))
    if not a:
        return dict(error="That app is no longer in the list. Refresh and try again.")
    job = new_job(run_uninstall, a, bool(b.get("quiet")))
    return dict(job=job)


def api_job(q, b):
    return JOBS.get(q.get("id", [""])[0], dict(state="done", removed=False))


def new_job(fn, *args):
    job = uuid.uuid4().hex
    JOBS[job] = dict(state="running")

    def runner():
        try:
            fn(job, *args)
        except Exception as e:
            JOBS[job] = dict(state="done", error=f"{type(e).__name__}: {e}")
    threading.Thread(target=runner, daemon=True).start()
    while len(JOBS) > 200:
        JOBS.pop(next(iter(JOBS)))
    return job


def api_job_cancel(q, b):
    j = JOBS.get(q.get("id", [""])[0])
    if j and j.get("state") == "running":
        j.update(state="done", removed=False, msg="Stopped waiting")
    return dict(ok=True)


def api_size(q, b):
    a = APPS.get(q.get("id", [""])[0])
    if not a:
        return dict(size=0)
    if not a.get("sizedone"):
        if not a.get("size") and a.get("loc") and os.path.isdir(a["loc"]):
            a["size"] = dir_size(a["loc"])
        a["sizedone"] = True
    return dict(size=a["size"])


def api_restore(q, b):
    """Time Machine has no command-line restore; answer honestly."""
    return dict(ok=False, msg="Use Time Machine to roll back. Purge always previews before removing.")


def api_remove_entry(q, b):
    return dict(ok=False, msg="There is no installed-programs list on macOS — use Force remove for leftovers.")


def api_open(q, b):
    a, what = APPS.get(b.get("id", "")), b.get("what", "")
    if not a:
        return dict(ok=False)
    loc = a.get("loc") or ""
    try:
        if what in ("folder", "regedit") and loc and os.path.isdir(loc):
            run(["open", loc])
        elif what == "site" and str(a.get("url", "")).startswith("http"):
            run(["open", a["url"]])
    except Exception:
        pass
    return dict(ok=True)


def api_pick(q, b):
    kind = b.get("kind", "file")
    prompt = "Choose the app folder" if kind == "folder" else "Choose the program file"
    script = ('POSIX path of (choose folder with prompt "%s")' % prompt) if kind == "folder" else \
             ('POSIX path of (choose file with prompt "%s")' % prompt)
    code, out, _ = run(["osascript", "-e", script], timeout=600)
    return dict(path=(out.strip() if code == 0 else ""), cancel=code != 0)


# ---------------------------------------------------------------- startup (launchd)
LAUNCH_DIRS = [
    (os.path.join(HOME, "Library", "LaunchAgents"), "Current user"),
    ("/Library/LaunchAgents", "All users"),
    ("/Library/LaunchDaemons", "All users (before login)"),
]


def _label_of(path, d):
    lab = str(d.get("Label") or os.path.splitext(os.path.basename(path))[0]) if isinstance(d, dict) else ""
    return lab or os.path.splitext(os.path.basename(path))[0]


def api_startup(q, b):
    items = []
    for folder, scope in LAUNCH_DIRS:
        if not os.path.isdir(folder):
            continue
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for n in names:
            if not n.endswith(".plist"):
                continue
            p = os.path.join(folder, n)
            d = plist_read(p) or {}
            prog = d.get("Program") or ((d.get("ProgramArguments") or [""])[0])
            items.append(dict(id="launchd:" + p, name=_label_of(p, d), cmd=str(prog or "launchd job"),
                              scope=scope, enabled=not bool(d.get("Disabled")),
                              detail=", ".join(k for k in ("RunAtLoad", "KeepAlive", "StartInterval",
                                                           "StartCalendarInterval") if k in d)))
    # macOS Login Items (the list in System Settings > General > Login Items)
    code, out, _ = run(["osascript", "-e",
                        'tell application "System Events" to get the name of every login item'], timeout=20)
    if code == 0 and out.strip():
        for name in [x.strip() for x in out.strip().split(",") if x.strip()]:
            items.append(dict(id="loginitem:" + name, name=name, cmd="Login item",
                              scope="Login items", enabled=True, detail="Opens at login"))
    return dict(items=items)


def api_startup_toggle(q, b):
    sid = str(b.get("id", ""))
    enable = bool(b.get("enable"))
    if sid.startswith("loginitem:"):
        name = sid.split(":", 1)[1]
        verb = "make" if enable else "delete"
        # "make new login item at end with properties {...}"; re-adding needs a path,
        # which System Events can only supply for a known app, so we re-add by name.
        body = ('new login item at end with properties {name:"%s"}' % name) if enable else ('login item "%s"' % name)
        script = 'tell application "System Events" to %s %s' % (verb, body)
        code, _o, err = run(["osascript", "-e", script], timeout=20)
        return dict(ok=code == 0, msg="" if code == 0 else err.strip()[:200])
    if sid.startswith("launchd:"):
        p = sid.split(":", 1)[1]
        if not os.path.isfile(p) or not safe_path(p):
            return dict(ok=False, msg="That startup file is protected.")
        label = _label_of(p, plist_read(p) or {})
        cmds = [["launchctl", "disable" if not enable else "enable", "gui/%d/%s" % (os.getuid(), label)],
                ["launchctl", "disable" if not enable else "enable", "system/%s" % label]]
        for c in cmds:
            code, _o, _e = run(c, timeout=15)
            if code == 0:
                return dict(ok=True)
        # fall back to writing the Disabled flag into the plist
        d = plist_read(p) or {}
        d["Disabled"] = (not enable)
        try:
            with open(p, "wb") as f:
                plistlib.dump(d, f)
            return dict(ok=True)
        except Exception as e:
            return dict(ok=False, msg=str(e))
    return dict(ok=False, msg="That startup entry is no longer valid. Refresh and try again.")


def api_startup_del(q, b):
    sid = str(b.get("id", ""))
    if sid.startswith("loginitem:"):
        name = sid.split(":", 1)[1]
        code, _o, err = run(["osascript", "-e",
                             'tell application "System Events" to delete login item "%s"' % name], timeout=20)
        return dict(ok=code == 0, msg="" if code == 0 else err.strip()[:200])
    if sid.startswith("launchd:"):
        p = sid.split(":", 1)[1]
        if not os.path.isfile(p) or not safe_path(p):
            return dict(ok=False, msg="That startup file is protected.")
        try:
            os.remove(p)
            return dict(ok=True)
        except OSError as e:
            return dict(ok=False, msg=str(e))
    return dict(ok=False, msg="That startup entry is no longer valid. Refresh and try again.")


# ---------------------------------------------------------------- advanced scan
PHASES = ["Installed programs", "Running processes", "Services and drivers", "Driver packages",
          "Startup items", "Scheduled tasks", "Shortcuts", "Right-click menu", "Firewall rules",
          "Files & folders", "Registry"]
GROUPS = ["Installed programs", "Running processes", "Services", "Drivers", "Scheduled tasks",
          "Startup items", "Shortcuts", "Context menu", "Firewall rules", "Files & folders",
          "Registry keys", "Registry values"]
ADV = {}


def _cands(anc):
    """Folder / file names and bundle ids that belong to this app."""
    out = set()
    for f in (anc.get("folder"), anc.get("exe")):
        if f:
            out.add(os.path.normpath(f))
    for k in ("stem", "bundle", "name"):
        v = norm(anc.get(k) or "")
        if len(v) >= 4 and v not in GENERIC:
            out.add(v)
    return out


def _matcher(anc):
    stems, paths = _cands(anc), set()
    for f in (anc.get("folder"), anc.get("exe")):
        if f:
            paths.add(os.path.normpath(f))
    stemset = {s for s in stems if not s.startswith("/")}

    def inside(p):
        if not p:
            return False
        pn = os.path.normpath(p)
        if any(_within(pn, x) for x in paths):
            return True
        parts = [norm(x) for x in pn.split(os.sep) if x]
        return any(s in parts for s in stemset)
    return inside


def find_related(app):
    """Everything on this Mac tied to one installed app."""
    items, seen = [], set()

    def add(kind, group, label, detail, path="", size=0, checked=True, warn="", **extra):
        key = (kind, path, extra.get("pid"), extra.get("label_sig"))
        if key in seen:
            return
        seen.add(key)
        it = dict(kind=kind, group=group, label=label, detail=detail, path=path, size=size,
                  checked=checked, warn=warn, **{k: v for k, v in extra.items() if k != "label_sig"})
        items.append(it)

    name = clean_name(app.get("name", ""))
    stem = re.sub(r"[^A-Za-z0-9]+", "", name).lower()
    bid = app.get("comments", "") if "." in str(app.get("comments", "")) else ""
    loc = app.get("loc", "") or ""
    exe = app.get("exe", "") or ""

    # 1) running processes from the app folder
    code, out, _ = run(["ps", "-axo", "pid=,comm="], timeout=20)
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2:
            continue
        pid, comm = parts[0], parts[1]
        same_exe = bool(exe) and os.path.normpath(comm) == os.path.normpath(exe)
        if (loc and _within(comm, loc) or same_exe) and int(pid) not in (os.getpid(), os.getppid()):
            add("process", "Running processes", f"Stop {os.path.basename(comm)}", comm, pid=int(pid),
                exe=comm, path=comm)
        elif stem and stem in norm(os.path.basename(comm)) and len(stem) >= 5 and \
                dirname_ok(comm) and int(pid) not in (os.getpid(), os.getppid()):
            add("process", "Running processes", f"Stop {os.path.basename(comm)}", comm, pid=int(pid),
                exe=comm, path=comm)

    # 2) launch agents / daemons / login items
    for folder, _scope in LAUNCH_DIRS:
        if not os.path.isdir(folder):
            continue
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for n in names:
            if not n.endswith(".plist"):
                continue
            p = os.path.join(folder, n)
            d = plist_read(p) or {}
            blob = json.dumps(d, default=str)
            if (stem and stem in norm(n)) or (bid and bid in blob) or (loc and loc in blob):
                lab = _label_of(p, d)
                sched = ("StartInterval" in d) or ("StartCalendarInterval" in d)
                grp = "Scheduled tasks" if sched else "Startup items"
                add("launchd", grp, f"Remove launchd job {lab}", p, path=p)

    # 3) preference files, caches, application support, logs
    roots = [
        (os.path.join(HOME, "Library", "Preferences"), "Registry values"),
        (os.path.join(HOME, "Library", "Caches"), "Registry keys"),
        (os.path.join(HOME, "Library", "Application Support"), "Files & folders"),
        (os.path.join(HOME, "Library", "Logs"), "Files & folders"),
        (os.path.join(HOME, "Library", "Saved Application State"), "Registry keys"),
        (os.path.join(HOME, "Library", "Containers"), "Files & folders"),
        (os.path.join(HOME, "Library", "HTTPStorages"), "Registry keys"),
        (os.path.join(HOME, "Library", "WebKit"), "Registry keys"),
        (os.path.join(HOME, "Library", "Cookies"), "Registry values"),
    ]
    for base, group in roots:
        if not os.path.isdir(base):
            continue
        try:
            names = os.listdir(base)
        except OSError:
            continue
        for n in names:
            low = norm(n)
            hit = False
            if bid and bid.lower() in n.lower():
                hit = True
            elif stem and len(stem) >= 5 and (low.startswith(stem) or stem == low):
                hit = True
            if not hit:
                continue
            p = os.path.join(base, n)
            if not safe_path(p):
                continue
            try:
                size = dir_size(p) if os.path.isdir(p) else os.path.getsize(p)
            except OSError:
                size = 0
            add("prefs", group, f"Delete {os.path.basename(p)}", p, path=p, size=size)

    # 4) the app itself + its folder (never personal/system folders)
    if loc and os.path.isdir(loc) and loc.endswith(".app"):
        add("bundle", "Files & folders", f"Move {os.path.basename(loc)} to the Trash", loc, path=loc,
            size=app.get("size", 0))
    # 5) Docker/VS Code style extensions inside the user library are covered by the prefs pass
    return items


def dirname_ok(comm):
    return not any(_within(comm, r) for r in SYSTEM_ROOTS)


def api_adv_scan(q, b):
    mode = b.get("mode")
    if mode == "apps":
        targets = [APPS[i] for i in b.get("ids", []) if i in APPS and not APPS[i].get("driver")]
        if not targets:
            return dict(error="Nothing to scan for these.")
        return dict(job=new_job(adv_scan_job, targets, b.get("remove_mode") if b.get("remove_mode") in ("everything", "files") else "everything"))
    path = os.path.expanduser(str(b.get("path", "")).strip().strip('"'))
    if mode == "file":
        if not path or not os.path.isfile(path):
            return dict(error="Choose an existing file first.")
        if not safe_path(path):
            return dict(error="That file belongs to macOS or to Purge, so it is protected.")
        name = str(b.get("name", "")).strip() or clean_name(os.path.splitext(os.path.basename(path))[0])
        fake = dict(id="file:" + path, name=name, loc="", exe=path, comments="", size=0)
        return dict(job=new_job(adv_scan_job, [fake], b.get("remove_mode") if b.get("remove_mode") in ("everything", "files") else "everything"))
    if mode == "folder":
        if not path or not os.path.isdir(path):
            return dict(error="Choose an existing folder first.")
        if not safe_path(path):
            return dict(error="That is a personal or system folder, or it contains Purge. Pick the app's own folder.")
        name = str(b.get("name", "")).strip() or clean_name(os.path.basename(path))
        fake = dict(id="folder:" + path, name=name, loc=path, exe="", comments="", size=dir_size(path))
        return dict(job=new_job(adv_scan_job, [fake], b.get("remove_mode") if b.get("remove_mode") in ("everything", "files") else "everything"))
    return dict(error="Unknown mode.")


def adv_scan_job(job, targets, remove_mode="everything"):
    items, seen = [], set()
    notes = []

    def add(it):
        key = json.dumps([it["kind"], it.get("path", ""), it.get("pid"), it.get("label")], default=str)
        if key not in seen:
            seen.add(key)
            items.append(it)

    total = max(1, len(targets) * len(PHASES))
    n = 0
    for t in targets:
        for phase in PHASES:
            JOBS[job] = dict(state="running", phase=phase, step=n, total=total, found=len(items))
            n += 1
            try:
                for it in find_related(t):
                    if it["group"] == phase or (phase == "Registry" and it["group"] in ("Registry keys", "Registry values")) \
                            or (phase == "Services and drivers" and it["group"] in ("Services", "Drivers")) \
                            or (phase == "Shortcuts" and it["group"] == "Shortcuts"):
                        add(it)
            except Exception:
                pass
    if remove_mode == "files":  # Files & folders only: nothing else is even offered
        items = [i for i in items if i["group"] == "Files & folders"]
    items.sort(key=lambda i: (GROUPS.index(i["group"]) if i["group"] in GROUPS else 99, i["label"].lower()))
    for i, it in enumerate(items):
        it["id"] = str(i)
    pid = uuid.uuid4().hex[:12]
    ADV[pid] = dict(items={i["id"]: i for i in items}, name=", ".join(t["name"] for t in targets)[:120], remove_mode=remove_mode)
    for old in list(ADV)[:-8]:
        ADV.pop(old, None)
    keep = ("id", "kind", "group", "label", "detail", "checked", "size", "warn")
    JOBS[job] = dict(state="done", plan=pid, name=ADV[pid]["name"], notes=notes,
                     items=[{k: v for k, v in i.items() if k in keep} for i in items])


def apply_item(it):
    kind, path = it.get("kind"), it.get("path", "")
    if kind == "process":
        pid = it.get("pid")
        if not isinstance(pid, int) or pid <= 1:
            return False, "Invalid process"
        try:
            run(["kill", "-TERM", str(pid)], timeout=10)
            return True, ""
        except Exception:
            return False, "Could not stop it"
    if kind == "launchd":
        if not path or not safe_path(path):
            return False, "protected"
        d = plist_read(path) or {}
        lab = _label_of(path, d)
        for target in (f"gui/{os.getuid()}/{lab}", f"system/{lab}"):
            run(["launchctl", "bootout", target], timeout=15)
        try:
            os.remove(path)
            return True, ""
        except OSError as e:
            return False, str(e)
    if kind == "prefs":
        if not path or not safe_path(path):
            return False, "protected"
        try:
            if os.path.isdir(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
            return True, ""
        except OSError as e:
            return False, str(e)
    if kind == "bundle":
        if not path or not safe_path(path, want_dir=True):
            return False, "protected"
        return (_trash(path), "Moved to the Trash")
    return False, "unknown"



# ---------------------------------------------------------------- undo list
# Same contract as Windows: removals are recorded, files/folders/plists are
# moved to a backup area instead of deleted (500 MB per-item cap), and
# anything that cannot come back is labelled Can't undo with the reason.
UNDO_DIR = os.path.join(DATA, "backups", "undo")
os.makedirs(UNDO_DIR, exist_ok=True)
UNDO_CAP = 500 * 1024 ** 2


def _undo_sessions():
    return load_json("undo.json", [])


def _save_undo_session(sess):
    if not sess["items"]:
        return None
    sessions = _undo_sessions()
    sessions.insert(0, sess)
    for old in sessions[100:]:
        shutil.rmtree(os.path.join(UNDO_DIR, old["id"]), ignore_errors=True)
    save_json("undo.json", sessions[:100])
    return sess["id"]


def _backup_item(sess, it):
    """Returns (record, moved). moved=True: quarantined, removal already done."""
    rec = dict(label=it.get("label", ""), detail=it.get("detail", ""), kind=it.get("kind", ""),
               group=it.get("group", ""), size=it.get("size", 0) or 0,
               undoable=False, reason="", status="")
    if it.get("kind") == "process":
        rec["reason"] = "A stopped program can't be un-stopped — just launch it again"
        return rec, False
    path = it.get("path", "")
    if not path or not os.path.exists(path):
        rec["reason"] = "Already gone when Purge checked"
        return rec, False
    size = dir_size(path) if os.path.isdir(path) else os.path.getsize(path)
    rec["size"] = size
    if size > UNDO_CAP:
        rec["reason"] = f"Too large to back up (over {UNDO_CAP // 1024 ** 2} MB) — deleted permanently"
        return rec, False
    try:
        dest_dir = os.path.join(UNDO_DIR, sess["id"])
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, f"{len(sess['items']):03d}-" + os.path.basename(path.rstrip("/")))
        shutil.move(path, dest)
    except OSError as e:
        rec["reason"] = f"Backup failed before removal ({type(e).__name__})"
        return rec, False
    rec.update(undoable=True, orig=path, stored=dest)
    return rec, True


def _restore_item(rec):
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
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.move(stored, dest)
    except OSError as e:
        return False, str(e)
    return True, "" if dest == orig else f"Restored as {os.path.basename(dest)} (original name was taken)"


def api_undo(q, b):
    out = []
    for sess in _undo_sessions():
        items = [dict(label=i["label"], detail=i["detail"], group=i["group"], size=i.get("size", 0),
                      undoable=i["undoable"], reason=i.get("reason", ""), status=i.get("status", ""))
                 for i in sess["items"]]
        out.append(dict(id=sess["id"], t=sess["t"], name=sess["name"], tool=sess["tool"],
                        mode=sess.get("mode", ""), status=sess.get("status", "removed"), items=items,
                        count=len(items), size=sum(i["size"] for i in items),
                        undoable=sum(1 for i in items if i["undoable"] and not i["status"])))
    return dict(items=out, backup_size=dir_size(UNDO_DIR), cap=UNDO_CAP,
                backup_dir=UNDO_DIR, enabled=True)


def api_undo_restore(q, b):
    sessions = _undo_sessions()
    sess = next((x for x in sessions if x["id"] == b.get("id")), None)
    if not sess:
        return dict(ok=False, msg="That removal is no longer in the Undo list.")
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
    save_json("undo.json", sessions)
    return dict(ok=bad == 0, restored=ok, failed=bad, results=results)


def api_undo_clear(q, b):
    sessions = _undo_sessions()
    for sess in sessions:
        if b.get("id") and sess["id"] != b["id"]:
            continue
        shutil.rmtree(os.path.join(UNDO_DIR, sess["id"]), ignore_errors=True)
        for rec in sess["items"]:
            if rec["undoable"] and rec.get("status") != "restored":
                rec["undoable"] = False
                rec["reason"] = "Backup cleared"
        if sess.get("status") == "removed":
            sess["status"] = "cleared"
    save_json("undo.json", sessions)
    return dict(ok=True, backup_size=dir_size(UNDO_DIR))


def adv_apply_job(job, pid, ids):
    plan = ADV.get(pid)
    if not plan:
        JOBS[job] = dict(state="done", error="That scan expired - run it again.")
        return
    todo = [plan["items"][i] for i in ids if i in plan["items"]]
    if plan.get("remove_mode") == "files":
        todo = [i for i in todo if i["group"] == "Files & folders"]
    mode = plan.get("remove_mode", "everything")
    sess = dict(id=uuid.uuid4().hex[:12], t=dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
                name=plan["name"] or "Advanced scan",
                tool="Files & folders only" if mode == "files" else "Remove everything",
                mode=mode, items=[], status="removed")
    ok = bad = freed = 0
    log = []
    for n, it in enumerate(todo):
        JOBS[job] = dict(state="running", step=n, total=len(todo), label=it["label"])
        rec, moved = _backup_item(sess, it)
        if moved:
            good, note = True, "moved to Purge backup (Undo can bring it back)"
        else:
            try:
                good, note = apply_item(it)
            except Exception as e:
                good, note = False, str(e)
        if good:
            sess["items"].append(rec)
        if good:
            ok += 1
            freed += int(it.get("size") or 0)
            log.append(f"✓ {it['label']}")
        else:
            bad += 1
            log.append(f"✗ {it['label']} — {note}")
    undo_id = _save_undo_session(sess)
    add_history(dict(type="clean", name=plan["name"] or "Advanced scan", ok=bad == 0, count=ok, size=freed))
    JOBS[job] = dict(state="done", ok=ok, failed=bad, freed=freed, log=log, undo_id=undo_id)


def api_adv_apply(q, b):
    plan = b.get("plan", "")
    if plan not in ADV:
        return dict(error="That scan expired - run it again.")
    return dict(job=new_job(adv_apply_job, plan, [str(i) for i in b.get("ids", [])]))


# ---------------------------------------------------------------- leftover cleaner
RC_AREAS = [
    ("programs", "App bundles", "App folders in ~/Applications whose app was deleted", True),
    ("prefs", "Preference files", ".plist files whose app is gone", True),
    ("support", "Application Support", "Support folders left by deleted apps", False),
    ("caches", "Caches", "Cache folders left by deleted apps", True),
    ("logs", "Logs", "Log folders left by deleted apps", True),
    ("agents", "Launch agents", "Startup jobs pointing to a missing program", True),
    ("saved", "Saved state", "Window-state folders of deleted apps", True),
    ("containers", "Containers", "App sandbox containers of deleted apps", False),
    ("webkit", "Web storage", "Website data of deleted apps", True),
    ("crash", "Crash reports", "Crash logs of deleted apps", True),
]
RC_FOUND, RC_LOCK = {}, threading.Lock()
RC_DIR = os.path.join(DATA, "backups")
os.makedirs(RC_DIR, exist_ok=True)

RC_ROOTS = {
    "prefs": [os.path.join(HOME, "Library", "Preferences")],
    "support": [os.path.join(HOME, "Library", "Application Support")],
    "caches": [os.path.join(HOME, "Library", "Caches")],
    "logs": [os.path.join(HOME, "Library", "Logs")],
    "saved": [os.path.join(HOME, "Library", "Saved Application State")],
    "containers": [os.path.join(HOME, "Library", "Containers")],
    "webkit": [os.path.join(HOME, "Library", "WebKit"), os.path.join(HOME, "Library", "HTTPStorages")],
    "crash": [os.path.join(HOME, "Library", "Logs", "DiagnosticReports")],
}


def installed_names():
    names = set()
    for p in ("/Applications", os.path.join(HOME, "Applications")):
        if os.path.isdir(p):
            for n in os.listdir(p):
                names.add(norm(clean_name(n)))
    return names


def rc_scan_job(job, areas):
    ignored = load_json("ignore.json", {})
    found, seen = [], set()
    titles = {a[0]: a[1] for a in RC_AREAS}
    have = installed_names()

    def add(area, desc, path, size):
        fid = str(abs(hash(path)))
        if fid in seen or fid in ignored:
            return
        seen.add(fid)
        found.append(dict(id=fid, area=area, area_title=titles[area], desc=desc, path=path,
                          size=size, loc=path, data=""))

    for i, area in enumerate(areas):
        JOBS[job] = dict(state="running", step=i, total=len(areas), area=titles.get(area, area), found=len(found))
        try:
            if area == "programs":
                base = os.path.join(HOME, "Applications")
                if os.path.isdir(base):
                    for n in os.listdir(base):
                        if n.endswith(".app"):
                            p = os.path.join(base, n)
                            if not os.path.exists(os.path.join(p, "Contents", "Info.plist")):
                                add(area, f"Broken app bundle: {n}", p, 0)
            elif area == "agents":
                for folder, _s in LAUNCH_DIRS:
                    if not os.path.isdir(folder):
                        continue
                    for n in os.listdir(folder):
                        if not n.endswith(".plist"):
                            continue
                        p = os.path.join(folder, n)
                        d = plist_read(p) or {}
                        prog = d.get("Program") or ((d.get("ProgramArguments") or [""])[0])
                        if prog and os.path.isabs(prog) and not os.path.exists(prog):
                            add(area, f"Startup job with a missing program: {_label_of(p, d)}", p, 0)
            else:
                for base in RC_ROOTS.get(area, []):
                    if not os.path.isdir(base):
                        continue
                    for n in os.listdir(base):
                        p = os.path.join(base, n)
                        low = n.lower()
                        if low.startswith("com.apple."):
                            continue
                        stem = norm(re.sub(r"\.(plist|savedstate|log|crash|bundle|binarycookies)$", "", low))
                        stem = re.sub(r"^com|^org|^net|^io", "", stem)
                        if not stem or len(stem) < 4 or stem in have:
                            continue
                        if any(h and (h in stem or stem in h) for h in have):
                            continue
                        try:
                            size = dir_size(p) if os.path.isdir(p) else os.path.getsize(p)
                        except OSError:
                            size = 0
                        add(area, f"Leftover: {n}", p, size)
        except Exception:
            pass
    with RC_LOCK:
        RC_FOUND.clear()
        RC_FOUND.update({f["id"]: f for f in found})
    save_json("rc_state.json", dict(last=dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
                                    solved=int(load_json("rc_state.json", {}).get("solved", 0))))
    st = load_json("rc_state.json", {})
    JOBS[job] = dict(state="done", items=found, last=st.get("last"), solved=st.get("solved", 0))


def api_reg_areas(q, b):
    st = load_json("rc_state.json", {})
    return dict(areas=[dict(id=a, title=t, desc=d, on=on) for a, t, d, on in RC_AREAS],
                auto=bool(settings().get("rc_auto")), last=st.get("last"), solved=st.get("solved", 0))


def api_reg_scan(q, b):
    areas = [a for a in b.get("areas", []) if a in {x[0] for x in RC_AREAS}]
    if not areas:
        return dict(error="Pick at least one area to scan")
    return dict(job=new_job(rc_scan_job, areas))


def api_reg_clean(q, b):
    with RC_LOCK:
        todo = [RC_FOUND[i] for i in b.get("ids", []) if i in RC_FOUND]
    if not todo:
        return dict(done=0, failed=0)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = []
    for f in todo:
        p = f["path"]
        if os.path.isfile(p) and os.path.getsize(p) < 2_000_000:
            try:
                import base64
                with open(p, "rb") as fh:
                    backup.append(dict(path=p, b64=base64.b64encode(fh.read()).decode()))
            except OSError:
                pass
    try:
        with open(os.path.join(RC_DIR, f"{stamp}.json"), "w", encoding="utf-8") as fh:
            json.dump(dict(t=dt.datetime.now().strftime("%Y-%m-%d %H:%M"), items=backup,
                           titles=[f["desc"] for f in todo][:50]), fh)
    except OSError:
        pass
    done = failed = 0
    for f in todo:
        p = f["path"]
        if not safe_path(p):
            failed += 1
            continue
        try:
            if os.path.isdir(p):
                shutil.rmtree(p)
            else:
                os.remove(p)
            done += 1
        except OSError:
            failed += 1
    st = load_json("rc_state.json", {})
    st["solved"] = int(st.get("solved", 0)) + done
    save_json("rc_state.json", st)
    add_history(dict(type="registry", name="Leftover cleanup", ok=failed == 0, count=done, size=0))
    return dict(done=done, failed=failed, solved=st["solved"])


def api_reg_backups(q, b):
    items = []
    try:
        for n in sorted(os.listdir(RC_DIR), reverse=True):
            if not n.endswith(".json"):
                continue
            d = load_json(os.path.join("backups", n), {}) if False else None
            try:
                with open(os.path.join(RC_DIR, n), encoding="utf-8") as fh:
                    d = json.load(fh)
            except Exception:
                d = {}
            items.append(dict(name=n, t=d.get("t", n), count=len(d.get("items", [])),
                              titles=d.get("titles", [])))
    except OSError:
        pass
    return dict(items=items)


def api_reg_restore(q, b):
    name = os.path.basename(str(b.get("name", "")))
    p = os.path.join(RC_DIR, name)
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception as e:
        return dict(ok=False, restored=0, failed=0, msg=str(e))
    import base64
    ok = fail = 0
    for it in d.get("items", []):
        try:
            os.makedirs(os.path.dirname(it["path"]), exist_ok=True)
            with open(it["path"], "wb") as fh:
                fh.write(base64.b64decode(it["b64"]))
            ok += 1
        except Exception:
            fail += 1
    return dict(ok=fail == 0, restored=ok, failed=fail)


def api_reg_backup_delete(q, b):
    name = os.path.basename(str(b.get("name", "")))
    try:
        os.remove(os.path.join(RC_DIR, name))
    except OSError:
        pass
    return dict(ok=True)


def api_reg_ignore(q, b):
    ig = load_json("ignore.json", {})
    for i in b.get("ids", []):
        ig[str(i)] = 1
    save_json("ignore.json", ig)
    return dict(ok=True)


def api_reg_ignored(q, b):
    ig = load_json("ignore.json", {})
    for i in b.get("remove", []) or []:
        ig.pop(str(i), None)
    save_json("ignore.json", ig)
    return dict(items=[dict(id=k, desc="Ignored leftover", loc="") for k in ig])


# ---------------------------------------------------------------- updates
def api_updates(q, b):
    """softwareupdate lists Apple-managed updates. Listing only: Apple decides what can be removed."""
    code, out, _ = run(["softwareupdate", "--list"], timeout=180)
    items, ver = [], ""
    _c, v, _e = run(["sw_vers", "-productVersion"], timeout=10)
    if v.strip():
        ver = "macOS " + v.strip()
    for line in out.splitlines():
        m = re.search(r"\*\s*(Label:\s*)?(.+)$", line)
        if not m:
            continue
        label = m.group(2).strip()
        if not label or label.lower().startswith("software update"):
            continue
        items.append(dict(id=label, kb=norm(label)[:24] or label, type="macOS update", by="Apple",
                          on=""))
    return dict(items=items, version=ver, admin=IS_ADMIN)


def api_updates_remove(q, b):
    return dict(error="Apple installs and removes macOS updates itself — Purge only lists them here. "
                      "Use System Settings → General → Software Update.")


def api_updates_open(q, b):
    run(["open", "https://support.apple.com/en-us/100100"], timeout=10)
    return dict(ok=True)


# ---------------------------------------------------------------- settings / misc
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
    # Window appearance follows the mode live (also on the UI's first sync
    # and on a Device-mode OS flip, which arrive as effective_theme hints).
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
    threading.Thread(target=lambda: (time.sleep(0.35), os._exit(0)), daemon=True).start()
    return dict(ok=True)


def api_relaunch_admin(q, b):
    """Reopen the app with administrator rights via AppleScript (one password prompt)."""
    if IS_ADMIN:
        return dict(ok=False, msg="Purge is already running as administrator.")
    if getattr(sys, "frozen", False):
        target = os.path.abspath(os.path.join(BASE_DIR, "..", "..", ".."))
        script = f'do shell script "open -a \\"{target}\\"" with administrator privileges'
    else:
        script = ('do shell script "%s \\"%s\\" &> /dev/null &" with administrator privileges'
                  % (sys.executable.replace('"', ''), os.path.abspath(sys.argv[0]).replace('"', '')))
    code, _o, err = run(["osascript", "-e", script], timeout=180)
    return dict(ok=code == 0, msg="" if code == 0 else "Elevation was cancelled")


def api_mode(q, b):
    return dict(native=NATIVE, platform="mac")

def _ver_tuple(v):
    parts = [int(x) for x in re.findall(r"\d+", str(v))[:3]]
    return tuple(parts + [0] * (3 - len(parts)))
def _trim_notes(body, limit=900):
    lines = []
    for raw in str(body or "").splitlines():
        line = raw.strip().lstrip("#").strip()
        line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)
        line = line.replace("**", "").replace("`", "")
        if line:
            lines.append(line)
    text = "\n".join(lines)
    return text[:limit].rstrip() + ("…" if len(text) > limit else "")
def check_update(fetch=None):
    """Manual update check against GitHub releases.

    macOS is honest about this: Purge checks and shows the release notes,
    but it does not silently replace its own app bundle (an unsigned bundle
    swapped under a running app is exactly how you get a broken install).
    The button opens the download page; you drag the new Purge.app in.
    Settings and Undo backups in ~/Library/Application Support/Purge stay.
    """
    url = "https://api.github.com/repos/Makerxm800/PurgeUninstaller/releases/latest"
    try:
        if fetch is None:
            import urllib.request
            req = urllib.request.Request(url, headers={"User-Agent": f"Purge/{VERSION}",
                                                        "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read().decode("utf-8"))
        else:
            data = fetch(url)
        latest = str(data.get("tag_name", "")).strip().lstrip("vV")
        if not re.fullmatch(r"\d+(\.\d+){1,2}", latest):
            return dict(ok=False, current=VERSION, platform="mac",
                        msg="GitHub answered with a release Purge could not read.")
        page = str(data.get("html_url") or "")
        if not page.startswith("https://github.com/Makerxm800/PurgeUninstaller/releases"):
            page = "https://github.com/Makerxm800/PurgeUninstaller/releases"
        return dict(ok=True, current=VERSION, latest=latest,
                    update=_ver_tuple(latest) > _ver_tuple(VERSION), url=page,
                    platform="mac", can_silent=False, portable=False, all_users=False,
                    asset=None, notes=_trim_notes(data.get("body")),
                    msg="On macOS, updates are installed from the download page "
                        "(drag the new Purge.app into Applications).")
    except Exception as e:
        return dict(ok=False, current=VERSION, platform="mac",
                    msg=f"Could not check for updates: {e}")
def api_update_check(q, b):
    return check_update()
def api_update_install(q, b):
    # Same endpoint as Windows so the shared UI works; macOS never pretends
    # to install silently.
    return dict(ok=False, msg="On macOS, download the new version from the "
                              "release page and drag Purge.app into Applications.")
def api_open_releases(q, b):
    run(["open", "https://github.com/Makerxm800/PurgeUninstaller/releases"], timeout=10)
    return dict(ok=True)

# Junk cleaner (macOS): review-before-delete, paths must stay in the home folder.
JUNK = {}
def _junk_ok(path):
    home = os.path.normpath(os.path.expanduser("~"))
    n = os.path.normpath(str(path))
    return n.startswith(home + os.sep) and n != home and not n.startswith(DATA)
def api_junk_scan(q, b):
    def scan(job):
        items, now = [], time.time()
        def add(group, label, detail, path, size=0, checked=True, warn=""):
            items.append(dict(id=str(len(items)), kind="junk", group=group, label=label,
                              detail=detail, path=path, size=size, checked=checked, warn=warn))
        tmp = os.environ.get("TMPDIR", "/tmp")
        try:
            for name in os.listdir(tmp)[:300]:
                p = os.path.join(tmp, name)
                try:
                    if now - os.path.getmtime(p) >= 86400 and _junk_ok(p):
                        add("Temporary files", name, p, p, dir_size(p, limit=3))
                except OSError:
                    continue
        except OSError:
            pass
        caches = os.path.expanduser("~/Library/Caches")
        try:
            for name in os.listdir(caches)[:200]:
                p = os.path.join(caches, name)
                if os.path.isdir(p):
                    sz = dir_size(p, limit=3)
                    if sz > 10 * 1024 * 1024:
                        add("Temporary files", f"Cache: {name}", p, p, sz, checked=False,
                            warn="App cache - the app will rebuild it, but may sign you out")
        except OSError:
            pass
        support = os.path.expanduser("~/Library/Application Support")
        try:
            for name in os.listdir(support)[:300]:
                p = os.path.join(support, name)
                try:
                    if os.path.isdir(p) and not os.listdir(p):
                        add("Empty folders", name, p, p)
                except OSError:
                    continue
        except OSError:
            pass
        plan = uuid.uuid4().hex[:12]
        JUNK[plan] = {i["id"]: i for i in items}
        keep = ("id", "kind", "group", "label", "detail", "checked", "size", "warn")
        JOBS[job] = dict(state="done", plan=plan, items=[{k: i[k] for k in keep} for i in items])
    return dict(job=new_job(scan))
def api_junk_clean(q, b):
    plan = JUNK.get(b.get("plan", ""), {})
    ids = [str(i) for i in b.get("ids", [])]
    def clean(job):
        ok = failed = freed = 0
        for i in ids:
            it = plan.get(i)
            if not it or not _junk_ok(it["path"]):
                failed += 1
                continue
            try:
                freed += dir_size(it["path"], limit=3)
                if os.path.isdir(it["path"]) and not os.path.islink(it["path"]):
                    shutil.rmtree(it["path"])
                else:
                    os.remove(it["path"])
                ok += 1
            except OSError:
                failed += 1
        add_history(dict(type="junk", name="Junk cleanup", ok=failed == 0, count=ok, size=freed))
        JOBS[job] = dict(state="done", ok=ok, failed=failed, freed=freed)
    return dict(job=new_job(clean))


def api_open_browser(q, b):
    run(["open", f"http://127.0.0.1:{PORT}/?t={TOKEN}"], timeout=10)
    return dict(ok=True)


def api_save_csv(q, b):
    rows = b.get("rows", [])
    p = os.path.join(os.path.expanduser("~/Downloads"), "Purge programs.csv")
    try:
        with open(p, "w", encoding="utf-8-sig") as f:
            f.write(str(rows))
        return dict(ok=True, path=p)
    except OSError as e:
        return dict(ok=False, msg=str(e))


ROUTES = {"/api/apps": api_apps, "/api/size": api_size, "/api/uninstall": api_uninstall,
          "/api/job": api_job, "/api/job_cancel": api_job_cancel, "/api/restore": api_restore,
          "/api/remove_entry": api_remove_entry, "/api/open": api_open, "/api/pick": api_pick,
          "/api/startup": api_startup, "/api/startup_toggle": api_startup_toggle,
          "/api/startup_del": api_startup_del, "/api/settings": api_settings,
          "/api/history": api_history, "/api/history_clear": api_history_clear,
          "/api/undo": api_undo, "/api/undo/restore": api_undo_restore, "/api/undo/clear": api_undo_clear,
          "/api/ping": api_ping, "/api/bye": api_bye, "/api/quit": api_quit,
          "/api/relaunch_admin": api_relaunch_admin, "/api/adv/scan": api_adv_scan,
          "/api/adv/apply": api_adv_apply, "/api/reg/areas": api_reg_areas,
          "/api/reg/scan": api_reg_scan, "/api/reg/clean": api_reg_clean,
          "/api/reg/backups": api_reg_backups, "/api/reg/restore": api_reg_restore,
          "/api/reg/backup_delete": api_reg_backup_delete, "/api/reg/ignore": api_reg_ignore,
          "/api/reg/ignored": api_reg_ignored, "/api/updates": api_updates,
          "/api/updates/remove": api_updates_remove, "/api/updates/open": api_updates_open,
          "/api/store": api_store, "/api/drivers": api_drivers, "/api/mode": api_mode,
          "/api/open_browser": api_open_browser, "/api/save_csv": api_save_csv,
          "/api/update_check": api_update_check, "/api/open_releases": api_open_releases,
          "/api/update_install": api_update_install,
          "/api/junk/scan": api_junk_scan, "/api/junk/clean": api_junk_clean}

STATIC = {"/logo.png": ("logo.png", "image/png"), "/favicon.png": ("logo.png", "image/png"),
          # bundled fonts: exact-name whitelist only, so no path can escape ui/
          "/fonts/plus-jakarta-sans-400.woff2": ("fonts/plus-jakarta-sans-400.woff2", "font/woff2"), "/fonts/plus-jakarta-sans-500.woff2": ("fonts/plus-jakarta-sans-500.woff2", "font/woff2"), "/fonts/plus-jakarta-sans-600.woff2": ("fonts/plus-jakarta-sans-600.woff2", "font/woff2"), "/fonts/plus-jakarta-sans-700.woff2": ("fonts/plus-jakarta-sans-700.woff2", "font/woff2"), "/fonts/plus-jakarta-sans-800.woff2": ("fonts/plus-jakarta-sans-800.woff2", "font/woff2"), "/fonts/jetbrains-mono-400.woff2": ("fonts/jetbrains-mono-400.woff2", "font/woff2"), "/fonts/jetbrains-mono-600.woff2": ("fonts/jetbrains-mono-600.woff2", "font/woff2")}
_STATIC_CACHE = {}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 120
    wbufsize = -1
    disable_nagle_algorithm = True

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
        if method == "POST":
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
                st = settings()
                html = (f.read().replace("__TOKEN__", TOKEN).replace("__THEME__", _initial_theme(st))
                        .replace("__APPEARANCE__", json.dumps(
                            {k: st[k] for k in ("appearance_mode", "dark_theme", "light_theme")}))
                        .replace("__MOTION__", "on" if st.get("motion", True) else "off"))
            return self.send(200, html, "text/html; charset=utf-8")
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
            return self.send(404, "no icon", "text/plain")
        fn = ROUTES.get(u.path)
        if not fn:
            return self.send(404, "not found", "text/plain")
        if self.headers.get("X-Token") != TOKEN:
            return self.send(403, "forbidden", "text/plain")
        b = {}
        if raw:
            try:
                b = json.loads(raw)
            except ValueError:
                b = {}
        try:
            return self.send(200, fn(q, b))
        except Exception as e:
            return self.send(200, dict(error=f"{type(e).__name__}: {e}"))

    def do_GET(self):
        self.handle_any("GET")

    def do_POST(self):
        self.handle_any("POST")


def open_url(url):
    run(["open", url], timeout=10)


def run_native(url):
    """Own window via pywebview (WKWebView on macOS). Falls back to the browser."""
    global NATIVE, _WINDOW
    try:
        import webview
    except Exception:
        return False
    try:
        NATIVE = True
        # Startup colours from saved appearance: no white/black flash, and
        # the window appearance is set as soon as the window exists.
        eff = _effective_theme(settings())
        win = webview.create_window("Purge", url, width=1220, height=800,
                                    min_size=(900, 600),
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
        threading.Timer(1.0, paint_frame).start()
        try:
            webview.start(gui="cocoa")
        finally:
            _WINDOW = None
        return True
    except Exception:
        NATIVE = False
        _WINDOW = None
        return False


def prefetch():
    try:
        read_apps()
    except Exception:
        pass


def main():
    global PORT
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    PORT = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=prefetch, daemon=True).start()
    url = f"http://127.0.0.1:{PORT}/?t={TOKEN}"

    def leave(*_a):
        os._exit(0)

    signal.signal(signal.SIGTERM, leave)

    if "--browser" not in sys.argv and run_native(url):
        leave()
    open_url(url)
    while True:
        time.sleep(1)
        now = time.time()
        if not SEEN and now - START > 60:
            break
        if BYE_AT and LAST_PING < BYE_AT and now - BYE_AT > 12:
            break
    leave()


if __name__ == "__main__":
    main()
