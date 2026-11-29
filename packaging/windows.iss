; Kaizen (WinUI) per-user installer. Keep AppId, OutputBaseFilename and the
; frozen engine path stable: Inno upgrades by AppId and the auto-updater selects
; release assets by exact filename (see kaizen/updater.py:select_asset).
[Setup]
AppId={{34A12E6C-2891-4CCD-9720-0B10C2C8E390}
AppName=Kaizen
AppVersion={#AppVersion}
VersionInfoVersion={#NumericVersion}.0
DefaultDirName={localappdata}\Programs\Kaizen
DefaultGroupName=Kaizen
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\release-assets
OutputBaseFilename=Kaizen-{#AppVersion}-windows-x64
Compression=lzma2
SolidCompression=yes
; The shared Kaizen artwork (mother-owned) is used for the installer and for
; the Add/Remove Programs entry. Inno 6 has no separate uninstaller icon file.
SetupIconFile=..\packaging\kaizen.ico
UninstallDisplayIcon={app}\kaizen.ico
; Silent, restart-safe upgrades: the updater launches this installer with
; /SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /RESTARTAPPLICATIONS.
; Do not force a machine reboot; close apps holding app files and let Inno
; restart them afterwards. The app verifies the new version after its restart.
CloseApplications=yes
RestartApplications=yes
; Uninstall deliberately removes per-user Kaizen data; silence the compiler warning.
UsedUserAreasWarning=no

[Files]
Source: "..\build\windows\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\packaging\kaizen.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Kaizen"; Filename: "{app}\Kaizen.Desktop.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\Kaizen"; Filename: "{app}\Kaizen.Desktop.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[InstallDelete]
; First step of an upgrade: clear the previous installed tree so modules that
; no longer ship cannot survive beside the new ones. This runs before [Files]
; and before the new uninstaller is written. User settings/history live under
; {localappdata}\Kaizen and are deliberately NOT touched by an upgrade.
Type: filesandordirs; Name: "{app}\*"

[UninstallDelete]
; WARNING: uninstalling Kaizen also deletes per-user settings, UI state and the
; append-only history. Back up anything you need first (see docs/UNINSTALL.md).
; Installed application tree, frozen engine and bundled FFmpeg tools.
Type: filesandordirs; Name: "{app}"
; Auto-updater staging (verified downloads / temp installers). Both application
; directories are covered because the updater currently stages Windows builds
; under Kaizen\updates even for the GNOME frontend.
Type: filesandordirs; Name: "{localappdata}\Kaizen\updates"
Type: filesandordirs; Name: "{localappdata}\Kaizen-GNOME\updates"
; Settings, UI state and history for this frontend.
Type: filesandordirs; Name: "{localappdata}\Kaizen"
; Shortcuts left behind by earlier versions with different Tasks choices.
Type: files; Name: "{group}\Kaizen.lnk"
Type: files; Name: "{autodesktop}\Kaizen.lnk"
; Installer copies downloaded into the user's temp folder by older builds.
Type: files; Name: "{localappdata}\Temp\Kaizen-*.exe"

[Run]
Filename: "{app}\Kaizen.Desktop.exe"; Description: "Launch Kaizen"; Flags: nowait postinstall skipifsilent
