# Native Windows desktop

The `desktop` project uses C# / WinUI 3 and the Windows App SDK. GTK is not
required. The Python standard-library encoding engine runs in a separate process;
FFmpeg stays in child processes and sends JSON progress to the desktop.

Build and run from this repository with a .NET 8 SDK:

```powershell
dotnet build desktop/Kaizen.Desktop.csproj -c Release
& desktop/bin/Release/net8.0-windows10.0.19041.0/win-x64/Kaizen.Desktop.exe
```

The unpackaged build carries Windows App SDK runtime dependencies. Keep the output
folder together. Python and FFmpeg/FFprobe must be on PATH; set KAIZEN_PYTHON to a
Python executable to override it. The app locates the repository above its build
folder. Installation outside the repository needs a future distribution bundle.

Settings and the selected queue are saved in `kaizen-desktop.json` in the repository.
Live tracking shows engine commands, diagnostics, frame/FPS, bitrate, speed, size,
and estimated completion. The stop button finishes active jobs before stopping
new assignments. Closing is blocked while an encode is active. Restarting skips
successful manifest entries; partial videos are restarted rather than continued.
GPU selection performs a real one-frame encode before assigning jobs. On Intel Arc,
QSV is selected when NVENC cannot initialize. Existing running GTK processes must
finish before they can use this fix.
