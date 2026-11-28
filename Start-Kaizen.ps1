param()
$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
& dotnet build "$projectRoot/desktop/Kaizen.Desktop.csproj" -c Release
if ($LASTEXITCODE -ne 0) { throw 'Native desktop build failed.' }
Start-Process -FilePath "$projectRoot/desktop/bin/Release/net8.0-windows10.0.19041.0/win-x64/Kaizen.Desktop.exe" -WorkingDirectory $projectRoot
