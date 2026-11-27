# -*- coding: utf-8 -*-
"""ffprobe helpers and input expansion."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

VIDEO_EXTENSIONS = {
    ".mp4", ".m4v", ".mov", ".mkv", ".avi", ".webm", ".ts", ".mts",
    ".m2ts", ".wmv", ".flv", ".mpg", ".mpeg", ".3gp", ".hevc", ".h264",
}


def probe(path: str | Path, ffprobe: str = "ffprobe") -> dict:
    """Return a small, normalized description of the primary video stream."""
    cmd = [ffprobe, "-v", "error", "-print_format", "json",
           "-show_format", "-show_streams", str(path)]
    p = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {p.stderr.strip()[:300]}")
    data = json.loads(p.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    fmt = data.get("format", {})
    try:
        duration = float(fmt.get("duration") or video.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    transfer = str(video.get("color_transfer", ""))
    primaries = str(video.get("color_primaries", ""))
    # Require an HDR transfer characteristic AND BT.2020 primaries; BT.2020
    # alone is also used for SDR and must not trigger 10-bit output.
    t = transfer.lower()
    hdr = ("smpte2084" in t or "arib-std-b67" in t) and "bt2020" in primaries.lower()
    return {
        "path": str(path),
        "duration": duration,
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "pix_fmt": str(video.get("pix_fmt") or "unknown"),
        "codec": str(video.get("codec_name") or "unknown"),
        "hdr": hdr,
        "audio_streams": sum(1 for s in streams if s.get("codec_type") == "audio"),
        "subtitle_streams": sum(1 for s in streams if s.get("codec_type") == "subtitle"),
    }


def expand_inputs(paths: list[str], recursive: bool = True) -> list[str]:
    """Expand files/directories into a deterministic, de-duplicated list."""
    found: list[str] = []
    for raw in paths:
        p = Path(raw).expanduser()
        if p.is_file():
            if p.suffix.lower() in VIDEO_EXTENSIONS:
                found.append(str(p.resolve()))
        elif p.is_dir():
            walker = p.rglob("*") if recursive else p.glob("*")
            for child in walker:
                if child.is_file() and child.suffix.lower() in VIDEO_EXTENSIONS:
                    found.append(str(child.resolve()))
        else:
            raise FileNotFoundError(f"input not found: {raw}")
    return sorted(set(found))
