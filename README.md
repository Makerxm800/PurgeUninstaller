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

1. Go to the **Releases** page of this repository.
2. Download `Purge.zip` and unzip it.
3. Run `Purge.exe`.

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

You need Windows and Python 3.10+ installed.

1. Download or clone this repository.
2. Delete the old `build` and `dist` folders if they exist.
3. Double-click `build.bat` and wait for it to finish.
4. Your app is in the new `dist` folder (`dist\Purge\Purge.exe` for the fast folder build, or `dist\Purge.exe` for the single-file build).

The build script asks two questions (with 10-second defaults): folder vs single file, and whether the exe asks for administrator rights at launch. If `pywebview` cannot be installed, the build still works — Purge just opens in your browser instead of its own window.

To test without building, run `python purge.py` directly. Add `--browser` to force the browser window, or `--no-elevate` to skip the administrator prompt.

### macOS (explains Windows-only)

Purge cannot run on macOS (see above). `build-mac.sh` builds a small Mac app (`dist/Purge.app`) that opens and explains that clearly:

```sh
chmod +x build-mac.sh
./build-mac.sh
```

### Project layout

```
purge.py        Backend: scanning, uninstalling, registry, settings
ui/index.html   The whole interface (HTML, CSS and JavaScript in one file)
ui/logo.png     App logo (also used as the favicon)
extras.py       Helper used by the build to include optional window packages
build.bat       One-click Windows build script
build-mac.sh    macOS build (Windows-only message app)
version.txt     Version info for the exe
purge.ico       App icon
site/index.html Landing page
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
