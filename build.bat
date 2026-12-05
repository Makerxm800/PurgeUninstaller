@echo off
setlocal
cd /d "%~dp0"
echo ============================================
echo  Purge - build script
echo ============================================

rem --- check the files the build needs are here ---
if not exist "purge.py" (
  echo Missing purge.py - run this from the Purge folder.
  pause
  exit /b 1
)
if not exist "ui\index.html" (
  echo Missing ui\index.html - the app interface is gone.
  pause
  exit /b 1
)
if not exist "purge.ico" (
  echo Missing purge.ico - the app icon is gone.
  pause
  exit /b 1
)
if not exist "version.txt" (
  echo Missing version.txt - the exe version info is gone.
  pause
  exit /b 1
)

rem --- check Python (where alone finds the Microsoft Store shim, so test it runs) ---
where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.10+ from https://python.org first,
  echo and tick "Add python.exe to PATH" during setup.
  pause
  exit /b 1
)
python --version >nul 2>nul
if errorlevel 1 (
  echo Python looks broken (the Microsoft Store shortcut is not Python).
  echo Install Python 3.10+ from https://python.org, tick "Add python.exe to PATH",
  echo then run this again.
  pause
  exit /b 1
)
python -m pip --version >nul 2>nul
if errorlevel 1 (
  echo pip was not found. Reinstall Python from https://python.org and tick
  echo "pip" during setup, then run this again.
  pause
  exit /b 1
)

python -m pip show pyinstaller >nul 2>nul
if errorlevel 1 (
  echo Installing PyInstaller...
  python -m pip install --upgrade pyinstaller
)

echo Installing native-window support (pywebview)...
python -m pip install --upgrade pywebview >nul 2>nul
if errorlevel 1 (
  echo   pywebview could not be installed - Purge will open in your browser instead.
)

echo.
echo  [1] Fast start - a folder (dist\Purge\Purge.exe). Opens in about a second. Recommended.
echo  [2] Single file (dist\Purge.exe). Unpacks itself on every launch, so it opens slower.
choice /c 12 /n /d 1 /t 10 /m "Build type? [1/2] (1 in 10 seconds): "
if errorlevel 2 (set MODE=--onefile) else (set MODE=--onedir)

echo.
choice /c YN /n /d Y /t 10 /m "Ask for administrator rights at launch, so uninstallers/drivers/registry never fail? [Y/N] (Y in 10 seconds): "
if errorlevel 2 (set ADM=) else (set ADM=--uac-admin)

set EXTRA=
for /f "delims=" %%i in ('python extras.py') do set EXTRA=%%i

echo.
echo Building Purge ...
python -m PyInstaller --noconfirm --clean ^
  --name Purge ^
  %MODE% ^
  %ADM% ^
  --windowed ^
  --icon purge.ico ^
  --add-data "ui;ui" ^
  --version-file version.txt ^
  --exclude-module tkinter --exclude-module unittest --exclude-module pydoc --exclude-module test ^
  --exclude-module idlelib --exclude-module turtle --exclude-module lib2to3 ^
  %EXTRA% ^
  purge.py

if errorlevel 1 (
  echo.
  echo Build failed - see the errors above.
  pause
  exit /b 1
)

echo.
if "%MODE%"=="--onedir" (
  echo Done. Your app is at dist\Purge\Purge.exe  ^(keep the whole Purge folder together^)
) else (
  echo Done. Your app is at dist\Purge.exe
)
pause
