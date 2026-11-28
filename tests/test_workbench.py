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
    assert result!=0
