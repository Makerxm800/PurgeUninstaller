; Purge installer (Inno Setup 6)
;
; This is the fix for the v1 problem: Purge now installs like a real program.
; Real files in a real folder, a Start Menu shortcut, an entry in Windows
; Settings > Apps > Installed apps, and a working uninstaller for Purge
; itself. No single-file exe extracting itself to a temp folder.
;
; Build (from the repo root, after PyInstaller has made dist\Purge):
;   ISCC.exe /DARCH_X64 installer\Purge.iss        ; 64-bit build
;   ISCC.exe /DARCH_X86 installer\Purge.iss        ; 32-bit build (low-end laptops)
; Optional overrides: /DSourceDir=... /DOutputDir=... /DAppVersion=...
;
; Elevation model: the installer asks for the lowest privileges and lets the
; user choose. Default is a per-user install (no admin prompt) into
; %LOCALAPPDATA%\Programs\Purge; choosing "install for all users" elevates
; once and installs into Program Files. The Purge app itself also starts
; without admin rights and only asks when a system-wide job needs them.

#ifndef AppVersion
  #define AppVersion "2.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\Purge"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist\installer"
#endif
#ifdef ARCH_X86
  #define ArchSuffix "x86"
#else
  #define ArchSuffix "x64"
#endif

[Setup]
; Keep this AppId forever so upgrades replace the old install cleanly.
AppId={{EC84C05D-4301-4551-9F30-F36A19C57DCA}
AppName=Purge
AppVersion={#AppVersion}
AppVerName=Purge {#AppVersion}
AppPublisher=Makerxm800
AppPublisherURL=https://github.com/Makerxm800/PurgeUninstaller
AppSupportURL=https://github.com/Makerxm800/PurgeUninstaller/issues
AppUpdatesURL=https://github.com/Makerxm800/PurgeUninstaller/releases
AppComments=Uninstall programs and clean up what they leave behind. No account, no tracking.
DefaultDirName={autopf}\Purge
DefaultGroupName=Purge
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
#ifdef ARCH_X64
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
#endif
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=Purge-Setup-{#AppVersion}-{#ArchSuffix}
SetupIconFile=..\assets\purge.ico
UninstallDisplayIcon={app}\Purge.exe
UninstallDisplayName=Purge
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
VersionInfoVersion={#AppVersion}.0
VersionInfoCompany=Makerxm800
VersionInfoDescription=Purge Setup - Software Uninstaller
VersionInfoProductName=Purge
VersionInfoProductVersion={#AppVersion}.0

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked

[Files]
; The whole onedir folder: Purge.exe plus every file it needs, on disk.
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\Purge"; Filename: "{app}\Purge.exe"; WorkingDir: "{app}"; IconFilename: "{app}\Purge.exe"; Comment: "Uninstall programs and clean up leftovers"
Name: "{group}\Uninstall Purge"; Filename: "{uninstallexe}"; Comment: "Remove Purge from this PC"
Name: "{autodesktop}\Purge"; Filename: "{app}\Purge.exe"; WorkingDir: "{app}"; IconFilename: "{app}\Purge.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Purge.exe"; Description: "Launch Purge"; Flags: nowait postinstall skipifsilent unchecked

[UninstallDelete]
; Settings/history live in %APPDATA%\Purge and are kept on uninstall so a
; reinstall remembers them. Only the install folder itself is removed,
; which Inno Setup already does for everything it installed.
Type: filesandordirs; Name: "{app}\_internal\__pycache__"
