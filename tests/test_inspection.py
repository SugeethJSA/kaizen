import hashlib
import subprocess
import pytest
from kaizen.inspection import inspect_media,metadata_job

def test_metadata_stream_and_container_scopes():
    args=metadata_job('in.mkv','out.mkv',[('container','title','A=B'),(0,'title','')],True)
    assert args==['-hide_banner','-i','in.mkv','-map','0','-c','copy','-map_metadata','-1','-metadata','title=A=B','-metadata:s:0','title=','out.mkv']

@pytest.mark.parametrize('changes',[[('container','','x')],[('container','bad=key','x')],[(-1,'title','x')]])
def test_metadata_rejects_invalid_changes(changes):
    with pytest.raises(ValueError): metadata_job('in.mkv','out.mkv',changes)

def test_metadata_preserves_original_location(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError): metadata_job('in.mkv',str(tmp_path/'in.mkv'),[])

def test_corrupt_probe_reports_error(tmp_path):
    source=tmp_path/'broken.mp4'; source.write_bytes(b'not media')
    with pytest.raises(RuntimeError): inspect_media('ffprobe',str(source))

def test_real_inspect_and_metadata_roundtrip(tmp_path):
    source=tmp_path/'source.mkv'; destination=tmp_path/'tagged.mkv'
    meta=tmp_path/'chapters.txt'
    meta.write_text(';FFMETADATA1\ntitle=Original\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=500\ntitle=Chapter One\n')
    made=subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=64x64:rate=5',
        '-f','ffmetadata','-i',str(meta),'-map','0:v','-map_metadata','1','-map_chapters','1','-t','0.5','-c:v','libx264',str(source)],capture_output=True,text=True,timeout=30)
    assert made.returncode==0,made.stderr
    before=hashlib.sha256(source.read_bytes()).hexdigest()
    info=inspect_media('ffprobe',str(source))
    assert len(info['streams'])==1 and len(info['chapters'])==1
    assert info['format']['tags']['title']=='Original'
    args=metadata_job(str(source),str(destination),[('container','title','Updated title'),(0,'title','Video track')])
    updated=subprocess.run(['ffmpeg',*args],capture_output=True,text=True,timeout=30)
    assert updated.returncode==0,updated.stderr
    info=inspect_media('ffprobe',str(destination))
    assert info['format']['tags']['title']=='Updated title'
    assert info['streams'][0]['tags']['title']=='Video track'
    assert hashlib.sha256(source.read_bytes()).hexdigest()==before
