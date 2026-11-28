from kaizen.capabilities import discover, search
import pytest

def test_search_includes_option_context():
    text='header\n-option <int> compression\n  one 1\n  two 2\nnext'
    assert '-option' in search(text,'COMPRESSION')
    assert 'one 1' in search(text,'compression')
    assert 'No matching' in search(text,'missing')

@pytest.mark.parametrize('section, detail', [('Unknown',''),('Encoders','bad name'),('Protocols','http')])
def test_reject_invalid_help_queries(section, detail):
    with pytest.raises(ValueError): discover('ffmpeg',section,detail)
