# -*- mode: python ; coding: utf-8 -*-
"""Build recipe for Purge on macOS -> dist/Purge.app

Usage:  python3 -m PyInstaller --noconfirm --clean Purge-mac.spec
Result: dist/Purge.app  (double-click, or drag to Applications)

GitHub builds this for both Apple Silicon and Intel - see
.github/workflows/macos.yml.
"""

import os

# Whole ui/ tree ships, including ui/fonts/*.woff2 (bundled Plus Jakarta Sans
# + JetBrains Mono) and their OFL license texts — the app needs no network for fonts.
datas = [("ui", "ui")]
binaries = []
hiddenimports = ["plistlib"]

# Bundle pywebview so the app opens in its own window (WKWebView).
# Without it Purge still builds and simply opens in the default browser.
try:
    from PyInstaller.utils.hooks import collect_all

    _d, _b, _h = collect_all("webview")
    datas += _d
    binaries += _b
    hiddenimports += _h
except Exception:
    pass

a = Analysis(
    ["purge_mac.py"],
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
    console=False,
    argv_emulation=True,        # lets macOS hand "Open With" paths to the app
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,                  # an .icns would go here; the window shows ui/logo.png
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

app = BUNDLE(
    coll,
    name="Purge.app",
    icon=None,
    bundle_identifier="com.makerxm800.purge",
    version="2.1.1",
    info_plist={
        "CFBundleName": "Purge",
        "CFBundleDisplayName": "Purge",
        "CFBundleShortVersionString": "2.1.1",
        "CFBundleVersion": "2.1.1",
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "11.0",
        "NSHumanReadableCopyright": "Copyright (c) Makerxm800",
        "LSApplicationCategoryType": "public.app-category.utilities",
        "NSRequiresAquaSystemAppearance": False,
    },
)
