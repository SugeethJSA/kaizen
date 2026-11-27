# -*- coding: utf-8 -*-
"""Two-lane scheduler: one CPU job and one GPU job at a time."""
from __future__ import annotations

import os
import queue
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import manifest
from .encode import build_args, improve_quality, run_encode, select_gpu_encoder
from .probe import expand_inputs, probe
from .quality import sample_score


def safe_name(path: str) -> str:
    name = re.sub(r'[<>:"|?*\r\n\t]', "_", os.path.splitext(os.path.basename(path))[0])
    return name.strip().rstrip(" .") or "video"


def destination(cfg, source: str, lane: str) -> str:
    folder = "CPU" if lane == "cpu" else "GPU"
    return os.path.join(cfg.output_dir, folder, f"{safe_name(source)} ({lane}).mp4")


def process(cfg, source: str, lane: str, key: str) -> dict:
    out = destination(cfg, source, lane)
    quality = cfg.cpu_crf if lane == "cpu" else cfg.gpu_quality

    # Dry run must have zero side effects: no probe, no sampling, no FFmpeg.
    if cfg.dry_run:
        args = build_args(source, out, lane, cfg, quality, None)
        return {"key": key, "input": source, "lane": lane, "dry_run": True,
                "command": " ".join(args), "returncode": 0}

    info = probe(source, cfg.ffprobe)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    vmaf = None
    measured_quality = None
    adjustments = 0

    if cfg.target_vmaf > 0 and cfg.sample_seconds > 0 and info["duration"] > cfg.sample_seconds + 1:
        score = sample_score(cfg, source, lane, quality, info)
        while score is not None:
            vmaf = round(score, 3)
            measured_quality = quality
            if score >= cfg.target_vmaf or adjustments >= cfg.max_adjustments:
                break
            quality = improve_quality(lane, cfg, quality)
            adjustments += 1
            score = sample_score(cfg, source, lane, quality, info)
        # A failed re-measure must not attach an earlier quality's VMAF to the
        # final encode. An unmeasured result is recorded honestly as null.
        if measured_quality != quality:
            vmaf = None

    args = build_args(source, out, lane, cfg, quality, info)
    result = run_encode(args, log_path=out + ".ffmpeg.log")
    size_in = os.path.getsize(source) if os.path.isfile(source) else 0
    size_out = os.path.getsize(out) if os.path.isfile(out) else 0
    entry = {
        "key": key,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "input": source, "lane": lane, "output": out,
        "quality": quality, "adjustments": adjustments,
        "vmaf": vmaf, "target_vmaf": cfg.target_vmaf,
        "bytes_in": size_in, "bytes_out": size_out,
        "size_ratio": round(size_out / size_in, 4) if size_in else None,
        "seconds": result["seconds"], "returncode": result["returncode"],
        "stderr": result["stderr"],
    }
    manifest.append(cfg.manifest, entry)
    return entry


def run(cfg) -> list[dict]:
    sources = expand_inputs(cfg.inputs)
    if not sources:
        raise ValueError("no video inputs found")

    lanes = list(cfg.lanes)
    gpu_encoder = None
    if "gpu" in lanes:
        gpu_encoder = select_gpu_encoder(cfg.ffmpeg, cfg.gpu_encoder)
        if gpu_encoder is None:
            print("[warn] no usable GPU HEVC encoder; continuing with CPU lane only")
            lanes = [l for l in lanes if l != "gpu"] or ["cpu"]
            cfg = cfg.overrides(lanes=lanes)
        else:
            cfg = cfg.overrides(gpu_encoder=gpu_encoder)

    done = manifest.done_keys(cfg.manifest) if cfg.resume and not cfg.dry_run else set()
    queues = {lane: queue.Queue() for lane in lanes}
    queued = 0
    for src in sources:
        for lane in lanes:
            key = f"{os.path.normcase(os.path.abspath(src))}|{lane}"
            if key in done:
                print(f"[skip] {os.path.basename(src)} [{lane}] already in manifest")
                continue
            queues[lane].put((src, lane, key))
            queued += 1
    print(f"[plan] {len(sources)} input(s), {queued} task(s), lanes={lanes}, gpu={gpu_encoder}")

    results: list[dict] = []
    lock = threading.Lock()

    def worker(lane: str) -> None:
        while True:
            try:
                src, task_lane, key = queues[lane].get_nowait()
            except queue.Empty:
                return
            try:
                entry = process(cfg, src, task_lane, key)
            except Exception as exc:  # keep the queue moving; record honestly
                entry = {"key": key, "input": src, "lane": task_lane,
                         "returncode": -1, "error": str(exc)[:500]}
                if not cfg.dry_run:
                    manifest.append(cfg.manifest, entry)
            with lock:
                results.append(entry)
                if entry.get("dry_run"):
                    print(f"[dry] {task_lane}: {entry['command']}")
                else:
                    print(f"[done] {task_lane}: {os.path.basename(src)} "
                          f"rc={entry.get('returncode')} "
                          f"vmaf={entry.get('vmaf')} ratio={entry.get('size_ratio')}")

    threads = [threading.Thread(target=worker, args=(lane,), name=f"kaizen-{lane}")
               for lane in lanes]
    t0 = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    print(f"[summary] {len(results)} task(s) in {time.perf_counter() - t0:.1f}s")
    return results
