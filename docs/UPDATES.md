# Updating Kaizen

Kaizen updates are ordinary [GitHub Releases](https://github.com/SugeethJSA/kaizen/releases)
assets. The updater never *claims* a silent install succeeded on your behalf and
never reports an install just because a file was downloaded: the new version is
only *verified* when it starts after your restart.

## Channels and version authority

- **stable** — the newest published, non-draft, non-prerelease release
  (`/releases/latest`). A stable `X.Y.Z` always outranks `X.Y.Z-beta.N`.
- **prerelease** — preview tags such as `0.2.0-beta.1`. Opt in with
  `python -m kaizen update --include-prerelease` (or `--include-prerelease` on
  the bridge). The in-app buttons use the stable channel only.

Two version numbers exist and are **not** interchangeable:

| Value | Meaning |
|---|---|
| `version` in `release.json` | The **desktop app** version. Frozen builds bundle this manifest, so `kaizen.updater.current_version()` reads a real version from `sys._MEIPASS` / the app directory instead of guessing. |
| `kaizen.__version__` | The **library** version (currently `2.0.0`). It is a last-resort fallback, not the packaged app version; packaged builds must never rely on it. |

`current_version()` checks, in order: `KAIZEN_APP_VERSION` (explicit operator
override), `kaizen-release.json` or `release.json` in the frozen bundle, the
directory named by `KAIZEN_APP_DIR`, the current working directory, the
executable's directory, and the source checkout. If none of those carries a
manifest, it falls back to `kaizen.__version__` — which is the *library*
version and can be wrong for a desktop release. Frozen builds therefore always
bundle `release.json`; when checking from source, run from the repository root
or set `KAIZEN_APP_VERSION` explicitly. An explicitly invalid version is
reported as **Not available** rather than treated as a real release.

Tags are `v<version>` (for example `v0.2.0`); assets omit the `v`.

## Command line

```powershell
python -m kaizen update --check --json          # default: check only
python -m kaizen update --apply --json          # download, verify, apply
python -m kaizen update --apply --json --include-prerelease --repo OWNER/REPO
```

Without `--json` the same report is printed as readable `[update]` lines.
Useful fields in the JSON report:

- `ok` — the *request* completed without a fatal error.
- `verified` — the downloaded file matched the published SHA-256. This is
  checksum verification, **not** installation verification.
- `apply.status` — one of `started` (Windows installer launched), `opened
  verified installer` (macOS DMG opened), `replaced` (AppImage swapped),
  `rolled_back`, or `failed`.
- `success` — true only for a verified installation. For these unsigned builds
  it stays false until the new version is observed after a restart.
- `state` — `restart_required` when action is needed; `phases[].executed` shows
  which planned steps actually ran.

## In-app paths

- **GTK / AppImage / macOS**: open the **Updates** page. Use **Check for
  updates**, then **Download & install update**. The optional **Check for
  updates automatically** switch only performs a check; it does not install.
- **Windows WinUI / Windows GNOME**: open the **Updates** tab and use the same
  **Check for updates** and **Download & install update** buttons. The details
  box shows the updater's raw report, including the honest status text.

Both frontends call the same engine bridge (`--update check` / `--update
apply --json`). They do not enable the prerelease channel.

## Verification and asset names

Every download is accepted only after its size and SHA-256 match
`SHA256SUMS.txt` from the **same release** and the same HTTPS host. A missing
checksum, a size mismatch or a hash mismatch discards the partial file. The
GitHub token is never sent to asset/checksum hosts and redirects that leave the
API origin drop credentials.

You can repeat the check yourself:

```bash
# Linux / macOS (from the directory holding SHA256SUMS.txt)
sha256sum -c SHA256SUMS.txt --ignore-missing
```

```powershell
# Windows: compare Get-FileHash output with the line in SHA256SUMS.txt
Get-FileHash -Algorithm SHA256 .\Kaizen-0.2.0-windows-x64.exe
```

The updater selects assets by **exact filename**. These names are a
compatibility contract and must not be changed for an existing channel:

| Install | Asset |
|---|---|
| Windows WinUI | `Kaizen-<version>-windows-x64.exe` |
| Windows GNOME | `Kaizen-<version>-windows-gnome-x64.exe` |
| Linux AppImage | `Kaizen-<version>-linux-x86_64.AppImage` |
| macOS Intel | `Kaizen-<version>-macos-x86_64.dmg` |
| macOS Apple Silicon | `Kaizen-<version>-macos-arm64.dmg` |

CI refuses to publish unless `SHA256SUMS.txt` covers every asset and the asset
names are exactly those `kaizen.updater.select_asset()` asks for.

## Applying, by platform

### Windows (WinUI and GNOME installers)

The verified `.exe` is launched detached with
`/SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /RESTARTAPPLICATIONS`.
Inno Setup closes apps holding application files and attempts to restart those
registered for restart; no machine reboot is forced. Kaizen should exit so the
installer can replace files. The report says `started`, not `installed`:
**quit Kaizen, let the installer finish, then relaunch Kaizen yourself if it does
not come back**. Upgrades keep the same Inno AppId
(WinUI `34A12E6C-2891-4CCD-9720-0B10C2C8E390`, GNOME
`FEB9606D-11D5-4756-9E24-44BD390C09D8`), so an upgrade replaces the existing
per-user install rather than creating a second one. An upgrade clears the old
application folder before copying the new files, so do not store personal files
in the install directory. Settings/history under `%LOCALAPPDATA%\Kaizen` survive
upgrades. To go back, uninstall the new version and reinstall the previous asset
(see [UNINSTALL.md](UNINSTALL.md)).

### Linux AppImage

The running AppImage is located through `KAIZEN_CURRENT_APPIMAGE`, `APPIMAGE`
or `argv[0]`. The updater copies the current file to `<image>.bak`, atomically
replaces it with the verified new AppImage and makes it executable. If the
replace or chmod fails it restores the `.bak` and reports `rolled_back`. Keep
the `.bak` until the new version has run successfully, then delete it. Relaunch
the AppImage to verify the new version.

### macOS

The verified DMG is only **opened** with `open`; there is no silent install.
These builds are ad-hoc signed and **not notarized**, so Gatekeeper/user
approval is required. Approve the installer, drag `Kaizen.app` into
`Applications`, replacing the old copy, then relaunch Kaizen. If the new build
fails, move the previous `Kaizen.app` back from Trash. The report says `opened
verified installer`, never `installed`.

## Offline / air-gapped machines

`python -m kaizen update` needs the GitHub API, so it cannot run on an isolated
machine. Update manually:

1. On a connected machine, download the correct asset and `SHA256SUMS.txt`
   from the release page and verify the asset (commands above).
2. Transfer both files to the target machine using your approved media.
3. Re-verify the SHA-256 on the target machine before running anything.
4. Apply by hand: run the Windows installer normally (leave default options),
   replace the Linux AppImage keeping a `.bak`, or open the macOS DMG and
   approve it. Restart Kaizen and confirm the new version in **Updates**.

Do not skip step 3: a checksum file is only trustworthy when it came from the
same release as the asset.

## Honest status boundary

For all three platforms, `--apply` reports that an installer was started, a DMG
was opened, or an AppImage was replaced. **None of them claims installation
until a restart verifies it.** `success: false` with `state: restart_required`
is the expected result of a successful handoff, not a failure.
