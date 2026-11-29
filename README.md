# KAIZEN V2 — evidence-driven video optimisation pipeline

Kaizen reduces large local video collections using a shared queue. CPU software
encoding (`libx265`) and GPU hardware encoding
(`hevc_nvenc` / `hevc_qsv` / `hevc_videotoolbox`) run concurrently on separate
videos. Each input is encoded once; the next free worker takes the next video.
V2 adds the piece V1 lacked: **measured evidence**. When
sampling is enabled (default), every completed encode writes a JSONL row with
VMAF, file-size ratio, encode time and exit code. Nothing is claimed without a
measurement; `vmaf: null` means no measurement was made.

The original scripts are preserved as copies in [`V1/`](V1/) (hashes in
`docs/DRIFT_REGISTER.md`).

## Quick start

```powershell
copy config.example.json config.json
# edit inputs / output_dir in config.json
python -m kaizen --config config.json --dry-run     # inspect exact ffmpeg commands
python -m kaizen --config config.json               # run CPU and GPU workers
python -m kaizen --config config.json --lane cpu    # one lane only
```

CLI overrides: `--output`, `--manifest`, `--cpu-crf`, `--gpu-quality`,
`--gpu-encoder`, `--target-vmaf`, `--sample-seconds`, `--max-adjustments`,
`--ffmpeg`, `--ffprobe`, `--no-resume`, `--no-dry-run`, `--write-config`.

Requires FFmpeg/FFprobe on `PATH` (with `libx265`, `libvmaf`, and a GPU encoder
if you want the GPU lane). Runtime dependencies: **none** beyond the standard
library. `pytest` is only needed for tests.

## What changes vs V1

| V1 | V2 |
|---|---|
| Three near-duplicate PowerShell scripts | One CLI + small stdlib modules |
| Hard-coded quality, no equivalence check | Sample VMAF check, bounded CRF/CQ adjustment |
| No record of results | Append-only `kaizen_manifest.jsonl` ledger |
| Manual re-run risks duplicate work | Resume skips already-completed inputs |
| No way to inspect before running | `--dry-run` prints exact commands |
| GPU script must be chosen manually | GPU encoder auto-detected from `ffmpeg -encoders` |
| macOS script broken | Encoder-specific args incl. VideoToolbox mapping (documented assumption) |

## Layout

```
kaizen/        config, probe, encode, quality, pipeline, manifest, CLI
V1/            original PowerShell scripts (archived copies; hashes in docs)
tools/verify.py  one canonical verifier (orchestrator only)
tests/         unit tests
docs/          DESIGN (claim-to-evidence), DRIFT_REGISTER, REFERENCES
config.example.json
```

## Verification

```powershell
python tools/verify.py
```

It compiles the package, runs pytest, and executes a synthetic end-to-end CPU
encode, then writes `verify.log` / `verify.exit`. Per swarm discipline, only the
orchestrator runs this; workers never build and never commit.

See `docs/DESIGN.md` for honest limitations and `docs/DRIFT_REGISTER.md` for
D-ID status.

## Desktop releases

Update `release.json` with a new `version` and Markdown `release_notes`, then push
to `main`. GitHub Actions builds separate Windows WinUI and GNOME-style `.exe` installers, Linux `.AppImage`,
and Intel/Apple Silicon macOS `.dmg` files with bundled runtimes and FFmpeg tools.
All platform builds must pass before a release is published. The initial manifest
addition is build-only; subsequent version bumps publish automatically.

See [release instructions](docs/RELEASING.md) for prereleases, manual build-only
runs, checksums, platform baselines, and the current unsigned signing status.
See [updating and rollback](docs/UPDATES.md) for channels, version authority,
checksum verification and per-platform update behavior, and
[uninstalling](docs/UNINSTALL.md) for removal commands and the data the Windows
uninstallers delete.

Frozen builds carry the Kaizen icon (`.ico` on Windows, `.icns` in the macOS
bundle, `Icon=kaizen` with `packaging/kaizen.svg` in the AppImage) and a bundled
`release.json` so the updater never guesses the desktop version. Every release
publishes `SHA256SUMS.txt`, and CI refuses to publish unless it covers every
installer and the asset names match what the updater expects. Asset filenames
and the Inno AppIds are compatibility contracts: do not rename them for a
released channel. Windows and macOS builds are unsigned (macOS is ad-hoc signed
and not notarized), so normal OS approval prompts still apply.

## Application regression tests

`python -m pytest -q` runs unit tests and, when the MSYS2 GTK runtime is installed,
a GTK interaction test for settings, guided navigation, and live progress. The GTK
test isolates its settings in a temporary directory. WinUI's JSON bridge is tested
for valid events and invalid configuration; WinUI visual interaction is not covered.

Opt in to real-video integration checks using two short clips from `~/Videos`:

```powershell
$env:KAIZEN_REAL_VIDEO_TESTS = '1'
python -m pytest tests/test_real_media.py -v
```

These create two-second, scaled test clips in pytest temporary folders and exercise
CPU x265 and Intel QSV, progress events, HEVC outputs, atomic publishing and resume.
They verify the originals' size and modification time remain unchanged. QSV checks
skip when that hardware encoder is unavailable. They do not assess full-length
quality or long-duration thermal stability.

## Full FFmpeg access and visual workflows

The GTK sidebar now includes **FFmpeg features**, **FFmpeg workbench**, **Visual job
builder**, and **Media workflows**. The catalog reads your installed build; the
workbench runs exact JSON argument arrays with diagnostics and stop controls.
The visual builder supports multiple inputs/outputs and typed component options,
with explicit global/input/output scope. Media workflow forms produce reviewable
jobs for common video, audio, subtitle, image, container, streaming and capture tasks.
Generated jobs do not run until Run FFmpeg is selected in the workbench.

See `docs/FFMPEG_COVERAGE.md` for the distinction between command access, dedicated
visual controls and actual integration verification. Complex graphs still use
filtergraph text, and device/protocol support depends on the installed build and
runtime environment. The guided quality/manifest policies do not apply to expert
workbench jobs.
