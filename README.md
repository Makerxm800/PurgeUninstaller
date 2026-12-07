<p align="center"><img src="ui/logo.png" width="120" height="120" alt="Purge logo"></p>

# Purge

**Uninstall it. Leave nothing behind.**

Purge is a modern Windows uninstaller. It removes a program the normal way, then scans your whole PC for everything the program left behind and lets you review and delete it. Nothing is removed until you confirm.

It runs locally on your PC in its own app window. No account, no cloud.

**Website:** open `site/index.html` in a browser (or publish the `site` folder with GitHub Pages).

> **Windows only.** Purge works with the Windows registry, services, drivers, Windows Updates and Microsoft Store apps. macOS and Linux have none of those, so a Mac or Linux version with the same features is not possible. `build-mac.sh` builds a small Mac app that opens and explains this clearly instead of crashing.

---

## Features

### Uninstall programs
- Browse everything installed, with version, size, install date and where it came from (installed by you, all users, Microsoft Store, Microsoft apps, drivers)
- Search by name or publisher, and filter by source
- Uninstall one program, or select several and remove them in one go
- Quiet uninstall for programs that support it
- Hover a row for a one-click Uninstall button
- Optional compact list to fit more programs on screen
- Protected Windows drivers are blocked so you cannot break your PC by accident

### Advanced scan (leftover cleanup)
After an uninstall, Purge searches for what was left behind:

| Category | What it finds |
|---|---|
| Running processes | Programs still running from the app's folder (stopped before deleting) |
| Services | Windows services that belong to the program |
| Drivers | Kernel driver services and third-party driver packages |
| Scheduled tasks | Tasks that launch the program |
| Startup items | Run keys and startup entries |
| Shortcuts | Desktop, Start Menu and pinned shortcuts |
| Right-click menu | Explorer context menu entries and shell extensions |
| Firewall rules | Windows Firewall rules that point to the program |
| Files and folders | Install folder, Program Files, Common Files, AppData (Local, Roaming, LocalLow), ProgramData, Temp, Start Menu folders |
| Registry | Leftover keys and values |

Results are grouped, with icons, counts and sizes. You can tick or untick single items, whole groups, or use **Recommended / All / None**. Risky items (for example driver packages) are unticked by default and marked **Review**.

You can also let Purge delete the leftovers automatically, or review them first.

### Force Uninstall
For stubborn programs, or portable apps that were never installed. Pick a **file** or a **program folder**, and Purge scans the whole PC for everything tied to it, then removes only what you tick. Windows folders, your personal folders and Purge itself are never touched.

### Registry Cleaner
- Scan chosen areas of the registry for broken or orphaned entries
- A backup is saved before every clean, and you can restore it later
- Ignore list for entries you want to keep
- Optional automatic scanning

### Startup manager
See what launches with Windows, switch items on or off, or remove them completely.

### History
A log of everything Purge removed, so you always know what happened.

### Windows Updates
List installed Windows updates and uninstall the ones Windows allows you to remove.

### Settings and themes
- 8 themes: Midnight, Aurora, Ocean, Violet Night, Ember, Light, Paper, and Match system (follows Windows light/dark)
- Smooth animations on or off
- Compact program list
- Show the uninstall window first, or start straight away
- Advanced scan after uninstalling, and automatic cleanup
- Create a restore point before uninstalling
- Save settings, discard changes, and a warning before closing with unsaved changes

### Shortcuts
`Alt+1` to `Alt+7` switch between pages, and `Ctrl+F` jumps to search.

---

## Download and run

The exe is built by GitHub on a real Windows machine — you do not need Python.

1. Go to the **Actions** tab of this repository, open **Build Purge for Windows**, then the newest green run.
2. Download **Purge-windows** from the Artifacts section.
3. Pick `Purge-folder.zip` (fast start) or `Purge-single.zip` (one file, slower start).
4. Unzip and run `Purge.exe`.

Release downloads also appear on the **Releases** page once a version tag (like `v1.0.0`) is pushed.

Purge asks for administrator rights when it opens. This lets uninstallers, services, drivers and registry cleaning work without failing halfway.

> **Windows SmartScreen warning:** new, unsigned apps are often flagged. Click **More info**, then **Run anyway**. You can read all of the source code in this repository.

---

## Safety

- You review everything before it is deleted. Nothing is removed without your confirmation.
- Windows system folders, your personal folders (Desktop, Documents, Downloads and similar) and Purge's own files are protected from deletion.
- Registry cleaning saves a backup first, and you can restore it from the app.
- Driver packages are unticked by default because removing the wrong one can stop hardware from working.
- Turn on **Create a restore point first** in Settings for an extra safety net.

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

### macOS (explains Windows-only)

Purge cannot run on macOS (see above). `build-mac.sh` builds a small Mac app (`dist/Purge.app`) that opens and explains that clearly:

```sh
chmod +x build-mac.sh
./build-mac.sh
```

### Project layout

```
purge.py            Backend: scanning, uninstalling, registry, settings
ui/index.html       The whole interface (HTML, CSS and JavaScript in one file)
ui/logo.png         App logo (window + favicon; not shown inside the UI)
Purge.spec          Build recipe: folder version (fast start)
Purge-onefile.spec  Build recipe: single file
build-mac.sh        macOS build (Windows-only message app)
version.txt         Version info shown in Explorer
purge.ico           App icon
site/index.html     Landing page
.github/workflows/  GitHub builds the Windows exe for you
CPP-NOTES.md        Why the exe is not written in C++
```

---

## FAQ

**Does Purge need internet?**
No. It scans and cleans your PC locally.

**Why does it ask for administrator rights?**
Removing services, drivers, scheduled tasks and protected registry keys needs them. Without admin, those items would be skipped.

**Does Purge work on Mac or Linux?**
No. Purge is Windows-only because it works with the Windows registry, services, drivers, Windows Updates and Microsoft Store apps. macOS and Linux have none of those, so a version with the same features is not possible there. On Mac, `build-mac.sh` makes an app that explains this.

**Something is still left after cleaning.**
Items in use or protected by Windows are left alone. Close the program, restart Windows, and scan again. For stubborn leftovers, use **Force Uninstall**.

**I removed the wrong thing in the registry.**
Open the Registry Cleaner and use **Restore** to bring back a saved backup.

**Where do my settings go?**
Purge keeps them locally on your PC. Use **Save settings** in Settings to keep your changes.

---

## Contributing

Found a bug or have an idea? Open an **Issue** and include what you were doing, what you expected, and what happened. Screenshots help a lot.

---

Made by **Makerxm800**.
