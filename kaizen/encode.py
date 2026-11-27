# -*- coding: utf-8 -*-
"""FFmpeg command construction and process execution."""
from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path

GPU_ENCODERS = ("hevc_nvenc", "hevc_qsv", "hevc_videotoolbox")
GPU_DEFAULTS = {
    "hevc_nvenc": {"preset": "p5", "quality": 28},
    "hevc_qsv": {"preset": "medium", "quality": 28},
    "hevc_videotoolbox": {"preset": "default", "quality": 65},
}


def available_encoders(ffmpeg: str = "ffmpeg") -> set[str]:
    p = subprocess.run([ffmpeg, "-hide_banner", "-encoders"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return set(re.findall(r"\b(hevc_\w+|libx265)\b", p.stdout))


def select_gpu_encoder(ffmpeg: str, preferred: str) -> str | None:
    encoders = available_encoders(ffmpeg)
    if preferred != "auto":
        return preferred if preferred in encoders else None
    for candidate in GPU_ENCODERS:
        if candidate in encoders:
            return candidate
    return None


def video_args(lane: str, cfg, quality: int, info: dict | None = None) -> list[str]:
    """Quality is in config units (CRF for CPU, CQ/global_quality for GPU)."""
    if lane == "cpu":
        return ["-c:v", cfg.cpu_encoder, "-preset", cfg.cpu_preset,
                "-crf", str(quality)]
    encoder = cfg.gpu_encoder
    if encoder in (None, "", "auto"):
        raise ValueError("GPU encoder not selected; call select_gpu_encoder() first")
    preset = cfg.gpu_preset
    if preset in (None, "", "auto"):
        preset = GPU_DEFAULTS.get(encoder, {}).get("preset", "medium")
    if encoder == "hevc_nvenc":
        # NVENC has no CRF: constant-quality mode needs CQ with zero bitrate target.
        return ["-c:v", encoder, "-preset", preset, "-rc", "vbr",
                "-cq", str(quality), "-b:v", "0"]
    if encoder == "hevc_qsv":
        return ["-c:v", encoder, "-preset", preset,
                "-global_quality", str(quality)]
    if encoder == "hevc_videotoolbox":
        # ASSUMPTION: config gpu_quality 0-100 maps to VideoToolbox -q:v.
        # Scale the shared 28 so the default lands near the documented ~65.
        q = max(1, min(100, round(quality * 2.3)))
        return ["-c:v", encoder, "-q:v", str(q), "-allow_sw", "1"]
    raise ValueError(f"unsupported GPU encoder: {encoder}")


def improve_quality(lane: str, cfg, quality: int, step: int = 2) -> int:
    """Move one quality step in the direction that raises fidelity.

    CRF / CQ / global_quality: lower is better. VideoToolbox q:v: higher is
    better. The latter direction is an explicit assumption, not a measurement.
    """
    if lane == "gpu" and cfg.gpu_encoder == "hevc_videotoolbox":
        return min(100, quality + step)
    return max(0, quality - step)


def build_args(src: str, dst: str, lane: str, cfg, quality: int,
               info: dict | None = None, segment: tuple[float, float] | None = None) -> list[str]:
    args: list[str] = [cfg.ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
    if segment:
        start, duration = segment
        args += ["-ss", f"{start:.3f}", "-t", f"{duration:.3f}"]
    args += ["-i", src]
    # Primary video, optional first audio, optional subtitles. Attached pictures
    # are deliberately not mapped (V1's thumbnail heuristics are a separate path).
    args += ["-map", "0:v:0", "-map", "0:a:0?", "-map", "0:s?"]
    args += video_args(lane, cfg, quality, info)
    hdr = bool(info and info.get("hdr"))
    pix_fmt = ("yuv420p10le" if hdr else "yuv420p") if lane == "cpu" else "yuv420p"
    args += ["-pix_fmt", pix_fmt, "-tag:v", "hvc1",
             "-c:a", "aac", "-b:a", cfg.audio_bitrate, "-c:s", "copy", dst]
    return args


def run_encode(args: list[str], log_path: str | Path | None = None) -> dict:
    t0 = time.perf_counter()
    p = subprocess.run(args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    seconds = round(time.perf_counter() - t0, 3)
    stderr = (p.stderr or "").strip()
    if log_path:
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        Path(log_path).write_text(stderr + "\n", encoding="utf-8")
    return {"returncode": p.returncode, "seconds": seconds, "stderr": stderr[-2000:]}
