<p align="center"><img src="assets/purge-256.png" width="120" height="120" alt="Purge logo"></p>

# Purge

**Uninstall it. Leave nothing behind.**

Purge is a free, original software uninstaller for **Windows** (with a macOS version too). It removes a program the normal way, then scans your computer for everything the program left behind — folders, shortcuts, services, scheduled tasks, startup entries, firewall rules and registry keys — and lets you review and delete them. Nothing is removed until you confirm.

No account. No cloud. No tracking. Purge runs locally on your computer in its own app window.

<p align="center"><img src="docs/screenshots/hero.png" width="640" alt="Purge — uninstall it, leave nothing behind"></p>

<p align="center"><img src="docs/purge-showcase.gif" width="720" alt="Purge showcase"></p>

Full showcase video: [docs/purge-showcase.mp4](docs/purge-showcase.mp4)

## What's new in 2.1.1

- **The whole window follows your theme.** The outside frame — titlebar and border, not just the inside — now matches Dark, Light, Device and the style you picked: dark styles get a dark tinted frame with light text, light styles a light frame with dark text, and Device follows your system when it flips. No more white titlebar over a dark app. It applies the moment you click a style and from the first moment Purge opens. (On macOS the window follows Dark/Light/Device; macOS does not allow per-style titlebar colours.)
- **One selected style, clearly.** Settings → Appearance used to mark two style cards at once, which looked like a glitch. Now exactly one card is selected — the style on screen, ringed and tagged **In use** — and clicking any style applies it straight away. Your other pick is still remembered quietly for Device mode.

## What's new in 2.1.0

- **Silent updates (Windows).** Settings → **Check for updates** shows what's new, then **Download & install silently** downloads the right installer for your PC, checks it against GitHub's size and fingerprint, installs it quietly, and reopens Purge. Settings, history and Undo backups stay. If anything fails, Purge stays open, tells you exactly why, and offers the normal installer or the download page. Portable copies are told honestly that there is nothing to upgrade in place, with an "install properly & update" option. An all-users install still needs one Windows permission prompt, and SmartScreen may still warn (see below) — Purge does not pretend otherwise. On macOS the check shows the release notes and opens the download page.
- **Deep leftover removal.** The scan now hunts down everything a program left: updater/helper folders in AppData, publisher-nested registry keys, services, drivers, scheduled tasks, startup entries, shortcuts, firewall rules and right-click menu entries — not just a couple of files. Strong matches are ticked; risky or shared-looking ones start unticked and marked **Review**.
- **Clear removal modes.** **Remove everything** (recommended), **Files & folders only**, or **Just uninstall** — in the wizard, in Force Uninstall, and as your default in Settings. No more mystery toggles, and nothing deletes without review.
- **Undo list.** Removals are backed up (files and folders are quarantined, registry/startup/task/service/firewall entries are recorded), and the **Undo** page can bring them back. Things that honestly can't be undone — a program's own uninstaller, driver packages, items over 500 MB — are labelled **Can't undo** with the reason.
- **Dark, Light or Device — then a theme name.** Settings → Appearance starts with the mode: **Dark** (dark mode, always), **Light** (light mode, always) or **Device** (follows your system). Below it, one optional **Style** list with everything together: Midnight, Aurora, Ocean, Violet Night, Ember, Graphite, Sunset, Daylight, Paper and Ice — the newest three are tagged **NEW** (layered surfaces, tinted borders, readable text, no flat black with grey borders). Clicking a style applies it straight away and the mode follows it. Your chosen dark style and light style are both remembered, so Device switches between exactly those two. Everything previews for real, applies on click, and is saved straight away.
- **New font across the whole app.** Every screen now uses **Plus Jakarta Sans** (paths and registry keys use **JetBrains Mono**), bundled with the app so it looks the same offline on Windows and macOS — no font downloads, nothing fetched from the internet. Both fonts are open-license (SIL Open Font License 1.1; see `ui/fonts/OFL-*.txt`) and are credited to their authors below — they are not original to Purge.
- **New icon and remade controls.** An app window dissolving into particles over a sweep arc. Toggles and buttons have proper hover, press and focus states in every theme.
- **Real installer, no admin at launch** (from 2.0.0): real files in a real folder, Start Menu shortcut, an entry in Windows **Settings → Apps → Installed apps**, a working uninstaller for Purge itself, and administrator rights only when a system-wide job needs them.

**Coming soon** (planned, not in this version yet — they show in the app tagged **Coming soon** and do not run anything today):

- **Outdated apps** — see which programs have a newer version
- **Disk space map** — see what is taking up your space
- **Scheduled cleanup** — clean junk automatically on a schedule
- **Duplicate finder** — find copies of the same file

> **Honest note about warnings:** Purge is not code-signed yet, so Windows SmartScreen may warn on first run and on a downloaded update installer ("Windows protected your PC" → **More info** → **Run anyway**). That warning is about the missing signature, not a virus detection. Code signing is the real cure and is planned; until then, all of the source code is here for anyone to read. We will never promise "no antivirus warnings" — no honest unsigned app can.

## Features

### Uninstall programs

![Programs list](docs/screenshots/programs.png)

- Browse everything installed, with publisher, version, size, install date and where it came from
  - **Windows:** installed by you, all users (64-bit and 32-bit registry views), Microsoft Store apps, Microsoft apps, drivers
  - **macOS:** `/Applications`, your own `~/Applications`, Mac App Store, Homebrew casks and formulae
- Search by name or publisher, filter by source, sort by name/size/date, export the list to CSV
- Click a program for a details panel: version, size, install location, registry entry, website
- **Uninstall wizard:** Confirm (pick a removal mode) → the program's own uninstaller runs → leftover scan → you review a checklist → Done with a summary log
- **Removal modes:** **Remove everything**, **Files & folders only** (registry, services and tasks are not even scanned), or **Just uninstall**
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

Results are grouped, with counts and sizes. Tick or untick single items or whole groups, or use **Recommended / All / None**. Risky items (driver packages, shared-looking services, kernel extensions) are **unticked by default** and marked **Review**. Nothing is deleted without your review — there is no automatic cleanup.

### Undo

![Undo list](docs/screenshots/undo.png)

Every removal is recorded on the **Undo** page: what was removed, when, how, and whether it can come back. Files, folders and shortcuts are quarantined in a backup area; registry keys and values, startup entries, scheduled tasks, services and firewall rules are recorded so they can be recreated. Restoring never overwrites — if something is back in the way, the restored copy lands next to it. Items that can't be brought back (a program's own uninstaller, driver packages, anything over the 500 MB backup cap, cleared backups) say **Can't undo** and why. The backup can be turned off in Settings, and cleared per removal or all at once.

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

A log of everything Purge removed — uninstalls, leftover cleanups, junk cleanups, service changes — so you always know what happened. The **Undo** page next to it is where removals can be brought back.

### Windows Updates / macOS updates

**Windows:** list installed updates and uninstall the ones Windows allows you to remove, via `wusa`.
**macOS:** list what `softwareupdate` reports is available. Apple does not allow third-party tools to install or remove system updates, so this page is informational — Purge says so instead of pretending.

### Settings, themes and updates

![Settings](docs/screenshots/settings.png)

- Appearance in Settings, in order: first the mode — **Dark** (dark mode, always), **Light** (light mode, always) or **Device** (follows your system's light/dark setting live) — then **Style** (optional), one list with everything together: Midnight, Aurora, Ocean, Violet Night, Ember, Graphite, Sunset, Daylight, Paper and Ice (Graphite, Sunset and Ice are tagged **NEW**), each with layered surfaces, tinted borders and readable secondary text. Clicking a style applies it and the mode follows it (in Device mode it is remembered for that side of the system setting). The style in use right now is badged **In use**; your other pick stays **Selected** for when the mode or your system flips. Clicking a mode or a style applies it everywhere instantly and saves it — no Save button needed for appearance

![Programs in Daylight, a light style](docs/screenshots/programs-light.png)

- Smooth animations on or off, compact program list
- Show the uninstall wizard first, or start straight away
- Default removal mode: Remove everything, Files & folders only, or Just uninstall
- Back up removals for Undo (on by default)
- Create a restore point before uninstalling or aggressive cleanup (Windows)
- **Check for updates** with release notes and, on Windows, **Download & install silently**: Purge downloads the installer for your PC's architecture, verifies its size and GitHub fingerprint, installs quietly and reopens — settings and Undo backups stay, and any failure leaves Purge open with the exact reason plus a normal-installer/download-page fallback. Optional automatic check at startup (off by default) only shows a notice; installing always waits for your click. On macOS the button opens the download page
- Settings are saved locally and survive reinstalling

### Shortcuts

`Alt+1` to `Alt+7` switch between pages (`Cmd+1`–`Cmd+7` on macOS), and `Ctrl+F` / `Cmd+F` jumps to search.

### Not included, on purpose

Purge has **no file shredder**. Securely overwriting files cannot be done honestly on modern SSDs (wear-leveling means the old data may never be overwritten), so Purge does not pretend to offer it.

## Download and install

### Windows

1. Go to the [Releases page](https://github.com/Makerxm800/PurgeUninstaller/releases) and download the installer for your PC:
   - `Purge-Setup-2.1.1-x64.exe` — almost every PC
   - `Purge-Setup-2.1.1-x86.exe` — 32-bit Windows / low-end laptops
2. Run it. By default Purge installs just for you (no administrator prompt) into `%LOCALAPPDATA%\Programs\Purge`; the installer also offers "install for all users" into Program Files.
3. Launch Purge from the Start Menu (or the desktop shortcut, if you ticked it).

To remove Purge itself: **Settings → Apps → Installed apps → Purge → Uninstall**, or Start Menu → **Uninstall Purge**. Your Purge settings in `%APPDATA%\Purge` are kept in case you reinstall; delete that folder too if you want everything gone.

A portable zip (`Purge-x64-portable.zip`) is also attached to each release for people who prefer no installer — unzip the whole folder and run `Purge.exe` from inside it. Keep the folder together; `Purge.exe` needs the files next to it. Portable copies can't silent-update in place (there is no install to upgrade); Purge says so and offers to install properly instead.

### macOS

1. Download `Purge-macOS-arm64` (Apple Silicon) or `Purge-macOS-x86_64` (Intel) from the Releases page or the Actions artifacts.
2. Unzip and drag `Purge.app` to **Applications**.
3. It's unsigned, so the first launch needs one extra step: right-click `Purge.app` → **Open** → **Open** again.

## Safety and privacy

- **Review before delete.** Nothing is removed without your confirmation, and risky items start unticked.
- **Protected areas.** Windows system folders, your personal folders (Desktop, Documents, Downloads…), system-critical registry keys and services, and Purge's own files are blocked from deletion.
- **Backups.** Removals are backed up for the Undo page; registry/preference cleaning saves a backup first; restore points are available before uninstalls and aggressive cleanup.
- **Honest failures.** If an uninstaller is missing or a program refuses to go, Purge tells you and offers Force Uninstall instead of pretending it worked.
- **Private by design.** No account, no telemetry, no tracking. The only network use is updates: the check you ask for (or opt into) asks GitHub for the latest release, and the installer is only downloaded from this repository's GitHub release when you click install — its name, size and fingerprint are verified before anything runs.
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

The tests cover the safety rules (protected registry keys, junk path guard, critical services), uninstall command building, settings defaults, deep leftover removal, the Undo list, themes, the silent updater (asset validation, verified download, exact installer flags, portable/failure fallbacks — all mocked, no real download or install) and demo mode. They run on Linux and Windows and never delete anything real.

### Project layout

```
purge.py             Windows backend: scanning, uninstalling, registry, services, junk, settings
purge_mac.py         macOS backend: the same contract, using Applications/Homebrew/launchd
ui/index.html        The whole interface, shared by both platforms (HTML, CSS, JS in one file)
ui/logo.png          App logo shown in the sidebar
ui/fonts/            Bundled Plus Jakarta Sans + JetBrains Mono (woff2) and their OFL licenses
assets/              Icon source (SVG) plus PNG sizes and the .ico
Purge.spec           Windows build recipe (installed-folder build)
Purge-mac.spec       macOS build recipe: Purge.app
installer/Purge.iss  Windows installer script (Inno Setup)
version.txt          Version info embedded in Purge.exe
purge.ico            Windows app icon
tests/               Unit tests
docs/screenshots/    Screenshots used in this README (hero.png is the 1:1 product shot)
docs/purge-showcase.mp4 / .gif  Short showcase video
site/index.html      Landing page
.github/workflows/   GitHub builds Windows x64/x86 installers and the macOS app
CPP-NOTES.md         Why the exe is not written in C++
```

## FAQ

**Does Purge need internet?**
No. It scans and cleans locally. The only exception is updates, which you control: checking asks GitHub for the latest release, and downloading only happens when you click install.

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

The bundled fonts are not part of that MIT grant: **Plus Jakarta Sans** (Copyright 2020 The Plus Jakarta Sans Project Authors) and **JetBrains Mono** (Copyright 2020 The JetBrains Mono Project Authors) are used under the SIL Open Font License 1.1. Their license texts ship with the app in `ui/fonts/OFL-PlusJakartaSans.txt` and `ui/fonts/OFL-JetBrainsMono.txt`.

---

Made by **Makerxm800**.
