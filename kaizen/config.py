# -*- coding: utf-8 -*-
"""Configuration for Kaizen V2. Stdlib only."""
from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

VALID_LANES = {"cpu", "gpu"}


@dataclass
class Config:
    inputs: list[str] = field(default_factory=list)
    output_dir: str = "encoded"
    manifest: str = "kaizen_manifest.jsonl"
    lanes: list[str] = field(default_factory=lambda: ["cpu", "gpu"])

    cpu_encoder: str = "libx265"
    cpu_preset: str = "medium"
    cpu_crf: int = 28          # FFmpeg x265 default; scales differently from x264 CRF 23
    gpu_encoder: str = "auto"  # auto | hevc_nvenc | hevc_qsv | hevc_videotoolbox
    gpu_preset: str = "auto"   # auto uses a per-encoder default
    gpu_quality: int = 28      # CQ / global_quality; VideoToolbox is mapped (see encode.py)
    audio_bitrate: str = "128k"

    cpu_bframes: int = -1      # -1 leaves encoder defaults untouched
    cpu_lookahead: int = -1
    cpu_aq_mode: int = -1
    cpu_aq_strength: float = -1.0
    cpu_tune: str = "none"
    cpu_x265_params: str = ""   # expert colon-separated x265 parameters
    gpu_bframes: int = -1
    gpu_lookahead: int = -1     # NVENC rc-lookahead only
    nvenc_spatial_aq: str = "auto"
    nvenc_temporal_aq: str = "auto"
    nvenc_aq_strength: int = 8
    nvenc_multipass: str = "disabled"
    nvenc_b_ref_mode: str = "auto"
    qsv_adaptive_i: str = "auto"
    qsv_adaptive_b: str = "auto"
    qsv_rdo: str = "auto"
    gop_size: int = -1
    audio_mode: str = "aac"

    sample_seconds: float = 8.0   # 0 disables sampling/verification
    target_vmaf: float = 93.0     # 0 disables target loop
    max_adjustments: int = 2      # at most this many quality steps per task

    dry_run: bool = False
    resume: bool = True
    ffmpeg: str = "ffmpeg"
    ffprobe: str = "ffprobe"

    def __post_init__(self) -> None:
        for name in ('dry_run','resume'):
            if type(getattr(self,name)) is not bool: raise ValueError(f'{name} must be true or false')
        if not self.ffmpeg or not self.ffprobe: raise ValueError('FFmpeg and FFprobe executable paths cannot be empty')
        integer_fields=('cpu_crf','gpu_quality','max_adjustments','cpu_bframes','gpu_bframes',
                        'cpu_lookahead','gpu_lookahead','cpu_aq_mode','nvenc_aq_strength','gop_size')
        for name in integer_fields:
            if type(getattr(self,name)) is not int: raise ValueError(f'{name} must be a whole number')
        for name in ('sample_seconds','target_vmaf','cpu_aq_strength'):
            value=getattr(self,name)
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):
                raise ValueError(f'{name} must be a finite number')
        if not isinstance(self.lanes,list) or not isinstance(self.inputs,list):
            raise ValueError('inputs and lanes must be lists')
        if not all(isinstance(item,str) for item in self.inputs+self.lanes):
            raise ValueError('inputs and lanes must contain strings')
        for name in ('output_dir','manifest','ffmpeg','ffprobe','cpu_encoder','cpu_preset','gpu_encoder','gpu_preset',
                     'audio_bitrate','cpu_tune','cpu_x265_params','audio_mode','nvenc_multipass','nvenc_b_ref_mode',
                     'nvenc_spatial_aq','nvenc_temporal_aq','qsv_adaptive_i','qsv_adaptive_b','qsv_rdo'):
            value=getattr(self,name)
            if not isinstance(value,str) or '\0' in value: raise ValueError(f'{name} must be text without null characters')
        if self.cpu_encoder!='libx265': raise ValueError('Guided CPU encoding supports libx265; use the workbench for other codecs')
        if not re.fullmatch(r'[1-9][0-9]*[kKmM]?',self.audio_bitrate): raise ValueError('Invalid audio bitrate')
        presets={'auto':{'auto'},'hevc_nvenc':{'auto',*[f'p{i}' for i in range(1,8)]},
                 'hevc_qsv':{'auto','veryfast','faster','fast','medium','slow','slower','veryslow'},
                 'hevc_videotoolbox':{'auto','default'}}
        if self.gpu_encoder in presets and self.gpu_preset not in presets[self.gpu_encoder]:
            raise ValueError('GPU preset does not match the selected encoder; choose an encoder explicitly to customize its preset')
        for name, low, high in (("cpu_bframes", -1, 16), ("gpu_bframes", -1, 16),
                                ("cpu_lookahead", -1, 250), ("gpu_lookahead", -1, 250),
                                ("cpu_aq_mode", -1, 4), ("cpu_aq_strength", -1, 3),
                                ("nvenc_aq_strength", 1, 15), ("gop_size", -1, 10000)):
            if not low <= getattr(self, name) <= high:
                raise ValueError(f"{name} must be between {low} and {high}")
        for name in ('nvenc_spatial_aq', 'nvenc_temporal_aq', 'qsv_adaptive_i', 'qsv_adaptive_b', 'qsv_rdo'):
            if getattr(self, name) not in ('auto', 'on', 'off'):
                raise ValueError(f"invalid {name}")
        if self.cpu_tune not in ('none', 'grain', 'animation', 'fastdecode', 'zerolatency', 'psnr', 'ssim'):
            raise ValueError('invalid CPU tune')
        if self.audio_mode not in ('aac', 'copy', 'none'):
            raise ValueError('invalid audio mode')
        if self.nvenc_multipass not in ('disabled', 'qres', 'fullres') or self.nvenc_b_ref_mode not in ('auto', 'disabled', 'each', 'middle'):
            raise ValueError('invalid NVENC mode')
        if not self.lanes:
            raise ValueError("lanes must not be empty")
        if len(set(self.lanes)) != len(self.lanes):
            raise ValueError("lanes must not contain duplicates")
        if self.cpu_preset not in ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow", "placebo"):
            raise ValueError("invalid CPU preset")
        if self.gpu_encoder not in ("auto", "hevc_nvenc", "hevc_qsv", "hevc_videotoolbox"):
            raise ValueError("invalid GPU encoder")
        if not self.output_dir.strip() or not self.manifest.strip():
            raise ValueError("output and manifest paths cannot be empty")
        bad = set(self.lanes) - VALID_LANES
        if bad:
            raise ValueError(f"unknown lane(s): {sorted(bad)}")
        if not 0 <= self.cpu_crf <= 51:
            raise ValueError("cpu_crf must be in [0, 51]")
        if not 0 <= self.gpu_quality <= 51:
            raise ValueError("gpu_quality must be in [0, 51] (VideoToolbox maps this to q:v)")
        if self.sample_seconds < 0:
            raise ValueError("sample_seconds must be >= 0")
        if not 0 <= self.target_vmaf <= 100:
            raise ValueError("target_vmaf must be in [0, 100]")
        if self.max_adjustments < 0:
            raise ValueError("max_adjustments must be >= 0")

    @classmethod
    def from_json(cls, path: str | Path) -> "Config":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ValueError(f"unknown config key(s): {unknown}")
        return cls(**data)

    def to_json(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")

    def overrides(self, **kwargs) -> "Config":
        current = asdict(self)
        for key, value in kwargs.items():
            if value is None:
                continue
            if key not in current:
                raise ValueError(f"unknown override: {key}")
            current[key] = value
        return Config(**current)
