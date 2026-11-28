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
