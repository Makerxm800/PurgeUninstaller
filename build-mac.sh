#!/usr/bin/env bash
# Purge - macOS build script.
#
# Purge is a Windows app: it reads the Windows registry, services, drivers,
# scheduled tasks, Windows Firewall, Windows Updates and Microsoft Store apps.
# None of those exist on macOS, so there is no Mac version with the same
# features. This script builds a small macOS app that opens and explains
# that clearly, instead of crashing or pretending to work.
set -e
cd "$(dirname "$0")"

echo "============================================"
echo " Purge - macOS build"
echo "============================================"
echo
echo "Heads up: Purge is Windows-only. It cleans the Windows registry,"
echo "services, drivers, Windows Updates and Store apps - macOS has none"
echo "of those, so a Mac version with the same features is not possible."
echo "This build makes a Mac app that opens and says so, politely."
echo

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 was not found. Install it first, e.g. with Homebrew:"
  echo "  brew install python"
  exit 1
fi

if [ ! -f purge.py ] || [ ! -f ui/index.html ]; then
  echo "Missing purge.py or ui/index.html - run this from the Purge folder."
  exit 1
fi

python3 -m pip show pyinstaller >/dev/null 2>&1 || {
  echo "Installing PyInstaller..."
  python3 -m pip install --upgrade pyinstaller
}

echo
echo "Building Purge for macOS ..."
python3 -m PyInstaller --noconfirm --clean \
  --name Purge \
  --windowed \
  --add-data "ui:ui" \
  --exclude-module tkinter --exclude-module unittest --exclude-module pydoc --exclude-module test \
  --exclude-module idlelib --exclude-module turtle --exclude-module lib2to3 \
  purge.py

echo
echo "Done. Your app is at dist/Purge.app"
echo "Open it to see the Windows-only message."
