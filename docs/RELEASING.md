# Desktop releases

Edit **release.json**, commit, and push to main. Change `version` for a new release;
put Markdown in `release_notes` (JSON uses `\n` for line breaks). Set `prerelease`
to true for preview builds, false for stable versions. Versions use `X.Y.Z` or
`X.Y.Z-beta.1`, without the `v` prefix or build metadata.

```json
{
  "version": "0.2.0",
  "release_notes": "## Changes\n\n- Describe changes here.\n- Describe fixes here.",
  "prerelease": false
}
```

`.github/workflows/release.yml` validates the manifest, tests and builds on native
GitHub runners, packages the applications, and publishes only after every platform
succeeds. Notes are passed through a file, never evaluated as shell code. Existing
version tags cannot be overwritten. Release assets include SHA256SUMS.txt.

## Downloads

| Asset | Frontend and dependencies |
|---|---|
| Kaizen-VERSION-windows-x64.exe | Per-user Inno Setup installer; WinUI 3 with .NET/Windows App SDK, frozen Python engine, FFmpeg and FFprobe |
| Kaizen-VERSION-windows-gnome-x64.exe | Separate per-user GNOME-style GTK/libadwaita installer with bundled Python, GTK and FFmpeg; coexists with WinUI |
| Kaizen-VERSION-linux-x86_64.AppImage | GTK 4/libadwaita with frozen Python, GTK runtime and FFmpeg tools; built on Ubuntu 24.04, requiring a compatible glibc baseline |
| Kaizen-VERSION-macos-x86_64.dmg | Intel macOS GTK app and bundled runtime/tools, built on macOS 15 |
| Kaizen-VERSION-macos-arm64.dmg | Apple Silicon macOS GTK app and bundled runtime/tools, built on macOS 15 |

Windows stores installed-app settings/history under LocalAppData/Kaizen and
defaults output to Videos/Kaizen. Windows GNOME uses LocalAppData/Kaizen-GNOME and
a separate Kaizen GNOME shortcut/uninstaller. GTK releases keep settings in the platform's
per-user application configuration directory. No system Python, GTK or FFmpeg
installation is required for a successfully bundled release.

The current workflow does not perform Windows Authenticode signing or Apple
Developer ID signing/notarisation. macOS bundles are ad-hoc signed. These are
unsigned distribution builds; the file extensions alone do not imply trusted
publisher status. Native CI smoke tests are required before calling artifacts
verified on their respective platforms.

## Trigger rules

- The first commit adding release.json builds but does not publish a release.
- Later pushes changing its version on main build and publish `vVERSION`.
- Notes-only edits build but do not mutate an existing release.
- Pull requests validate/build without release write permission.
- Actions → Desktop release → Run workflow builds on demand. Check `publish` only
  when explicitly publishing the manifest's version from main.
- Actions → Add Windows GNOME release asset builds the GTK installer and appends it
  to the existing manifest-version release, extending its checksums. It does not
  replace WinUI or change the release tag. Future regular releases build both.
- If a platform fails, no public release is published. Fix it and rerun failed jobs.
- Assets are uploaded to a draft first, then published together. A retry may resume
  an existing draft only when its tag points at the exact same commit. Published
  releases and tags pointing elsewhere cannot be replaced.
- Fixing malformed previous JSON runs builds only; use a deliberate manual publish
  or a subsequent version bump after the manifest is valid.

## Documentation

- [Updating and rollback](UPDATES.md) — channels, version authority, checksum
  verification, per-platform apply behavior and offline updates.
- [Uninstalling](UNINSTALL.md) — per-platform removal commands and exactly what
  each Windows uninstaller deletes (including user settings and history).

## Icons, checksums and updater compatibility

Frozen Windows executables take their icon from `packaging/kaizen.ico`, macOS
bundles from `packaging/kaizen.icns`, and the AppImage desktop entry uses
`Icon=kaizen` with `packaging/kaizen.svg` copied into the AppDir. Those artwork
files are owned by the logo/icon wave; packaging only references them and never
regenerates them.

`SHA256SUMS.txt` is generated from the published installer assets. Before
publishing, CI validates that every installer asset has a checksum entry, that
no checksum names a missing file, that each hash actually matches, and that the
filenames are exactly those `kaizen.updater.select_asset()` requests for each
platform/frontend/architecture. A missing asset, stray checksum or hash mismatch
fails the release job before any upload.

The updater matches **exact asset names**:
`Kaizen-<version>-windows-x64.exe`, `Kaizen-<version>-windows-gnome-x64.exe`,
`Kaizen-<version>-linux-x86_64.AppImage`, `Kaizen-<version>-macos-x86_64.dmg`
and `Kaizen-<version>-macos-arm64.dmg`. Inno upgrades by stable AppId (WinUI
`34A12E6C-2891-4CCD-9720-0B10C2C8E390`, GNOME
`FEB9606D-11D5-4756-9E24-44BD390C09D8`). Never rename a released asset or rotate
an AppId for an existing channel: both are compatibility contracts, and breaking
either strands installs that can no longer find or upgrade to a release. Frozen
builds bundle `release.json` so the updater reports the desktop version;
`kaizen.__version__` is the separate library version.

Build dependencies: packaging/requirements.txt pins PyInstaller. Ubuntu/Homebrew/
Chocolatey provide native GTK/FFmpeg packages. AppImage creation uses the upstream
AppImage/appimagetool continuous tool, so OS packages/tooling can evolve between
builds. Build logs record what was installed; these are not fully hermetic builds.
