import json
import os
from pathlib import Path

import pytest

from kaizen.config import Config
from kaizen.encode import build_args, video_args
from kaizen.manifest import append, done_keys, rows
from kaizen.probe import expand_inputs
from kaizen.quality import parse_vmaf_log


def test_config_defaults_and_validation():
    c = Config()
    assert c.lanes == ["cpu", "gpu"]
    assert c.cpu_crf == 28 and c.target_vmaf == 93.0
    with pytest.raises(ValueError):
        Config(lanes=["gpu", "bad"])
    with pytest.raises(ValueError):
        Config(cpu_crf=99)


def test_config_json_roundtrip(tmp_path):
    c = Config(inputs=["a.mp4"], lanes=["cpu"], target_vmaf=0)
    path = tmp_path / "config.json"
    c.to_json(path)
    assert Config.from_json(path) == c


def test_config_overrides_does_not_mutate():
    c = Config()
    d = c.overrides(cpu_crf=20)
    assert c.cpu_crf == 28 and d.cpu_crf == 20


def test_cpu_args_are_hevc_and_tagged():
    c = Config(lanes=["cpu"])
    args = build_args("in.mp4", "out.mp4", "cpu", c, 28)
    joined = " ".join(args)
    assert "libx265" in joined and "-crf 28" in joined and "hvc1" in joined
    assert "0:v:0" in joined and "aac" in joined


def test_gpu_args_per_encoder():
    c = Config(gpu_encoder="hevc_nvenc", gpu_preset="auto", gpu_quality=30)
    assert "-cq" in video_args("gpu", c, 30)
    c2 = Config(gpu_encoder="hevc_qsv", gpu_preset="auto")
    assert "-global_quality" in video_args("gpu", c2, 28)
    c3 = Config(gpu_encoder="hevc_videotoolbox", gpu_preset="auto")
    assert "-q:v" in video_args("gpu", c3, 28)


def test_videotoolbox_quality_mapping_is_labeled():
    c = Config(gpu_encoder="hevc_videotoolbox", gpu_preset="auto")
    args = video_args("gpu", c, 28)
    assert "-q:v" in args and args[args.index("-q:v") + 1] == "64"


def test_parse_vmaf_log(tmp_path):
    p = tmp_path / "vmaf.json"
    p.write_text(json.dumps({"pooled_metrics": {"vmaf": {"mean": 94.25}}}))
    assert parse_vmaf_log(p) == pytest.approx(94.25)
    assert parse_vmaf_log(tmp_path / "missing.json") is None


def test_manifest_ledger(tmp_path):
    path = tmp_path / "m.jsonl"
    append(path, {"key": "a|cpu", "returncode": 0, "vmaf": 95})
    append(path, {"key": "a|gpu", "returncode": 1})
    assert len(rows(path)) == 2
    assert done_keys(path) == {"a|cpu"}


def test_expand_inputs_filters_and_dedupes(tmp_path):
    (tmp_path / "a.mp4").write_bytes(b"x")
    (tmp_path / "b.txt").write_bytes(b"x")
    (tmp_path / "c.mkv").write_bytes(b"x")
    found = expand_inputs([str(tmp_path)])
    assert [os.path.basename(p) for p in found] == ["a.mp4", "c.mkv"]
