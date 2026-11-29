# Uninstalling Kaizen

The Windows installers deliberately remove user settings and history as well as
the application. **Back up anything you want to keep before uninstalling.**
Encoded output videos are not removed (see "What is kept" below).

## Windows (WinUI)

Open **Settings → Apps → Installed apps → Kaizen → Uninstall**, or run the
uninstaller from the application directory:

```powershell
& "$env:LOCALAPPDATA\Programs\Kaizen\unins000.exe"
# Non-interactive variant (no confirmation, no reboot):
& "$env:LOCALAPPDATA\Programs\Kaizen\unins000.exe" /SILENT /SUPPRESSMSGBOXES /NORESTART
```

The executable may be `unins001.exe` or higher after repeated upgrades; the
Settings entry is always correct.

**Deleted:** `%LOCALAPPDATA%\Programs\Kaizen` (app, frozen Python engine,
bundled FFmpeg, icon), `%LOCALAPPDATA%\Kaizen` (settings, UI state and
append-only history), update staging under `%LOCALAPPDATA%\Kaizen\updates` and
`%LOCALAPPDATA%\Kaizen-GNOME\updates`, Start-menu/Desktop shortcuts created by
the installer, and temp `Kaizen-*.exe` installer copies. The checkbox task for a
desktop shortcut is unchecked by default; any leftover shortcut is removed too.

## Windows (GNOME-style GTK build)

This is a separate install with its own AppId and Start-menu entry.
**Settings → Apps → Installed apps → Kaizen GNOME → Uninstall**, or:

```powershell
& "$env:LOCALAPPDATA\Programs\Kaizen-GNOME\unins000.exe"
& "$env:LOCALAPPDATA\Programs\Kaizen-GNOME\unins000.exe" /SILENT /SUPPRESSMSGBOXES /NORESTART
```

**Deleted:** `%LOCALAPPDATA%\Programs\Kaizen-GNOME` (GTK app, bundled Python/
GTK/FFmpeg, icon), `%LOCALAPPDATA%\Kaizen-GNOME` (including
`kaizen-desktop.json` settings/history), update staging in both
`Kaizen-GNOME\updates` and `Kaizen\updates`, leftover shortcuts and temp
installer copies. GTK UI state may also sit in the GLib config directory
(`%APPDATA%\kaizen`); remove it separately if you want a completely clean slate.

The WinUI application and its settings are untouched by this uninstaller (and
vice versa); only the shared update-staging folder is cleared as noted above.

## Linux (AppImage)

There is no installer or uninstaller. Quit Kaizen, then remove the AppImage, its
rollback backup and any per-user data you no longer need:

```bash
rm -f ~/Downloads/Kaizen-*.AppImage ~/Downloads/Kaizen-*.AppImage.bak
rm -rf "${XDG_CONFIG_HOME:-$HOME/.config}/kaizen"   # settings, UI state, history
rm -rf "$HOME/.cache/kaizen/updates"                # staged update downloads
```

Adjust the first path to wherever you keep the AppImage. If you manually
installed the desktop entry or icon shipped in the AppImage, remove
`~/.local/share/applications/kaizen.desktop` and the `kaizen.svg` you copied
into `~/.local/share/icons/`. `Icon=kaizen` needs that icon only for such a
manual desktop entry; deleting the AppImage alone leaves no system service
behind.

## macOS

Quit Kaizen, move `Kaizen.app` from `Applications` (or wherever you dragged it)
to the Trash, then remove the downloaded DMG and per-user data:

```bash
rm -f ~/Downloads/Kaizen-*.dmg
rm -rf "$HOME/Library/Application Support/Kaizen"   # kaizen-desktop.json, history
rm -rf "$HOME/Library/Application Support/kaizen"   # GTK UI state (ui.json)
rm -rf "$HOME/Library/Caches/Kaizen/updates"        # staged update downloads
```

These are ad-hoc-signed, not notarized builds; macOS approval was required when
you first opened them. No LaunchAgent, daemon or privileged helper is installed.

## What is kept

- **Encoded outputs** under `~/Videos/Kaizen` (the default output directory)
  are your files, not application data, and are never deleted by these steps.
- Any custom output directory or manifest you configured elsewhere is also
  left alone.
- GitHub release assets/downloads outside the staging folders above are not
  removed automatically.

See [UPDATES.md](UPDATES.md) for rollback options after a failed update.
