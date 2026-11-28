# -*- coding: utf-8 -*-
"""FFmpeg command construction and process execution."""
from __future__ import annotations

import os
import re
import subprocess
import time
import threading
from collections import deque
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


def encoder_usable(ffmpeg: str, encoder: str) -> bool:
    """Listing an encoder proves build support, not a working driver/device."""
    try:
        result = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=size=128x128:rate=1", "-frames:v", "1",
            "-c:v", encoder, "-f", "null", "-"], capture_output=True,
            timeout=20, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def select_gpu_encoder(ffmpeg: str, preferred: str) -> str | None:
    encoders = available_encoders(ffmpeg)
    candidates = GPU_ENCODERS if preferred == "auto" else (preferred,)
    for candidate in candidates:
        if candidate in encoders and encoder_usable(ffmpeg, candidate):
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


def compression_args(lane, cfg):
    args = []
    if cfg.gop_size >= 0:
        args += ['-g', str(cfg.gop_size)]
    if lane == 'cpu':
        params = []
        for name, flag in [('cpu_bframes','bframes'), ('cpu_lookahead','rc-lookahead'), ('cpu_aq_mode','aq-mode'), ('cpu_aq_strength','aq-strength')]:
            value = getattr(cfg, name)
            if value >= 0:
                params.append(f'{flag}={value}')
        if cfg.cpu_x265_params.strip():
            params.append(cfg.cpu_x265_params.strip())
        if params:
            args += ['-x265-params', ':'.join(params)]
        if cfg.cpu_tune != 'none':
            args += ['-tune', cfg.cpu_tune]
    elif cfg.gpu_encoder in ('hevc_qsv', 'hevc_nvenc'):
        if cfg.gpu_bframes >= 0:
            args += ['-bf', str(cfg.gpu_bframes)]
        switches = []
        if cfg.gpu_encoder == 'hevc_nvenc':
            if cfg.gpu_lookahead >= 0:
                args += ['-rc-lookahead', str(cfg.gpu_lookahead)]
            switches = [('nvenc_spatial_aq','spatial-aq'), ('nvenc_temporal_aq','temporal-aq')]
            if cfg.nvenc_spatial_aq == 'on':
                args += ['-aq-strength', str(cfg.nvenc_aq_strength)]
            if cfg.nvenc_multipass != 'disabled':
                args += ['-multipass', cfg.nvenc_multipass]
            if cfg.nvenc_b_ref_mode != 'auto':
                args += ['-b_ref_mode', cfg.nvenc_b_ref_mode]
        else:
            switches = [('qsv_adaptive_i','adaptive_i'), ('qsv_adaptive_b','adaptive_b'), ('qsv_rdo','rdo')]
        for name, flag in switches:
            value = getattr(cfg, name)
            if value != 'auto':
                args += ['-' + flag, '1' if value == 'on' else '0']
    return args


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
    args += compression_args(lane, cfg)
    hdr = bool(info and info.get("hdr"))
    pix_fmt = ("yuv420p10le" if hdr else "yuv420p") if lane == "cpu" else "yuv420p"
    args += ["-pix_fmt", pix_fmt, "-tag:v", "hvc1"]
    if cfg.audio_mode == 'none':
        args += ['-an']
    elif cfg.audio_mode == 'copy':
        args += ['-c:a', 'copy']
    else:
        args += ['-c:a', 'aac', '-b:a', cfg.audio_bitrate]
    args += ['-c:s', 'copy', dst]
    return args


runtime = threading.local()


def run_encode(args: list[str], log_path: str | Path | None = None) -> dict:
    """Drain both pipes independently; keep only a bounded diagnostic tail."""
    callback = getattr(runtime, "callback", None)
    command = [args[0], "-nostdin", "-progress", "pipe:1", "-stats_period", "0.5", *args[1:]]
    t0 = time.perf_counter()
    tail = deque(maxlen=100)
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, encoding="utf-8", errors="replace", creationflags=flags) as child:
        def errors():
            fh = None
            try:
                if log_path:
                    Path(log_path).parent.mkdir(parents=True, exist_ok=True)
                    fh = Path(log_path).open("w", encoding="utf-8")
                for line in child.stderr:
                    tail.append(line)
                    if fh:
                        fh.write(line)
                        fh.flush()
                    if callback:
                        callback({"type": "log", "text": line.rstrip()})
            finally:
                if fh:
                    fh.close()
        reader = threading.Thread(target=errors, name="ffmpeg-stderr")
        reader.start()
        try:
            if callback:
                callback({"type": "command", "text": subprocess.list2cmdline(command)})
            batch = {}
            for line in child.stdout:
                key, sep, value = line.strip().partition("=")
                if sep:
                    batch[key] = value
                if key == "progress":
                    if callback:
                        callback({"type": "progress", **batch, "elapsed": time.perf_counter() - t0})
                    batch = {}
            code = child.wait()
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
            reader.join()
    return {"returncode": code, "seconds": round(time.perf_counter() - t0, 3),
            "stderr": "".join(tail)[-2000:]}
