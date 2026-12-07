# -*- mode: python ; coding: utf-8 -*-
"""Build recipe for the single-file version of Purge (one Purge.exe, slower start).

Usage:  python -m PyInstaller --noconfirm --clean Purge-onefile.spec
Result: dist\\Purge.exe
"""

datas = [("ui", "ui")]
binaries = []
hiddenimports = []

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
    a.binaries,
    a.datas,
    [],
    name="Purge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="purge.ico",
    version="version.txt",
    uac_admin=True,
)
