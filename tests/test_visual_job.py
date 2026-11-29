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
    options=parse_options(discover('ffmpeg','Encoders','hevc_qsv'))
    assert any(option.name=='preset' and 'slow' in option.choices for option in options)
