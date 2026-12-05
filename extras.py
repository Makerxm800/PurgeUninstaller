"""Helper for build.bat: prints the extra PyInstaller flags for optional window packages.

build.bat runs `python extras.py` and uses whatever it prints as extra arguments.
Keep the output to a single line (build.bat reads one line).

- If pywebview is installed, ask PyInstaller to bundle it (and its native bits),
  so Purge opens in its own app window instead of a browser tab.
- If pywebview is missing, print nothing: the build still works, Purge just
  opens in the default browser.
"""
try:
    import webview  # noqa: F401
    print("--collect-all webview")
except Exception:
    print("")
