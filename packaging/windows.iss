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
UninstallDisplayIcon={app}\Kaizen.Desktop.exe
[Files]
Source: "..\build\windows\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\Kaizen"; Filename: "{app}\Kaizen.Desktop.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\Kaizen"; Filename: "{app}\Kaizen.Desktop.exe"; WorkingDir: "{app}"; Tasks: desktopicon
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
[Run]
Filename: "{app}\Kaizen.Desktop.exe"; Description: "Launch Kaizen"; Flags: nowait postinstall skipifsilent
