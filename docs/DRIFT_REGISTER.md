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

## Gate log

- `tools/verify.py` writes `verify.log` and `verify.exit` at the repo root.
- Critic verdict appended here after each verified wave.

**Critic (2026-11-27): PASS.** All prior BLOCKER/MAJOR findings fixed and
corroborated by `verify.log` (16 tests; measured VMAF 96.416; resume skip;
dry-run no artifacts; checked ffprobe rc). Remaining minors cleared before
commit: stale VMAF/quality pairing guarded, full SHA-256 hashes recorded,
stale wording corrected, and tests added for GPU fallback, adjustment cap and
exception-to-ledger.
