# -*- coding: utf-8 -*-
"""Single canonical verifier. Only the orchestrator runs this. No subagent builds."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "verify.log"
EXIT = ROOT / "verify.exit"
lines: list[str] = []
checks: list[tuple[str, int]] = []


def report(title: str, rc: int, detail: str) -> None:
    line = f"[{'PASS' if rc == 0 else 'FAIL'}] {title} (rc={rc})"
    checks.append((title, rc))
    lines.append(line)
    if detail.strip():
        lines.append(detail.strip()[:6000])
    print(line)


def run(cmd: list[str], cwd: Path | None = None, env: dict | None = None) -> tuple[int, str]:
    p = subprocess.run(cmd, cwd=str(cwd or ROOT), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    return p.returncode, (p.stdout or "") + "\n--- stderr ---\n" + (p.stderr or "")


def write_cfg(tmp: Path, name: str, src: Path, **extra) -> Path:
    cfg = {"inputs": [str(src)], "output_dir": str(tmp / (name + "_out")),
           "manifest": str(tmp / (name + ".jsonl")), "lanes": ["cpu"],
           "target_vmaf": 0, "sample_seconds": 0}
    cfg.update(extra)
    path = tmp / (name + ".json")
    path.write_text(json.dumps(cfg), encoding="utf-8")
    return path


def main() -> int:
    lines.append(f"Kaizen verifier - {ROOT}")
    rc, out = run([sys.executable, "-m", "compileall", "-q", "kaizen", "tests"])
    report("compileall", rc, out)

    rc, out = run([sys.executable, str(ROOT / "tools" / "release" / "make_icons.py"), "--check"])
    report("icon assets reproducible from SVG", rc, out)

    rc, out = run([sys.executable, "-m", "pytest", "-q"])
    report("pytest", rc, out)

    with tempfile.TemporaryDirectory(prefix="kaizen_verify_") as td:
        tmp = Path(td)
        src = tmp / "src.mp4"
        rc, out = run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                       "testsrc2=size=320x180:rate=25:duration=2",
                       "-c:v", "libx264", "-pix_fmt", "yuv420p", str(src)])
        report("synthetic source", rc, out)

        env = dict(os.environ, PYTHONPATH=str(ROOT))

        # Baseline CPU encode + ffprobe evidence with checked return code.
        cfg = write_cfg(tmp, "base", src)
        rc, out = run([sys.executable, "-m", "kaizen", "--config", str(cfg)], env=env)
        report("pipeline smoke (cpu)", rc, out)
        produced = next((tmp / "base_out/CPU").glob("*.mp4"), tmp / "missing.mp4")
        prc, probe_out = run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                              "-show_entries", "stream=codec_name",
                              "-of", "default=nw=1:nk=1", str(produced)])
        report("output is HEVC (probe rc checked)",
               0 if prc == 0 and "hevc" in probe_out.lower() else 1, probe_out)

        # VMAF path must produce a real measurement, not None.
        cfg = write_cfg(tmp, "vmaf", src, target_vmaf=80, sample_seconds=0.5,
                        max_adjustments=1)
        rc, out = run([sys.executable, "-m", "kaizen", "--config", str(cfg)], env=env)
        report("VMAF-enabled encode", rc, out)
        rows = [json.loads(l) for l in (tmp / "vmaf.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        vmaf_ok = bool(rows) and rows[0].get("vmaf") is not None
        report("VMAF value recorded in manifest", 0 if vmaf_ok else 1,
               json.dumps(rows[0], indent=2)[:1500] if rows else "no rows")

        # Resume: a second identical run must skip the completed task.
        rc, out = run([sys.executable, "-m", "kaizen", "--config", str(cfg)], env=env)
        report("resume skips completed", 0 if rc == 0 and "[skip]" in out else 1, out)

        # Dry run: zero side effects, and both lanes printed.
        cfg = write_cfg(tmp, "dry", src, lanes=["cpu", "gpu"],
                        gpu_encoder="hevc_nvenc" if "hevc_nvenc" in
                        run(["ffmpeg", "-hide_banner", "-encoders"])[1] else "auto")
        rc, out = run([sys.executable, "-m", "kaizen", "--config", str(cfg), "--dry-run"], env=env)
        no_artifacts = not (tmp / "dry_out").exists() and not (tmp / "dry.jsonl").exists()
        report("dry-run has no side effects", 0 if rc == 0 and no_artifacts else 1, out)

    final = 0 if all(rc == 0 for _, rc in checks) else 1
    LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")
    EXIT.write_text(str(final) + "\n", encoding="utf-8")
    print(f"verifier exit={final}; log={LOG}")
    return final


if __name__ == "__main__":
    raise SystemExit(main())
