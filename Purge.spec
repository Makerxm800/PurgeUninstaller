# -*- mode: python ; coding: utf-8 -*-
"""Build recipe for Purge on Windows: a real installed folder ("onedir").

Usage:  python -m PyInstaller --noconfirm --clean Purge.spec
Result: dist\\Purge\\Purge.exe plus its files - the installer
(installer\\Purge.iss) packages this whole folder, so Purge lands on disk
like a normal program with shortcuts and an Installed Apps entry.

There is deliberately NO single-file ("onefile") build any more: onefile
extracts itself to a temp folder on every launch and deletes it on exit,
which is exactly what made v1 disappear and look virus-like.
GitHub builds this automatically - see .github/workflows/windows.yml.
"""

# Whole ui/ tree ships, including ui/fonts/*.woff2 (bundled Plus Jakarta Sans
# + JetBrains Mono) and their OFL license texts — the app needs no network for fonts.
datas = [("ui", "ui")]
binaries = []
hiddenimports = []

# Bundle the native window (pywebview) when it is installed.
# Without it Purge still builds and simply opens in the browser.
try:
    from PyInstaller.utils.hooks import collect_all

    _d, _b, _h = collect_all("webview")
    datas += _d
    binaries += _b
    hiddenimports += _h
except Exception:
    pass

a = Analysis(
    ["purge.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter", "unittest", "pydoc", "test",
        "idlelib", "turtle", "lib2to3",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Purge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,          # no black console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="purge.ico",
    version="version.txt",
    uac_admin=False,        # start like a normal app; Purge asks for admin only when a job needs it
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Purge",
)
