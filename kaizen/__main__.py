# -*- coding: utf-8 -*-
"""CLI entry point.

    python -m kaizen [inputs] --config config.json [overrides]   # encoding (unchanged)
    python -m kaizen update [--check|--apply] [--json] [--include-prerelease] [--repo OWNER/REPO]
    python -m kaizen ffmpeg-options --section NAME --component NAME [--executable PATH]

The ``update`` command defaults to check-only; ``--apply`` downloads, verifies
and applies through kaizen.update_bridge. Output is honest: a launched Windows
installer, opened DMG or replaced AppImage is reported as restart-required,
never as a verified installation.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import update_bridge, updater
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


def _update_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="kaizen update", description="Check or apply a desktop release update")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="only check (the default)")
    mode.add_argument("--apply", action="store_true", help="download, verify and apply the update")
    p.add_argument("--json", action="store_true", help="emit one JSON object")
    p.add_argument("--include-prerelease", action="store_true", help="include preview releases")
    p.add_argument("--repo", default=updater.DEFAULT_REPO, help="GitHub OWNER/REPO")
    return p


def _ffmpeg_options_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="kaizen ffmpeg-options", description="Readable FFmpeg options")
    p.add_argument("--section")
    p.add_argument("--component")
    p.add_argument("--executable", default="ffmpeg")
    p.add_argument("--json", action="store_true", help="emit one JSON object")
    return p


def _print_update(payload: dict) -> None:
    print(f"[update] {payload.get('current_version')} -> {payload.get('latest_version')}")
    print(f"[update] available: {'yes' if payload.get('update_available') else 'no'}")
    if payload.get('reason'):
        print(f"[update] {payload['reason']}")
    if payload.get('error'):
        print(f"[update] error: {payload['error']}")
    if payload.get('downloaded'):
        print(f"[update] verified download: {payload['downloaded']}")
    apply_info = payload.get('apply')
    if apply_info:
        print(f"[update] apply: {apply_info['status']} — {apply_info['message']}")
    if payload.get('restart_instructions'):
        print(f"[update] restart: {payload['restart_instructions']}")
    if payload.get('cleanup', {}).get('failed'):
        print(f"[update] cleanup failures: {payload['cleanup']['failed']}")
    if payload.get('success'):
        print("[update] verified: yes")
    elif apply_info and apply_info.get('state') == updater.UpdateState.RESTART_REQUIRED:
        print("[update] verified: no; restart required before the new version is verified")
    elif apply_info:
        print("[update] update could not be applied")
    elif payload.get('error'):
        print("[update] update could not be applied")
    else:
        print("[update] no installation was attempted")


def _run_update(args) -> int:
    payload = update_bridge.perform_update(
        check_only=bool(args.check) or not args.apply,
        repo=args.repo,
        include_prerelease=args.include_prerelease,
    )
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_update(payload)
    return 0 if not payload.get('error') else 1


def _run_ffmpeg_options(args) -> int:
    payload = update_bridge.ffmpeg_options_payload(
        args.section, args.component, args.executable)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif payload.get('error'):
        print(f"[ffmpeg-options] error: {payload['error']}")
    else:
        print(payload['summary'] or payload['text'])
    return 0 if not payload.get('error') else 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == 'update':
        return _run_update(_update_parser().parse_args(argv[1:]))
    if argv and argv[0] == 'ffmpeg-options':
        return _run_ffmpeg_options(_ffmpeg_options_parser().parse_args(argv[1:]))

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
