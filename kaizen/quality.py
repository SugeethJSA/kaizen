# -*- coding: utf-8 -*-
"""Sample-based VMAF evidence. No claim is recorded without a measurement."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .encode import build_args, run_encode


def parse_vmaf_log(path: str | Path) -> float | None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return float(data["pooled_metrics"]["vmaf"]["mean"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def measure_vmaf(cfg, source: str, encoded: str, start: float, duration: float) -> float | None:
    """Compare source[start:start+duration] against the WHOLE sample file.

    The sample was made with input-side -ss, so its timestamps restart at 0.
    Seeking into it again compared a shifted (often empty) window.
    """
    source = str(Path(source).resolve())
    encoded = str(Path(encoded).resolve())
    workdir = tempfile.mkdtemp(prefix="kaizen_vmaf_")
    try:
        log = "vmaf.json"
        filt = (f"[0:v][1:v]libvmaf=model=version=vmaf_v0.6.1:"
                f"log_fmt=json:log_path={log}")
        cmd = [cfg.ffmpeg, "-v", "error",
               "-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", source,
               "-t", f"{duration:.3f}", "-i", encoded,
               "-filter_complex", filt, "-f", "null", "-"]
        p = subprocess.run(cmd, cwd=workdir, capture_output=True,
                                         text=True, encoding="utf-8", errors="replace")
        if p.returncode != 0:
            return None
        return parse_vmaf_log(os.path.join(workdir, log))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def sample_score(cfg, source: str, lane: str, quality: int, info: dict) -> float | None:
    """Encode a short middle segment, measure VMAF, then discard the sample."""
    duration = min(cfg.sample_seconds, max(1.0, info.get("duration", 0) - 1))
    if duration <= 0:
        return None
    start = max(0.0, (info.get("duration", 0) - duration) / 2)
    workdir = tempfile.mkdtemp(prefix="kaizen_sample_")
    try:
        sample = os.path.join(workdir, "sample.mp4")
        args = build_args(source, sample, lane, cfg, quality, info,
                          segment=(start, duration))
        result = run_encode(args)
        if result["returncode"] != 0 or not os.path.isfile(sample):
            return None
        return measure_vmaf(cfg, source, sample, start, duration)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
