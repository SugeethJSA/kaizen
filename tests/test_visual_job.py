import pytest
from kaizen.visual_job import parse_options,compose
from kaizen.capabilities import discover

def test_parse_qsv_types_and_enums():
    options=parse_options('''hevc_qsv AVOptions:
  -preset <int> E..V (default 0)
     fast 5 E..V
     slow 3 E..V
  -low_power <boolean> E..V enable low power
''')
    assert options[0].choices==['fast','slow']
    assert options[1].kind=='boolean'

def test_compose_scopes_multi_input_output():
    args=compose(['first file.mp4','second.mp4'],['one.mkv','two.mp4'],
        [('loglevel','error')],[(1,'ss','2')],[(0,'c','copy'),(1,'c:v','libx265')])
    assert args==['-hide_banner','-loglevel','error','-i','first file.mp4','-ss','2','-i','second.mp4','-c','copy','one.mkv','-c:v','libx265','two.mp4']

def test_no_missing_locations():
    with pytest.raises(ValueError): compose([],['out.mp4'])
    with pytest.raises(ValueError): compose(['in.mp4'],[''])

def test_real_installed_encoder_discovery():
    # QSV is not built on macOS; exercise a software encoder on every platform.
    options=parse_options(discover('ffmpeg','Encoders','libx265'))
    assert any(option.name=='preset' for option in options)
    assert any(option.name=='x265-params' for option in options)

def test_cli_flags_and_stream_specifiers():
    from kaizen.visual_job import option_tokens
    options=parse_options('-y                  overwrite output files\n-ss <time_off>      start time\n')
    assert options[0].name=='y' and options[0].kind=='flag'
    assert options[1].name=='ss'
    assert option_tokens('an',None)==['-an']
    args=compose(['in.mp4'],['out.mp4'],[('n',None)],[],[(0,'c:v:0','libx265'),(0,'an',None)])
    assert args==['-hide_banner','-n','-i','in.mp4','-c:v:0','libx265','-an','out.mp4']
