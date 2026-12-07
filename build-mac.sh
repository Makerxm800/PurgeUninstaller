#!/usr/bin/env bash
# Purge - build Purge.app on this Mac.
#
#   ./build-mac.sh          -> dist/Purge.app  (double-click it)
#
# Needs Python 3.10+ (brew install python) and nothing else: the script
# installs PyInstaller and pywebview for you. No .bat files involved.
set -e
cd "$(dirname "$0")"

echo "============================================"
echo " Purge - macOS build"
echo "============================================"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 was not found. Install it first:"
  echo "  brew install python"
  exit 1
fi

if [ ! -f purge_mac.py ] || [ ! -f ui/index.html ]; then
  echo "Missing purge_mac.py or ui/index.html - run this from the Purge folder."
  exit 1
fi

python3 -m pip show pyinstaller >/dev/null 2>&1 || {
  echo "Installing PyInstaller..."
  python3 -m pip install --upgrade pyinstaller
}
echo "Installing native-window support (pywebview)..."
python3 -m pip install --upgrade pywebview >/dev/null 2>&1 || \
  echo "  pywebview could not be installed - Purge will open in your browser instead."

echo
echo "Building Purge.app ..."
python3 -m PyInstaller --noconfirm --clean Purge-mac.spec

if [ ! -d "dist/Purge.app" ]; then
  echo "Build failed - see the errors above."
  exit 1
fi

echo
echo "Done: dist/Purge.app"
echo "Drag it to Applications, then open it."
echo
echo "First launch of an unsigned app: right-click Purge.app -> Open, then Open again."
echo "(After that, a normal double-click works.)"
