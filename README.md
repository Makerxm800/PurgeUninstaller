<p align="center"><img src="assets/purge-256.png" width="120" height="120" alt="Purge logo"></p>

# Purge

**Uninstall it. Leave nothing behind.**

Purge is a free, original software uninstaller for **Windows** (with a macOS version too). It removes a program the normal way, then scans your computer for everything the program left behind — folders, shortcuts, services, scheduled tasks, startup entries, firewall rules and registry keys — and lets you review and delete them. Nothing is removed until you confirm.

No account. No cloud. No tracking. Purge runs locally on your computer in its own app window.

![Purge dashboard](docs/screenshots/dashboard.png)

## What's new in 2.0.0

Version 1 had a real problem, and 2.0.0 fixes it properly:

- **Real installer.** Purge now installs like a normal program: real files in a real folder, a Start Menu shortcut, an optional desktop shortcut, an entry in Windows **Settings → Apps → Installed apps**, and a working uninstaller for Purge itself.
- **No more disappearing act.** The old single-file build extracted itself to a temporary folder every time it launched and deleted that folder when it closed — so it looked like it vanished and left no installed files behind. That build is gone. Purge only ships as an installed folder now.
- **No admin prompt at launch.** Purge starts like a normal app and asks for administrator rights only when a system-wide job actually needs them. Demanding admin on every launch was a big part of why v1 looked suspicious to Windows and antivirus tools.
- **Step-by-step uninstall wizard:** Confirm → Uninstall → Scan → Review → Done, with a summary log at the end.
- **New icon** — a shield with a check mark and sparkles, drawn for Purge.
- **Junk Cleaner** (temporary files, broken shortcuts, empty folders) and a **Services** manager, both review-before-delete.
- **Check for updates** in Settings — manual by default, it only asks GitHub if a newer release exists and opens the release page. It never downloads or installs anything by itself.
- **Windows x64 and x86 builds** — the 32-bit build is for low-end and older laptops.

> **Honest note about warnings:** Purge is not code-signed yet, so Windows SmartScreen may still warn on first run ("Windows protected your PC" → **More info** → **Run anyway**). That warning is about the missing signature, not a virus detection. Code signing is the real cure and is planned; until then, all of the source code is here for anyone to read. We will never promise "no antivirus warnings" — no honest unsigned app can.

## Features

### Uninstall programs

![Programs list](docs/screenshots/programs.png)

- Browse everything installed, with publisher, version, size, install date and where it came from
  - **Windows:** installed by you, all users (64-bit and 32-bit registry views), Microsoft Store apps, Microsoft apps, drivers
  - **macOS:** `/Applications`, your own `~/Applications`, Mac App Store, Homebrew casks and formulae
- Search by name or publisher, filter by source, sort by name/size/date, export the list to CSV
- Click a program for a details panel: version, size, install location, registry entry, website
- **Uninstall wizard:** Confirm → the program's own uninstaller runs → leftover scan → you review a checklist → Done with a summary log
- Uninstall one program, or select several and remove them in one batch
- Quiet uninstall for programs that support it (Windows); on macOS the app is moved to the Trash, or removed with `brew uninstall --cask --zap`
- Optional restore point before uninstalling (Windows, in Settings)
- Protected items are blocked so you cannot break your PC by accident — Windows boot-critical drivers, or macOS kernel extensions (reported, never unloaded live)

![Uninstall wizard](docs/screenshots/wizard-confirm.png)

### Leftover scan (advanced scan)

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

![Review leftovers](docs/screenshots/wizard-review.png)

Results are grouped, with counts and sizes. Tick or untick single items or whole groups, or use **Recommended / All / None**. Risky items (driver packages, shared-looking services, kernel extensions) are **unticked by default** and marked **Review**. Automatic cleanup is available in Settings but off by default — reviewing first is the safe way.

### Force Uninstall

For stubborn programs, broken entries whose uninstaller is missing, or portable apps that were never installed. Pick a **file** or a **program folder** (an app bundle on macOS), and Purge scans the whole computer for everything tied to it, then removes only what you tick — after an extra confirmation. System folders, your personal folders and Purge itself are never touched. A broken entry can also be removed from the installed-programs list on its own, followed by a leftover scan.

### Junk Cleaner

![Junk Cleaner](docs/screenshots/junk-cleaner.png)

Temporary files (today's are always kept), Windows temp, broken shortcuts and empty folders. Scanning never deletes anything: you review the list, tick what goes, and confirm. Items that need administrator rights are unticked and marked **Review**.

### Services (Windows)

![Services](docs/screenshots/services.png)

See every Windows background service with its state and start mode. Start, stop, enable, disable or delete leftover services from programs you already removed — with confirmation, and administrator rights. Services Windows itself needs are marked **Protected** and cannot be stopped or deleted. On macOS, background jobs are managed from the Startup page instead.

### Registry Cleaner / Leftover Cleaner

- **Windows:** scan chosen areas of the registry for broken or orphaned entries
- **macOS:** scan leftover app preferences, caches, Application Support, logs, launch agents, saved state, containers, WebKit storage and crash reports
- A backup is saved before every clean, and you can restore it later
- Ignore list for entries you want to keep

### Startup manager

See what launches at login, switch items on or off, or remove them completely. Windows: Run keys and Task Scheduler. macOS: launchd agents/daemons and Login Items.

### History

A log of everything Purge removed — uninstalls, leftover cleanups, junk cleanups, service changes — so you always know what happened.

### Windows Updates / macOS updates

**Windows:** list installed updates and uninstall the ones Windows allows you to remove, via `wusa`.
**macOS:** list what `softwareupdate` reports is available. Apple does not allow third-party tools to install or remove system updates, so this page is informational — Purge says so instead of pretending.

### Settings, themes and updates

![Settings](docs/screenshots/settings.png)

- 8 themes: Midnight, Aurora, Ocean, Violet Night, Ember, Light, Paper, and Match system (follows light/dark mode)

![Programs in the Light theme](docs/screenshots/programs-light.png)

- Smooth animations on or off, compact program list
- Show the uninstall wizard first, or start straight away
- Advanced scan after uninstalling, and automatic cleanup (off by default)
- Create a restore point before uninstalling or aggressive cleanup (Windows)
- **Check for updates** button, plus an optional automatic check at startup (off by default; it only asks GitHub and never installs anything)
- Settings are saved locally and survive reinstalling

### Shortcuts

`Alt+1` to `Alt+7` switch between pages (`Cmd+1`–`Cmd+7` on macOS), and `Ctrl+F` / `Cmd+F` jumps to search.

### Not included, on purpose

Purge has **no file shredder**. Securely overwriting files cannot be done honestly on modern SSDs (wear-leveling means the old data may never be overwritten), so Purge does not pretend to offer it.

## Download and install

### Windows

1. Go to the [Releases page](https://github.com/Makerxm800/PurgeUninstaller/releases) and download the installer for your PC:
   - `Purge-Setup-2.0.0-x64.exe` — almost every PC
   - `Purge-Setup-2.0.0-x86.exe` — 32-bit Windows / low-end laptops
2. Run it. By default Purge installs just for you (no administrator prompt) into `%LOCALAPPDATA%\Programs\Purge`; the installer also offers "install for all users" into Program Files.
3. Launch Purge from the Start Menu (or the desktop shortcut, if you ticked it).

To remove Purge itself: **Settings → Apps → Installed apps → Purge → Uninstall**, or Start Menu → **Uninstall Purge**. Your Purge settings in `%APPDATA%\Purge` are kept in case you reinstall; delete that folder too if you want everything gone.

A portable zip (`Purge-x64-portable.zip`) is also attached to each release for people who prefer no installer — unzip the whole folder and run `Purge.exe` from inside it. Keep the folder together; `Purge.exe` needs the files next to it.

### macOS

1. Download `Purge-macOS-arm64` (Apple Silicon) or `Purge-macOS-x86_64` (Intel) from the Releases page or the Actions artifacts.
2. Unzip and drag `Purge.app` to **Applications**.
3. It's unsigned, so the first launch needs one extra step: right-click `Purge.app` → **Open** → **Open** again.

## Safety and privacy

- **Review before delete.** Nothing is removed without your confirmation, and risky items start unticked.
- **Protected areas.** Windows system folders, your personal folders (Desktop, Documents, Downloads…), system-critical registry keys and services, and Purge's own files are blocked from deletion.
- **Backups.** Registry/preference cleaning saves a backup first; restore points are available before uninstalls and aggressive cleanup.
- **Honest failures.** If an uninstaller is missing or a program refuses to go, Purge tells you and offers Force Uninstall instead of pretending it worked.
- **Private by design.** No account, no telemetry, no tracking. The only network use is the update check you ask for (or opt into), which asks GitHub for the latest release number.
- **No packing or obfuscation.** The exe is a plain PyInstaller folder build with its icon and version information embedded, so antivirus tools can see exactly what it is.

Purge changes system settings, so read each list before you click remove. Use it at your own risk.

## Build from source

You do not need Python to use Purge — GitHub builds it. To build it yourself:

### Windows

Install Python 3.10+ (64-bit for the x64 build, 32-bit for the x86 build), then:

```
python -m pip install pyinstaller pywebview
python -m PyInstaller --noconfirm --clean Purge.spec
```

Your app folder is `dist\Purge\` (`Purge.exe` plus its files — keep them together). To build the installer, install [Inno Setup 6](https://jrsoftware.org/isinfo.php) and run:

```
ISCC.exe /DARCH_X64 installer\Purge.iss
```

(use `/DARCH_X86` for the 32-bit build). The installer lands in `dist\installer\`.

To run from source without building: `python purge.py`. Add `--browser` to force the browser window. `python purge.py --demo` opens a safe demo with sample programs where nothing can be uninstalled or deleted (used for screenshots and tests).

> **Why not C++?** See [CPP-NOTES.md](CPP-NOTES.md). Short answer: the exe already runs with no Python installed, and a C++ port would be a huge rewrite with identical behaviour and much more risk for an app that deletes registry keys.

### macOS

```sh
chmod +x build-mac.sh
./build-mac.sh
```

Or by hand: `python3 -m pip install pyinstaller pywebview && python3 -m PyInstaller --noconfirm --clean Purge-mac.spec`, then drag `dist/Purge.app` to Applications. Run from source with `python3 purge_mac.py`.

### Tests

```
python -m unittest discover -s tests -v
```

The tests cover the safety rules (protected registry keys, junk path guard, critical services), uninstall command building, settings defaults, the update check and demo mode. They run on Linux and Windows and never delete anything real.

### Project layout

```
purge.py             Windows backend: scanning, uninstalling, registry, services, junk, settings
purge_mac.py         macOS backend: the same contract, using Applications/Homebrew/launchd
ui/index.html        The whole interface, shared by both platforms (HTML, CSS, JS in one file)
ui/logo.png          App logo shown in the sidebar
assets/              Icon source (SVG) plus PNG sizes and the .ico
Purge.spec           Windows build recipe (installed-folder build)
Purge-mac.spec       macOS build recipe: Purge.app
installer/Purge.iss  Windows installer script (Inno Setup)
version.txt          Version info embedded in Purge.exe
purge.ico            Windows app icon
tests/               Unit tests
docs/screenshots/    Screenshots used in this README
site/index.html      Landing page
.github/workflows/   GitHub builds Windows x64/x86 installers and the macOS app
CPP-NOTES.md         Why the exe is not written in C++
```

## FAQ

**Does Purge need internet?**
No. It scans and cleans locally. The only exception is the update check, which you control.

**Why does Windows warn when I install it?**
Purge isn't code-signed yet, so SmartScreen warns about any new unsigned app. Click **More info → Run anyway** if you downloaded it from this repository's Releases page. Signing is the planned fix.

**Why does Purge sometimes ask for administrator rights?**
Removing system-wide programs, services, drivers, scheduled tasks and protected registry keys needs them. Purge starts without admin and only asks when a job needs it — or use the sidebar button to restart as administrator.

**Does Purge work on Linux?**
Not as an uninstaller — Linux has no single registry/Applications convention for Purge to clean. The demo mode and tests do run on Linux.

**Something is still left after cleaning.**
Items in use or protected by Windows are left alone. Close the program, restart, and scan again. For stubborn leftovers, use **Force Uninstall**.

**I removed the wrong thing in the registry.**
Open Registry Cleaner and use **Restore** to bring back a saved backup.

**Where are my settings?**
`%APPDATA%\Purge` on Windows, `~/Library/Application Support/Purge` on macOS. They stay on your computer.

## Contributing

Found a bug or have an idea? Open an **Issue** and include what you were doing, what you expected, and what happened. Screenshots help a lot.

## License

Purge is free and open source under the [MIT License](LICENSE). You can use, copy, modify, and share it, as long as the copyright and permission notices stay in place. It comes with no warranty — see the LICENSE file for the full text.

---

Made by **Makerxm800**.
