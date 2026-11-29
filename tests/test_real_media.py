"""Opt-in real-media checks: KAIZEN_REAL_VIDEO_TESTS=1 python -m pytest tests/test_real_media.py -v."""
import os
import subprocess
from pathlib import Path
import pytest
from kaizen.config import Config
from kaizen.encode import encoder_usable
from kaizen.pipeline import run
from kaizen.probe import probe

pytestmark=pytest.mark.skipif(os.environ.get('KAIZEN_REAL_VIDEO_TESTS')!='1',reason='opt-in real video integration tests')

@pytest.mark.parametrize('lane',['cpu','gpu'])
def test_real_video_encode_progress_and_resume(tmp_path,lane):
    originals=sorted((Path.home()/'Videos').glob('*.mp4'))[:2]
    assert len(originals)==2, 'Need two sample videos in ~/Videos'
    if lane=='gpu' and not encoder_usable('ffmpeg','hevc_qsv'):
        pytest.skip('Intel QSV unavailable')
    clips=[]
    fingerprints={str(src):(src.stat().st_size,src.stat().st_mtime_ns) for src in originals}
    for index,source in enumerate(originals):
        clip=tmp_path/f'clip-{index}.mp4'
        result=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-i',str(source),'-t','2',
            '-map','0:v:0','-vf','scale=320:-2','-an','-c:v','libx264','-preset','ultrafast',str(clip)],capture_output=True,text=True,timeout=60)
        assert result.returncode==0,result.stderr
        clips.append(str(clip))
    cfg=Config(inputs=clips,lanes=[lane],gpu_encoder='hevc_qsv',cpu_preset='fast',cpu_bframes=4,
        gpu_bframes=3,target_vmaf=0,output_dir=str(tmp_path/'out'),manifest=str(tmp_path/'manifest.jsonl'))
    events=[]
    results=run(cfg,on_event=events.append)
    assert len(results)==2
    for entry in results:
        assert entry['returncode']==0,entry
        info=probe(entry['output'])
        assert info['codec']=='hevc'
        assert info['duration']>0
        assert not Path(entry['output']+'.partial.mp4').exists()
    assert any(e['type']=='progress' and e.get('progress')=='end' for e in events)
    assert any(e['type']=='phase' and e['phase']=='encoding' for e in events)
    assert run(cfg)==[]
    for source in originals:
        assert (source.stat().st_size,source.stat().st_mtime_ns)==fingerprints[str(source)]

@pytest.mark.parametrize('title,extension,extra', [
    ('Container · Remux','.mkv',{}),
    ('Video · Resize','.mp4',{'Width':'160','Height':'-2'}),
    ('Images · Thumbnail','.png',{'Start':'0'}),
])
def test_visual_workflow_real_outputs(tmp_path,title,extension,extra):
    from kaizen.workflows import WORKFLOWS,compose_workflow
    source=Path.home()/'Videos'/'untitled.mp4'
    assert source.exists()
    clip=tmp_path/'clip.mp4'
    prepare=subprocess.run(['ffmpeg','-v','error','-i',str(source),'-t','1','-vf','scale=320:-2','-an','-c:v','libx264','-preset','ultrafast',str(clip)],capture_output=True,text=True,timeout=60)
    assert prepare.returncode==0,prepare.stderr
    output=tmp_path/('result'+extension)
    workflow=next(w for w in WORKFLOWS if w.title==title)
    args=compose_workflow(workflow,{'Input':str(clip),'Output':str(output),**extra})
    result=subprocess.run(['ffmpeg',*args],capture_output=True,text=True,timeout=60)
    assert result.returncode==0,result.stderr
    assert output.stat().st_size>0
    if title=='Video · Resize': assert probe(output)['width']==160
