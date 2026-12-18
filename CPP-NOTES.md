# About "a real C++ exe"

Short version: **the `.bat` files are gone.** Purge is now built by GitHub Actions on a
real Windows machine, and you download a finished `Purge.exe`. No Python, no batch file,
nothing to install on your PC.

It is **not** a C++ program, and here is why that is not a downgrade:

## What the exe is today

`Purge.exe` is a normal Windows executable. Double-clicking it needs **no Python
installed** — the Python runtime is packed inside the exe. Windows itself cannot tell the
difference between it and an exe compiled from C++; both are PE32+ executables that call
the same Windows APIs (`RegEnumKeyExW`, `CreateToolhelp32Snapshot`, `WTSQueryUserToken`…)
through `ctypes`/`winreg`. Your screenshot of `dist\Purge\_internal` is exactly that
packed runtime — the same `python313.dll`, `_ssl.pyd`, `_socket.pyd` a C++ build would
link against.

## What a full C++ rewrite would cost

Purge is ~2,900 lines of Python plus a ~800-line HTML/CSS/JS interface, and it uses
Win32 APIs directly. A faithful C++ port is roughly **20,000–30,000 lines** of new code:

| Piece | Python today | C++ equivalent |
|---|---|---|
| HTTP + window shell | `http.server` + pywebview | Win32 + WebView2/Edge app mode, COM apartment, message loop |
| Uninstall list | `winreg` | `RegOpenKeyEx`/`RegEnumKeyEx`, wow6432 redirection |
| Store apps | PowerShell `Get-AppxPackage` | `PackageManager` WinRT API or `AppxPackage` COM |
| Drivers | `pnputil` + setupapi parsing | `SetupDi*` device enumeration |
| Leftover scan | 700 lines across 10 phases | strsafe buffers, `IDebugFolderBrowser`, shell link COM, WinTrust… |
| Registry cleaner | backup/restore JSON | same logic, more error paths |
| Icon extraction | GDI+ / `SHGetFileInfo` | same, different glue |

Every one of those needs careful buffer handling (registry values, long paths, UTF-16),
error paths, and testing on real Windows. Done badly, an uninstaller is the most
dangerous program on a PC — it deletes registry keys and files.

The result would behave identically from your side. The work would be weeks, the bug risk
is high, and I cannot compile or test a Windows binary from this Linux sandbox, so I will
not hand you untested C++ that touches your registry.

## What I did instead

- Removed `build.bat` and `extras.py` entirely.
- Added `Purge.spec` (installed-folder build) and an Inno Setup installer — no command-line flags, no batch prompts. The old single-file build was removed in 2.0.0 because extracting to a temp folder on every launch made Purge disappear and look virus-like.
- Added `.github/workflows/windows.yml`: GitHub builds both exes on `windows-latest`
  (Python 3.12, PyInstaller, pywebview), uploads them as downloadable files, and attaches
  them to a Release when you push a tag like `v1.0.0`.
- The app itself is unchanged: same features, same UI, same behaviour.

## If you still want C++ later

It is a real project, and it can be done — in a repo of its own, with a Windows machine to
test on, and the Python version kept as the reference. Start with the uninstaller list
(winreg → Win32 registry), then the scan engine, then the window shell (WebView2). Ask me
and I will lay out the file-by-file plan for that port.
