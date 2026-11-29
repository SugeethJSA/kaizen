; Kaizen GNOME (GTK on Windows) per-user installer. Keep AppId,
; OutputBaseFilename and the dist\Kaizen-GNOME path stable: Inno upgrades by
; AppId and the auto-updater selects assets by exact filename.
[Setup]
AppId={{FEB9606D-11D5-4756-9E24-44BD390C09D8}
AppName=Kaizen GNOME
AppVersion={#AppVersion}
VersionInfoVersion={#NumericVersion}.0
DefaultDirName={localappdata}\Programs\Kaizen-GNOME
DefaultGroupName=Kaizen GNOME
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\release-assets
OutputBaseFilename=Kaizen-{#AppVersion}-windows-gnome-x64
Compression=lzma2
SolidCompression=yes
; Same shared Kaizen artwork as the WinUI build; the Add/Remove Programs entry
; points at the copy installed into {app} below.
SetupIconFile=..\packaging\kaizen.ico
UninstallDisplayIcon={app}\kaizen.ico
; Silent, restart-safe upgrades: the updater launches this installer with
; /SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /RESTARTAPPLICATIONS.
; No forced machine reboot; Inno closes and restarts apps holding app files.
CloseApplications=yes
RestartApplications=yes
; Uninstall deliberately removes per-user Kaizen GNOME data; silence the warning.
UsedUserAreasWarning=no

[Files]
Source: "..\dist\Kaizen-GNOME\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\packaging\kaizen.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Kaizen GNOME"; Filename: "{app}\Kaizen-GNOME.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\Kaizen GNOME"; Filename: "{app}\Kaizen-GNOME.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[InstallDelete]
; First step of an upgrade: clear the previous installed tree so removed
; modules cannot survive beside this version. Settings/history under
; {localappdata}\Kaizen-GNOME are NOT touched by an upgrade.
Type: filesandordirs; Name: "{app}\*"

[UninstallDelete]
; WARNING: uninstalling Kaizen GNOME also deletes per-user settings, UI state
; and history under Kaizen-GNOME. Back up anything you need first (see
; docs/UNINSTALL.md).
; Installed application tree, frozen GTK runtime and bundled FFmpeg tools.
Type: filesandordirs; Name: "{app}"
; Auto-updater staging (verified downloads / temp installers). The updater
; currently stages Windows builds under Kaizen\updates even for this frontend,
; so both staging directories are removed.
Type: filesandordirs; Name: "{localappdata}\Kaizen-GNOME\updates"
Type: filesandordirs; Name: "{localappdata}\Kaizen\updates"
; Settings, UI state and history for this frontend.
Type: filesandordirs; Name: "{localappdata}\Kaizen-GNOME"
; Shortcuts left behind by earlier versions with different Tasks choices.
Type: files; Name: "{group}\Kaizen GNOME.lnk"
Type: files; Name: "{autodesktop}\Kaizen GNOME.lnk"
; Installer copies downloaded into the user's temp folder by older builds.
Type: files; Name: "{localappdata}\Temp\Kaizen-*.exe"

[Run]
Filename: "{app}\Kaizen-GNOME.exe"; Description: "Launch Kaizen GNOME"; Flags: nowait postinstall skipifsilent
