import json
from pathlib import Path
import pytest
from tools.release.metadata import validate


@pytest.mark.parametrize('version,prerelease,numeric', [('1.2.3',False,'1.2.3'),('0.2.0-beta.1',True,'0.2.0')])
def test_release_metadata(version,prerelease,numeric):
    notes='Summary\n\n- Markdown notes with `code` and $shell syntax.'
    result=validate({'version':version,'release_notes':notes,'prerelease':prerelease})
    assert result['release_notes']==notes
    assert result['tag']=='v'+version and result['numeric_version']==numeric


@pytest.mark.parametrize('data',[
    {}, {'version':'v1.0.0','release_notes':'notes'},
    {'version':'1.0','release_notes':'notes'},
    {'version':'1.0.0; echo unsafe','release_notes':'notes'},
    {'version':'1.0.0','release_notes':''},
    {'version':'1.0.0-01','release_notes':'notes','prerelease':True},
    {'version':'1.0.0-rc.1','release_notes':'notes','prerelease':False},
    {'version':'99999.0.0','release_notes':'notes'},
    {'version':'1.0.0','release_notes':'notes','prerelease':'false'},
])
def test_reject_invalid_release_metadata(data):
    with pytest.raises(ValueError): validate(data)


def test_checked_in_release_manifest():
    root=Path(__file__).resolve().parents[1]
    assert validate(json.loads((root/'release.json').read_text(encoding='utf-8-sig')))['version']


def test_workflow_platforms_and_publication_gate():
    yaml=pytest.importorskip('yaml')
    root=Path(__file__).resolve().parents[1]
    workflow=yaml.load((root/'.github/workflows/release.yml').read_text(),Loader=yaml.BaseLoader)
    assert workflow['on']['push']['paths']==['release.json']
    targets=workflow['jobs']['build']['strategy']['matrix']['include']
    assert {t['target'] for t in targets}=={'windows-x64','linux-x86_64','macos-x86_64','macos-arm64'}
    assert workflow['jobs']['publish']['needs']==['metadata','build','windows-gnome']
    assert workflow['jobs']['publish']['permissions']['contents']=='write'
    assert workflow['permissions']['contents']=='read'
