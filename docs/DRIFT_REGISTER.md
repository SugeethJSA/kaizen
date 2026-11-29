# Drift register (swarm discipline)

One D-ID per unit of work. Status becomes `VERIFIED` only after the single
central verifier (`tools/verify.py`, run by the orchestrator) passes AND the
read-only Critic audit returns PASS. No worker builds; no worker commits.

| D-ID | Expectation | Files | Status |
|---|---|---|---|
| D-001 | V1 scripts archived as copies under `V1/`; SHA-256 recorded (no pre-archive baseline) | `V1/kaizen_nvenc.ps1` `8256e3da1adae9d028be56afd673915ff5f54da629549f2810b5a3122a2b985b`; `V1/kaizen_qsv.ps1` `dcf2c6009246b5eb3cb34ea0621e765047ac4255f8b9e5e915315c58da223c8c`; `V1/kaizen_macos` `5737149939f2d9373aeb953d59a81952cbf5c5a1b893ba8e51ad25b0cf42dfc4` | VERIFIED (verify.exit=0; Critic PASS 2026-11-27) |
| D-002 | Stdlib config + CLI with validation and override support | `kaizen/config.py`, `kaizen/__main__.py` | VERIFIED (verify.exit=0; Critic PASS 2026-11-27) |
| D-003 | ffprobe probe, input expansion, per-encoder FFmpeg args | `kaizen/probe.py`, `kaizen/encode.py` | VERIFIED (verify.exit=0; Critic PASS 2026-11-27) |
| D-004 | Two-lane scheduler, dry-run, resume, JSONL evidence ledger | `kaizen/pipeline.py`, `kaizen/manifest.py` | VERIFIED (verify.exit=0; Critic PASS 2026-11-27) |
| D-005 | Sample-based VMAF measurement with bounded quality adjustment | `kaizen/quality.py` | VERIFIED (verify.exit=0; Critic PASS 2026-11-27) |
| D-006 | Tests, one central verifier, README, references | `tests/*`, `tools/verify.py`, `README.md`, `docs/*` | VERIFIED (verify.exit=0; Critic PASS 2026-11-27) |
| D-007 | Entire FFmpeg options list parsed into structured, human-readable entries (type, default, range, enums, description) with search; nothing raw-only | `kaizen/ffmpeg_options.py`, `tests/test_ffmpeg_options.py` | VERIFIED (verify.exit=0, 222 passed/6 skipped; Critic PASS 2026-11-30 after FAIL remediation) |
| D-008 | Auto-updater core: GitHub Releases check, semver, platform asset selection, SHA256SUMS verification, staged download, per-platform apply, rollback-safe; no fabricated results | `kaizen/updater.py`, `tests/test_updater.py` | VERIFIED (verify.exit=0, 222 passed/6 skipped; Critic PASS 2026-11-30 after FAIL remediation + redirect-token fix) |
| D-009 | Human-readable FFmpeg catalog UI in GTK | `kaizen/catalog_ui.py`, `kaizen/capabilities.py`, `docs/FFMPEG_COVERAGE.md` | VERIFIED (verify.exit=0, 243 passed/6 skipped; Critic PASS 2026-11-30 after FAIL remediation) |
| D-010 | Update + FFmpeg-options engine bridge + CLI wiring (no collision with encoding bridge) | `kaizen/__main__.py`, `kaizen/desktop_bridge.py`, `kaizen/update_bridge.py`, `packaging/engine.py`, `tests/test_update_bridge.py` | VERIFIED (verify.exit=0, 243 passed/6 skipped; Critic PASS 2026-11-30 after FAIL remediation) |
| D-011 | GTK auto-update UI + wiring | `kaizen/update_ui.py`, `kaizen/gui.py`, `packaging/gtk_app.py`, `tests/test_update_ui.py`, `tests/test_app.py` | VERIFIED (verify.exit=0, 253 passed/6 skipped; Critic PASS 2026-11-30 after FAIL remediation) |
| D-012 | WinUI auto-update + app icon + readable FFmpeg options | `desktop/Program.cs`, `desktop/Kaizen.Desktop.csproj` | VERIFIED (dotnet build Release 0 errors/0 warnings; Critic PASS 2026-11-30 after FAIL remediation) |
| D-013 | Packaging wiring of the logo/icon set + clean uninstaller + update/uninstall docs + CI | `packaging/kaizen.spec`, `packaging/windows.iss`, `packaging/windows-gnome.iss`, `packaging/kaizen.desktop`, `packaging/AppRun`, `packaging/build_unix.py`, `.github/workflows/release.yml`, `.github/workflows/build-windows-gnome.yml`, `docs/UPDATES.md`, `docs/UNINSTALL.md`, `docs/RELEASING.md`, `README.md` | VERIFIED (Critic PASS 2026-11-30; verifier green; Inno/DMG/AppImage builds remain CI-only) |
| D-014 | Logo artwork + icon set (mother-owned; image model credential unavailable, handcrafted vector artwork) | `packaging/kaizen.svg`, `tools/release/make_icons.py`, `packaging/icons/*`, `packaging/kaizen.png`, `packaging/kaizen.ico`, `packaging/kaizen.icns` | VERIFIED (Critic PASS 2026-11-30 after FAIL remediation; `make_icons.py --check` green in verify.log) |

## Gate log

- `tools/verify.py` writes `verify.log` and `verify.exit` at the repo root.
- Critic verdict appended here after each verified wave.

**Critic (2026-11-27): PASS.** All prior BLOCKER/MAJOR findings fixed and
corroborated by `verify.log` (16 tests; measured VMAF 96.416; resume skip;
dry-run no artifacts; checked ffprobe rc). Remaining minors cleared before
commit: stale VMAF/quality pairing guarded, full SHA-256 hashes recorded,
stale wording corrected, and tests added for GPU fallback, adjustment cap and
exception-to-ledger.
