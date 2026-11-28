# -*- coding: utf-8 -*-
"""CLI: python -m kaizen [inputs] --config config.json [overrides]."""
from __future__ import annotations

import argparse
import os
from pathlib import Path

from .config import Config
from .pipeline import run as run_pipeline


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="kaizen", description="Two-lane video optimisation pipeline")
    p.add_argument("--gui", action="store_true", help="open the GTK 4/libadwaita desktop app")
    p.add_argument("inputs", nargs="*", help="video files or directories")
    p.add_argument("--config", help="JSON config file (defaults to ./config.json when present)")
    p.add_argument("--output", help="output directory")
    p.add_argument("--manifest", help="JSONL evidence ledger path")
    p.add_argument("--lane", action="append", choices=["cpu", "gpu"], help="repeatable")
    p.add_argument("--cpu-crf", type=int)
    p.add_argument("--gpu-quality", type=int)
    p.add_argument("--gpu-encoder")
    p.add_argument("--target-vmaf", type=float)
    p.add_argument("--sample-seconds", type=float)
    p.add_argument("--max-adjustments", type=int)
    p.add_argument("--ffmpeg")
    p.add_argument("--ffprobe")
    p.add_argument("--dry-run", action="store_true", default=None)
    p.add_argument("--no-dry-run", dest="dry_run", action="store_false", help="override config dry_run=true")
    p.add_argument("--no-resume", dest="resume", action="store_false", default=None)
    p.add_argument("--write-config", help="write the effective config to this path and exit")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config_path = args.config or ("./config.json" if Path("config.json").is_file() else None)
    cfg = Config.from_json(config_path) if config_path else Config()
    if args.inputs:
        cfg = cfg.overrides(inputs=args.inputs)
    overrides = {
        "output_dir": args.output, "manifest": args.manifest, "lanes": args.lane,
        "cpu_crf": args.cpu_crf, "gpu_quality": args.gpu_quality,
        "gpu_encoder": args.gpu_encoder, "target_vmaf": args.target_vmaf,
        "sample_seconds": args.sample_seconds, "max_adjustments": args.max_adjustments,
        "ffmpeg": args.ffmpeg, "ffprobe": args.ffprobe,
        "dry_run": args.dry_run, "resume": args.resume,
    }
    cfg = cfg.overrides(**overrides)
    if args.write_config:
        cfg.to_json(args.write_config)
        print(f"[config] wrote {args.write_config}")
        return 0
    try:
        if args.gui:
            from .gui import launch
            return launch(cfg)
        run_pipeline(cfg)
    except (ValueError, FileNotFoundError, RuntimeError) as exc:
        print(f"[error] {exc}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
