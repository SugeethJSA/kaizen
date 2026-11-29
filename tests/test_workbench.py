import threading
import pytest
from kaizen.workbench import parse_arguments, execute

@pytest.mark.parametrize('text',['{}','[]','[1]','["\\u0000"]','not json'])
def test_invalid_argument_arrays(text):
    with pytest.raises(ValueError): parse_arguments(text)

def test_preserve_paths_and_filter_arguments():
    assert parse_arguments('["-i","C:/My Videos/in.mp4","-vf","scale=320:-2"]')[1]=='C:/My Videos/in.mp4'

def test_real_workbench_version():
    lines=[]
    assert execute('ffmpeg',['-version'],lines.append,threading.Event())==0
    assert any('ffmpeg version' in line for line in lines)

def test_real_workbench_can_stop():
    stop=threading.Event(); stop.set()
    result=execute('ffmpeg',['-re','-f','lavfi','-i','testsrc=size=64x64:rate=1','-f','null','-'],lambda _:None,stop)
    assert isinstance(result,int)

def test_recipe_roundtrip():
    from kaizen.workbench import export_recipe,import_recipe
    args=['-i','path with spaces.mp4','-vf','scale=320:-2','out.mp4']
    assert import_recipe(export_recipe(args,'in.nut','out.nut'))['arguments']==args
    with pytest.raises(ValueError): import_recipe('{"schema":99}')

def test_binary_media_pipe_roundtrip(tmp_path):
    from kaizen.workbench import execute
    data=tmp_path/'media.nut'; lines=[]
    assert execute('ffmpeg',['-v','error','-f','lavfi','-i','testsrc2=size=64x64:rate=5','-t','1','-c:v','rawvideo','-f','nut','pipe:1'],lines.append,threading.Event(),stdout_path=str(data))==0
    assert data.stat().st_size>1000
    assert execute('ffmpeg',['-v','error','-i','pipe:0','-f','null','-'],lines.append,threading.Event(),stdin_path=str(data))==0
    with pytest.raises(FileExistsError): execute('ffmpeg',['-version'],lines.append,threading.Event(),stdout_path=str(data))


def test_graceful_stop_finalizes_mp4(tmp_path):
    from kaizen.probe import probe
    output=tmp_path/'capture.mp4'; stop=threading.Event()
    timer=threading.Timer(0.8,stop.set); timer.start()
    try:
        result=execute('ffmpeg',['-v','error','-re','-f','lavfi','-i','testsrc2=size=64x64:rate=10','-c:v','libx264',str(output)],lambda _:None,stop)
        assert result==0
        assert probe(output)['duration']>0
    finally: timer.cancel()
