"""Regression tests for application boundaries and recovery behavior."""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
import pytest
from kaizen import encode, pipeline
from kaizen.config import Config

@pytest.mark.parametrize('kwargs', [dict(cpu_bframes=17), dict(gpu_bframes=-2),
    dict(cpu_aq_mode=5), dict(nvenc_spatial_aq='yes'), dict(audio_mode='bad')])
def test_invalid_compression_settings(kwargs):
    with pytest.raises(ValueError):
        Config(**kwargs)

def test_stop_prevents_next_assignment(monkeypatch, tmp_path):
    sources=[]
    for name in ('first.mp4','second.mp4'):
        path=tmp_path/name; path.write_bytes(b'x'); sources.append(str(path))
    stop=threading.Event()
    def process(cfg, source, lane, key):
        stop.set()
        return dict(input=source,lane=lane,key=key,returncode=0)
    monkeypatch.setattr(pipeline,'process',process)
    results=pipeline.run(Config(inputs=sources,lanes=['cpu'],resume=False),stop_event=stop)
    assert len(results)==1

def test_removed_queue_item_is_not_encoded(tmp_path):
    source=tmp_path/'a.mp4'; source.write_bytes(b'x')
    results=pipeline.run(Config(inputs=[str(source)],lanes=['cpu'],dry_run=True),skip_sources={str(source.resolve())})
    assert results==[]

@pytest.mark.parametrize('code', [0,1])
def test_only_success_publishes_partial(monkeypatch,tmp_path,code):
    source=tmp_path/'a.mp4'; source.write_bytes(b'original')
    cfg=Config(output_dir=str(tmp_path/'out'),manifest=str(tmp_path/'manifest'),target_vmaf=0)
    monkeypatch.setattr(pipeline,'probe',lambda *a: {'duration':1,'hdr':False})
    def encode_job(args,log_path=None):
        Path(args[-1]).write_bytes(b'encoded')
        return dict(returncode=code,seconds=1,stderr='')
    monkeypatch.setattr(pipeline,'run_encode',encode_job)
    entry=pipeline.process(cfg,str(source),'cpu','key')
    assert Path(entry['output']).exists() == (code==0)
    assert Path(entry['output']+'.partial.mp4').exists() == (code!=0)
    assert source.read_bytes()==b'original'

def test_bridge_rejects_invalid_config():
    result=subprocess.run([sys.executable,'-m','kaizen.desktop_bridge'], input='{"cpu_crf":99}\n',text=True,capture_output=True,timeout=15)
    assert result.returncode==1
    assert json.loads(result.stdout)['type']=='fatal'

def test_bridge_stdout_is_json_only(tmp_path):
    source=tmp_path/'a.mp4'; source.write_bytes(b'x')
    cfg=dict(inputs=[str(source)],lanes=['cpu'],dry_run=True)
    result=subprocess.run([sys.executable,'-m','kaizen.desktop_bridge'],input=json.dumps(cfg)+'\n',text=True,capture_output=True,timeout=15)
    events=[json.loads(line) for line in result.stdout.splitlines()]
    assert result.returncode==0
    assert events[-1]['type']=='complete'
    assert any(event['type']=='finished' for event in events)

def test_gtk_settings_and_live_progress(tmp_path):
    python=Path('C:/msys64/ucrt64/bin/python.exe')
    if not python.exists(): pytest.skip('GTK Python runtime not installed')
    script=r'''
import tempfile
from pathlib import Path
from kaizen.gui import launch
from kaizen.config import Config
errors=[]
def check(app):
    try:
        assert app.read_settings().cpu_bframes == 6
        for name in ('capabilities','workbench','visual-job','workflows','inspection','graph','updates'):
            assert app.stack.get_child_by_name(name) is not None
        app.workbench_state['set_arguments'](['-version'])
        app.complete_intro()
        assert app.stack.get_visible_child_name() == 'queue'
        app.go_destination()
        assert app.stack.get_visible_child_name() == 'destination'
        app.output.set_text(str(Path.cwd()))
        assert app.destination_path() == Path.cwd()
        app.post_event(dict(type='started',lane='cpu',input='sample.mp4'))
        app.post_event(dict(type='phase',lane='cpu',input='sample.mp4',phase='encoding',duration=10))
        app.post_event(dict(type='progress',lane='cpu',input='sample.mp4',out_time_us='5000000',speed='2x'))
        app.drain_events()
        assert app.lane_bars['cpu'].get_fraction() == 0.5
        assert '50.0%' in app.lane_bars['cpu'].get_text()
        app.save_settings()
    except Exception as exc:
        errors.append(repr(exc))
    finally:
        app.window.destroy()
        app.quit()
launch(Config(inputs=['sample.mp4'],cpu_bframes=6),test_hook=check)
assert not errors, errors
print('GTK checks passed')
'''
    env=os.environ.copy(); env['PATH']=str(python.parent)+os.pathsep+env['PATH']
    env['PYTHONPATH']=str(Path.cwd()); env['XDG_CONFIG_HOME']=str(tmp_path/'preferences')
    result=subprocess.run([str(python),'-c',script],cwd=tmp_path,env=env,text=True,capture_output=True,timeout=30)
    assert result.returncode==0, result.stdout+result.stderr
    assert 'GTK checks passed' in result.stdout

def test_vmaf_resolves_paths_before_changing_directory(monkeypatch, tmp_path):
    from kaizen import quality
    monkeypatch.chdir(tmp_path)
    captured = {}
    def execute(cmd, **kwargs):
        captured['inputs'] = [cmd[i+1] for i, value in enumerate(cmd) if value == '-i']
        Path(kwargs['cwd'], 'vmaf.json').write_text('{"pooled_metrics":{"vmaf":{"mean":94}}}')
        return type('Result', (), {'returncode':0})()
    monkeypatch.setattr(quality.subprocess, 'run', execute)
    assert quality.measure_vmaf(Config(), 'source.mp4', 'encoded.mp4', 0, 10) == 94
    assert captured['inputs'] == [str(tmp_path/'source.mp4'), str(tmp_path/'encoded.mp4')]


def test_winui_defaults_match_backend_schema():
    from dataclasses import asdict
    defaults=json.loads((Path(__file__).resolve().parents[1]/'desktop'/'default-config.json').read_text())
    assert defaults==asdict(Config())

def test_bridge_validation_does_not_start_encoding(tmp_path):
    config={'inputs':[str(tmp_path/'missing.mp4')],'gpu_encoder':'auto'}
    result=subprocess.run([sys.executable,'-m','kaizen.desktop_bridge','--validate'],input=json.dumps(config)+'\n',capture_output=True,text=True,timeout=10)
    assert result.returncode==0
    assert json.loads(result.stdout)=={'type':'valid'}
    assert result.stderr==''

@pytest.mark.parametrize('kwargs',[{'gpu_encoder':'hevc_qsv','gpu_preset':'p7'}, {'cpu_crf':28.5}, {'target_vmaf':float('nan')}, {'cpu_encoder':'bad'}, {'audio_bitrate':'oops'}])
def test_shared_validation_rejects_invalid_settings(kwargs):
    with pytest.raises(ValueError): Config(**kwargs)
