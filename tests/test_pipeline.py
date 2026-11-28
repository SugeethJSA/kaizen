import json
import os
from pathlib import Path

from kaizen import encode, quality
from kaizen.__main__ import main
from kaizen.config import Config
from kaizen.pipeline import process, run


def test_measure_vmaf_seeks_source_only(monkeypatch, tmp_path):
    captured = {}

    class Result:
        returncode = 0

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        Path(kwargs["cwd"], "vmaf.json").write_text(
            json.dumps({"pooled_metrics": {"vmaf": {"mean": 95.0}}}), encoding="utf-8")
        return Result()

    monkeypatch.setattr(quality.subprocess, "run", fake_run)
    score = quality.measure_vmaf(Config(), "src.mp4", "sample.mp4", 26.0, 8.0)
    assert score == 95.0
    assert captured["cmd"].count("-ss") == 1  # only the source is shifted


def test_improve_quality_direction():
    c = Config(gpu_encoder="hevc_videotoolbox")
    assert encode.improve_quality("gpu", c, 28) == 30   # q:v higher is better
    assert encode.improve_quality("cpu", c, 28) == 26   # CRF lower is better
    c2 = Config(gpu_encoder="hevc_nvenc")
    assert encode.improve_quality("gpu", c2, 28) == 26  # CQ lower is better


def test_select_gpu_encoder(monkeypatch):
    monkeypatch.setattr(encode, "encoder_usable", lambda *a: True)
    monkeypatch.setattr(encode, "available_encoders", lambda ffmpeg: {"hevc_nvenc"})
    assert encode.select_gpu_encoder("ffmpeg", "auto") == "hevc_nvenc"
    assert encode.select_gpu_encoder("ffmpeg", "hevc_qsv") is None


def test_process_dry_run_has_no_side_effects(tmp_path):
    src = tmp_path / "a.mp4"
    src.write_bytes(b"x")
    cfg = Config(inputs=[str(src)], lanes=["cpu"], dry_run=True,
                 output_dir=str(tmp_path / "out"), manifest=str(tmp_path / "m.jsonl"),
                 target_vmaf=93, sample_seconds=8)
    entry = process(cfg, str(src), "cpu", "k|cpu")
    assert entry["dry_run"] is True
    assert "libx265" in entry["command"]
    assert not (tmp_path / "out").exists()
    assert not (tmp_path / "m.jsonl").exists()


def test_run_dry_run_creates_no_artifacts(tmp_path):
    src = tmp_path / "a.mp4"
    src.write_bytes(b"x")
    cfg = Config(inputs=[str(tmp_path)], lanes=["cpu"], dry_run=True,
                 output_dir=str(tmp_path / "out"), manifest=str(tmp_path / "m.jsonl"))
    results = run(cfg)
    assert len(results) == 1 and results[0]["dry_run"]
    assert not (tmp_path / "out").exists()


def test_resume_skips_completed_tasks(tmp_path):
    src = tmp_path / "a.mp4"
    src.write_bytes(b"x")
    mpath = tmp_path / "m.jsonl"
    key = os.path.normcase(os.path.abspath(str(src))) + "|cpu"
    from kaizen import manifest
    manifest.append(mpath, {"key": key, "returncode": 0})
    cfg = Config(inputs=[str(tmp_path)], lanes=["cpu"], resume=True,
                 manifest=str(mpath), output_dir=str(tmp_path / "out"))
    assert run(cfg) == []


def test_gpu_fallback_keeps_cpu(monkeypatch, tmp_path):
    from kaizen import pipeline
    src = tmp_path / "a.mp4"
    src.write_bytes(b"x")
    monkeypatch.setattr(pipeline, "select_gpu_encoder", lambda *a: None)
    cfg = Config(inputs=[str(tmp_path)], lanes=["cpu", "gpu"], dry_run=True,
                 output_dir=str(tmp_path / "out"), manifest=str(tmp_path / "m.jsonl"))
    results = pipeline.run(cfg)
    assert len(results) == 1 and results[0]["lane"] == "cpu"


def test_exception_is_appended_to_ledger(monkeypatch, tmp_path):
    from kaizen import manifest, pipeline
    src = tmp_path / "a.mp4"
    src.write_bytes(b"x")

    def boom(*args, **kwargs):
        raise RuntimeError("encode exploded")

    monkeypatch.setattr(pipeline, "process", boom)
    cfg = Config(inputs=[str(tmp_path)], lanes=["cpu"],
                 manifest=str(tmp_path / "m.jsonl"), output_dir=str(tmp_path / "out"))
    results = pipeline.run(cfg)
    assert results[0]["returncode"] == -1
    assert any(r.get("returncode") == -1 for r in manifest.rows(cfg.manifest))


def test_adjustment_cap_and_stale_vmaf_guard(monkeypatch, tmp_path):
    from kaizen import pipeline
    src = tmp_path / "a.mp4"
    src.write_bytes(b"x")
    monkeypatch.setattr(pipeline, "probe", lambda *a: {"duration": 10.0, "hdr": False})
    scores = iter([50.0, None])
    monkeypatch.setattr(pipeline, "sample_score", lambda *a: next(scores, 50.0))
    recorded = {}
    monkeypatch.setattr(pipeline, "build_args",
                        lambda s, d, lane, cfg, q, info=None: (recorded.update(q=q) or ["ffmpeg", s, d]))
    monkeypatch.setattr(pipeline, "run_encode",
                        lambda args, log_path=None: {"returncode": 0, "seconds": 0.1, "stderr": ""})
    monkeypatch.setattr(pipeline.manifest, "append", lambda p, e: recorded.update(entry=e))
    cfg = Config(inputs=[str(src)], lanes=["cpu"], target_vmaf=90,
                 sample_seconds=2, max_adjustments=2,
                 manifest=str(tmp_path / "m.jsonl"), output_dir=str(tmp_path / "out"))
    entry = pipeline.process(cfg, str(src), "cpu", "k|cpu")
    assert entry["adjustments"] == 1          # stopped at max after first step
    assert recorded["q"] == cfg.cpu_crf - 2   # one quality step taken
    assert entry["vmaf"] is None              # no measurement at final quality


def test_cli_main_dry_run(tmp_path):
    src = tmp_path / "a.mp4"
    src.write_bytes(b"x")
    rc = main([str(src), "--dry-run", "--lane", "cpu",
               "--manifest", str(tmp_path / "m.jsonl"),
               "--output", str(tmp_path / "out")])
    assert rc == 0
    assert not (tmp_path / "out").exists()

def test_shared_queue_encodes_each_input_once(monkeypatch, tmp_path):
    from kaizen import pipeline
    import threading
    sources = []
    for i in range(6):
        src = tmp_path / f'{i}.mp4'
        src.write_bytes(b'x')
        sources.append(str(src))
    barrier = threading.Barrier(2)
    first = set()
    lock = threading.Lock()
    def fake_process(cfg, source, lane, key):
        with lock:
            initial = lane not in first
            first.add(lane)
        if initial:
            barrier.wait(timeout=5)
        return {'input': source, 'lane': lane, 'key': key, 'returncode': 0}
    monkeypatch.setattr(pipeline, 'select_gpu_encoder', lambda *a: 'hevc_nvenc')
    monkeypatch.setattr(pipeline, 'process', fake_process)
    cfg = Config(inputs=sources + [sources[0]], manifest=str(tmp_path / 'm.jsonl'))
    results = pipeline.run(cfg)
    assert len(results) == len(sources)
    assert {r['input'] for r in results} == set(sources)
    assert {r['lane'] for r in results} == {'cpu', 'gpu'}


def test_resume_across_lanes(monkeypatch, tmp_path):
    from kaizen import pipeline, manifest
    src = tmp_path / 'a.mp4'
    src.write_bytes(b'x')
    ledger = tmp_path / 'm.jsonl'
    manifest.append(ledger, {'key': os.path.normcase(os.path.abspath(src)) + '|gpu', 'returncode': 0})
    assert pipeline.run(Config(inputs=[str(src)], lanes=['cpu'], manifest=str(ledger))) == []


def test_gpu_selection_checks_actual_device(monkeypatch):
    monkeypatch.setattr(encode, 'available_encoders', lambda _: {'hevc_nvenc', 'hevc_qsv'})
    monkeypatch.setattr(encode, 'encoder_usable', lambda _, encoder: encoder == 'hevc_qsv')
    assert encode.select_gpu_encoder('ffmpeg', 'auto') == 'hevc_qsv'
    assert encode.select_gpu_encoder('ffmpeg', 'hevc_nvenc') is None


def test_advanced_compression_is_encoder_scoped():
    cfg = Config(cpu_bframes=8, cpu_lookahead=40, cpu_aq_mode=3,
                 gpu_bframes=3, gpu_lookahead=24, nvenc_spatial_aq='on',
                 qsv_adaptive_b='on', gpu_encoder='hevc_qsv')
    cpu = encode.build_args('in.mp4', 'out.mp4', 'cpu', cfg, 28)
    assert 'bframes=8:rc-lookahead=40:aq-mode=3' in cpu
    gpu = encode.build_args('in.mp4', 'out.mp4', 'gpu', cfg, 28)
    assert '-adaptive_b' in gpu
    assert '-spatial-aq' not in gpu and '-rc-lookahead' not in gpu
    nvenc = encode.build_args('in.mp4', 'out.mp4', 'gpu', cfg.overrides(gpu_encoder='hevc_nvenc'), 28)
    assert '-spatial-aq' in nvenc and '-rc-lookahead' in nvenc
    assert '-adaptive_b' not in nvenc


def test_default_compression_and_audio_copy():
    args = encode.build_args('in.mp4', 'out.mp4', 'cpu', Config(), 28)
    assert '-x265-params' not in args and '-bf' not in args
    args = encode.build_args('in.mp4', 'out.mp4', 'cpu', Config(audio_mode='copy'), 28)
    assert args[args.index('-c:a') + 1] == 'copy'
    assert '-b:a' not in args
