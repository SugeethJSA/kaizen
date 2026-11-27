# Kaizen V2 design and claim-to-evidence ledger

V1 (three near-duplicate PowerShell scripts) is archived as copies in `V1/`
(SHA-256 hashes in `DRIFT_REGISTER.md`; no independent pre-archive baseline exists).
V2 is a stdlib-only Python pipeline. Minimal moving parts: one config file, one
CLI, one JSONL ledger, one verifier.

## Architecture

```
inputs -> ffprobe -> task queue -> CPU lane (libx265)  -> encoded/CPU/<name> (cpu).mp4
                              \-> GPU lane (auto nvenc/qsv/videotoolbox)
                                   -> encoded/GPU/<name> (gpu).mp4

per task: short sample encode -> VMAF vs source -> at most N quality steps -> final encode
          -> JSONL row: input, lane, quality, VMAF, size ratio, seconds, rc
```

Two lane threads run concurrently; each lane processes at most one file at a
time. `resume` skips inputs already recorded with `returncode == 0` in the
manifest. No external Python packages are needed at runtime.

## Claim-to-evidence (master-scientist discipline)

| Claim in V1 / design | Status | Evidence |
|---|---|---|
| x265 CRF 28 ≈ x264 CRF 23 at ~half the size | **partially supported** (external reference, not measured here) | FFmpeg H.265 guide; ForaSoft 2026 comparison measured ~38% bitrate saving at equal VMAF, not exactly 50%. See `REFERENCES.md`. |
| `medium` preset is the right batch trade-off | **partially supported** (external) | Community guidance: `veryslow` gains only 3–5% over `slow` at 3–5x time. See `REFERENCES.md`. |
| Hardware encoders do not accept CRF | **verified from encoder docs** | NVENC uses CQ/QP/bitrate, QSV `global_quality`, VideoToolbox `q:v`; implemented in `kaizen/encode.py`. |
| V2 produces output at or above `target_vmaf` | **unverified until a real run** | V2 measures VMAF on a middle segment and stores it in `kaizen_manifest.jsonl`. No value is invented. |
| GPU lane is faster than CPU lane | **unverified until a real run** | Both lanes record wall-clock `seconds` in the manifest. |
| Every input is encoded | **verified by central smoke run** | One JSONL row per (input, lane); `tools/verify.py` checks a synthetic end-to-end encode (`verify.log`). |

Assumptions are labelled: the VideoToolbox `q:v` mapping (`gpu_quality * 2.3`,
so 28 -> 64) is a documented assumption in `encode.py`, not a measured
equivalence.

## Honest limitations

- VMAF is measured on a short middle segment, not the whole file. Outliers
  elsewhere are not detected.
- Attachment-picture/thumbnail stream handling from V1 is intentionally not
  reproduced; only primary video, first audio, and subtitles are mapped.
- 10-bit output is used when an HDR transfer characteristic **and** BT.2020
  primaries are both present; the GPU lane stays 8-bit `yuv420p`.
- GPU auto-detection inspects `ffmpeg -encoders` only — it confirms the codec
  is compiled in, not that an accelerator is actually available at runtime.
- VideoToolbox `q:v` direction (higher = better) is an assumption, unlike CRF/CQ
  (lower = better); `improve_quality()` encodes this explicitly.
- VMAF compares `source[start:start+duration]` against the whole short sample,
  whose timestamps restart at 0 because of input-side `-ss`.
- No two-pass rate control in V2 (minimal overhead). Capped CRF/QMAX style
  per-title optimisation is left as a future D-ID.
