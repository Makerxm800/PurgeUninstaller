<p align="center"><img src="ui/logo.png" width="120" height="120" alt="Purge logo"></p>

# Purge
"Please dont Downlaud it  steel have that virus thingy i will change it back secure no virus K im so sorry, But you can steel downlaud it fine it dosen steeal your password or etc stuff its juste ahh glitch make you have that ahh virus so e"

**Uninstall it. Leave nothing behind.**

Purge is a modern uninstaller for **Windows and macOS**. It removes a program the normal way, then scans your whole computer for everything the program left behind and lets you review and delete it. Nothing is removed until you confirm.

It runs locally on your computer in its own app window. No account, no cloud.

**Website:** open `site/index.html` in a browser (or publish the `site` folder with GitHub Pages).

Purge has two separate backends behind the same interface: `purge.py` drives the Windows registry, services, drivers, Windows Updates and Microsoft Store; `purge_mac.py` drives `/Applications`, Homebrew, launchd and macOS's own update checker. A handful of things only exist on one platform — the tables below mark those.

---

## Features

### Uninstall programs
- Browse everything installed, with version, size, install date and where it came from
  - **Windows:** installed by you, all users, Microsoft Store, Microsoft apps, drivers
  - **macOS:** `/Applications`, your own `~/Applications`, Mac App Store, Homebrew casks and formulae
- Search by name or publisher, and filter by source
- Uninstall one program, or select several and remove them in one go
- Quiet uninstall for programs that support it (Windows); on macOS the app is simply moved to the Trash, or removed with `brew uninstall --cask --zap`
- Hover a row for a one-click Uninstall button
- Optional compact list to fit more programs on screen
- Protected items are blocked so you cannot break your Mac or PC by accident — Windows boot-critical drivers, or macOS kernel extensions (which Purge reports but never unloads live; removing a kext needs a reboot)

### Advanced scan (leftover cleanup)
After an uninstall, Purge searches for what was left behind:

| Category | Windows | macOS |
|---|---|---|
| Running processes | Programs still running from the app's folder | Same |
| Services / launchd jobs | Windows services that belong to the program | launchd agents/daemons for the app |
| Drivers | Kernel driver services and third-party driver packages | Kernel extensions (report only) |
| Scheduled tasks | Tasks that launch the program | — |
| Startup items | Run keys and startup entries | Login Items and launch agents |
| Shortcuts | Desktop, Start Menu and pinned shortcuts | — |
| Right-click menu | Explorer context menu entries and shell extensions | — |
| Firewall rules | Windows Firewall rules that point to the program | — |
| Files and folders | Program Files, Common Files, AppData, ProgramData, Temp, Start Menu folders | Preferences, Caches, Application Support, Logs, Saved App State, Containers |
| Registry / settings | Leftover registry keys and values | Leftover `.plist` preference files |

Results are grouped, with icons, counts and sizes. You can tick or untick single items, whole groups, or use **Recommended / All / None**. Risky items (for example driver packages or kernel extensions) are unticked by default and marked **Review**.

You can also let Purge delete the leftovers automatically, or review them first.

### Force Uninstall
For stubborn programs, or portable apps that were never installed. Pick a **file** or a **program folder** (an app bundle on macOS), and Purge scans the whole computer for everything tied to it, then removes only what you tick. System folders, your personal folders and Purge itself are never touched.

### Registry Cleaner / Leftover Cleaner
- **Windows:** scan chosen areas of the registry for broken or orphaned entries
- **macOS:** scan 10 areas (leftover app preferences, caches, Application Support, logs, launch agents, saved state, containers, WebKit storage, crash reports) for files whose app is gone
- A backup is saved before every clean, and you can restore it later
- Ignore list for entries you want to keep
- Optional automatic scanning

### Startup manager
See what launches at login, switch items on or off, or remove them completely. Windows: Run keys and Task Scheduler. macOS: launchd agents/daemons and Login Items.

### History
A log of everything Purge removed, so you always know what happened.

### Updates
**Windows:** list installed updates and uninstall the ones Windows allows you to remove, via `wusa`.
**macOS:** list what `softwareupdate` reports is available. Apple does not allow third-party tools to install or remove system updates, so this page is informational — Purge says so instead of pretending to do something it can't.

### Settings and themes
- 8 themes: Midnight, Aurora, Ocean, Violet Night, Ember, Light, Paper, and Match system (follows light/dark mode)
- Smooth animations on or off
- Compact program list
- Show the uninstall window first, or start straight away
- Advanced scan after uninstalling, and automatic cleanup
- Create a restore point before uninstalling (Windows only — System Restore has no macOS equivalent, so this switch is hidden there)
- Save settings, discard changes, and a warning before closing with unsaved changes

### Shortcuts
`Alt+1` to `Alt+7` switch between pages (`Cmd+1`–`Cmd+7` on macOS), and `Ctrl+F` / `Cmd+F` jumps to search.

---

## Download and run

Both apps are built by GitHub on a real machine of that OS — you do not need Python installed.

**Windows:**
1. Go to the **Actions** tab of this repository, open **Build Purge for Windows**, then the newest green run.
2. Download **Purge-windows** from the Artifacts section.
3. Pick `Purge-folder.zip` (fast start) or `Purge-single.zip` (one file, slower start).
4. Unzip and run `Purge.exe`.

**macOS:**
1. Go to the **Actions** tab, open **Build Purge for macOS**, then the newest green run.
2. Download **Purge-macOS-arm64** (Apple Silicon: M1/M2/M3/M4) or **Purge-macOS-x86_64** (Intel Mac) from the Artifacts section.
3. Unzip it and drag `Purge.app` to **Applications**.
4. It's unsigned, so the first launch needs one extra step: right-click `Purge.app` → **Open** → **Open** again. After that, a normal double-click works.

Release downloads also appear on the **Releases** page once a version tag (like `v1.0.0`) is pushed — both platforms are attached to the same release.

Purge asks for administrator/admin rights when it opens (on macOS only when you first need them, e.g. removing another user's leftovers). This lets uninstallers, services, drivers and registry/preference cleaning work without failing halfway.

> **Windows SmartScreen** and **macOS Gatekeeper** both warn about new, unsigned apps. On Windows click **More info** → **Run anyway**; on macOS right-click → **Open**. You can read all of the source code in this repository.

---

## Safety

- You review everything before it is deleted. Nothing is removed without your confirmation.
- System folders, your personal folders (Desktop, Documents, Downloads and similar) and Purge's own files are protected from deletion on both platforms.
- Registry/preference cleaning saves a backup first, and you can restore it from the app.
- Driver packages and macOS kernel extensions are unticked by default because removing the wrong one can stop hardware from working.
- On macOS, uninstalling an app moves it to the Trash rather than deleting it outright, so you can always get it back until you empty the Trash.
- Turn on **Create a restore point first** in Settings for an extra safety net (Windows).

Purge changes system settings, so use it carefully and read each list before you click remove. Use it at your own risk.

---

## Build from source

### Windows (makes `Purge.exe`)

You do **not** need Windows or Python to get the exe — GitHub builds it for you:

1. Open the **Actions** tab of this repository.
2. Choose **Build Purge for Windows**, then **Run workflow**.
3. When it finishes, download the **Purge-windows** file: `Purge-folder.zip` (fast start) or `Purge-single.zip` (one exe, slower start).
4. Unzip and run `Purge.exe`.

Pushing a tag like `v1.0.0` builds both exes and attaches them to a **Release** automatically.

There are no batch files and no build prompts: the two `.spec` files (`Purge.spec`,
`Purge-onefile.spec`) hold the whole recipe, including the icon, version info, UI folder
and the administrator-rights flag.

To build it yourself on a Windows PC: install Python 3.10+, then

```
python -m pip install pyinstaller pywebview
python -m PyInstaller --noconfirm --clean Purge.spec
```

Your app is in `dist\Purge\Purge.exe` (keep the whole folder together). For the single
file use `Purge-onefile.spec` instead → `dist\Purge.exe`.

To test without building, run `python purge.py` directly. Add `--browser` to force the browser window, or `--no-elevate` to skip the administrator prompt.

> **Why not C++?** See [CPP-NOTES.md](CPP-NOTES.md). The short answer: `Purge.exe`
> already runs with no Python installed, and a C++ port would be a 20k–30k-line rewrite
> with identical behaviour and much more risk for an app that deletes registry keys.

### macOS (makes `Purge.app`)

You do **not** need a Mac to get the download — GitHub builds it for both Apple Silicon and Intel. To build it yourself on a Mac:

```sh
chmod +x build-mac.sh
./build-mac.sh
```

This installs PyInstaller and pywebview if needed, then builds `dist/Purge.app`. Drag it to **Applications**. For the Gatekeeper warning on first launch, see **Download and run** above.

To build by hand instead of using the script:

```sh
python3 -m pip install pyinstaller pywebview
python3 -m PyInstaller --noconfirm --clean Purge-mac.spec
```

To test without building, run `python3 purge_mac.py` directly. Add `--browser` to force the default-browser window instead of the native one.

### Project layout

```
purge.py             Windows backend: scanning, uninstalling, registry, settings
purge_mac.py         macOS backend: the same contract, using Applications/Homebrew/launchd
ui/index.html        The whole interface, shared by both platforms (HTML, CSS, JS in one file)
ui/logo.png          App logo (window + favicon; not shown inside the UI)
Purge.spec           Windows build recipe: folder version (fast start)
Purge-onefile.spec   Windows build recipe: single file
Purge-mac.spec       macOS build recipe: Purge.app
build-mac.sh         macOS build script (runs Purge-mac.spec for you)
version.txt          Version info shown in Explorer (Windows)
purge.ico            Windows app icon
site/index.html      Landing page
.github/workflows/   GitHub builds the Windows exe and the macOS app for you
CPP-NOTES.md         Why the exe is not written in C++
```

---

## FAQ

**Does Purge need internet?**
No. It scans and cleans your PC locally.

**Why does it ask for administrator rights?**
Removing services, drivers, scheduled tasks and protected registry keys (Windows), or another user's leftovers (macOS), needs them. Without admin, those items are skipped instead of failing.

**Does Purge work on Linux?**
No, only Windows and macOS. Linux has no single registry/Applications-folder convention or package manager that every distro shares, so the same feature set isn't possible there.

**Why can't macOS Purge remove software updates?**
Apple doesn't allow third-party apps to manage system updates — only `softwareupdate`/System Settings can. The Updates page lists what's available so you know, and tells you to use System Settings to install or remove it.

**Something is still left after cleaning.**
Items in use or protected by the OS are left alone. Close the program, restart, and scan again. For stubborn leftovers, use **Force Uninstall**.

**I removed the wrong thing in the registry / preferences.**
Open the Registry Cleaner (Windows) or Leftover Cleaner (macOS) and use **Restore** to bring back a saved backup.

**Where do my settings go?**
Purge keeps them locally on your PC. Use **Save settings** in Settings to keep your changes.

---

## Contributing

Found a bug or have an idea? Open an **Issue** and include what you were doing, what you expected, and what happened. Screenshots help a lot.

---

Made by **Makerxm800**.
