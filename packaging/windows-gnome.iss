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
UninstallDisplayIcon={app}\Kaizen-GNOME.exe
[Files]
Source: "..\dist\Kaizen-GNOME\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\Kaizen GNOME"; Filename: "{app}\Kaizen-GNOME.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\Kaizen GNOME"; Filename: "{app}\Kaizen-GNOME.exe"; WorkingDir: "{app}"; Tasks: desktopicon
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
[Run]
Filename: "{app}\Kaizen-GNOME.exe"; Description: "Launch Kaizen GNOME"; Flags: nowait postinstall skipifsilent
