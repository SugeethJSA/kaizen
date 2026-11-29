import pytest
from kaizen.workflows import WORKFLOWS,compose_workflow

@pytest.mark.parametrize('workflow',WORKFLOWS,ids=lambda w:w.title)
def test_all_workflow_forms_generate_complete_jobs(workflow):
    values={name:'value with spaces' for name in workflow.fields}
    args=compose_workflow(workflow,values)
    assert args[0]=='-hide_banner'
    assert not any('{'+name+'}' in arg for arg in args for name in workflow.fields)
    with pytest.raises(ValueError): compose_workflow(workflow,{})

def test_literal_braces_in_paths_are_not_interpolated():
    workflow=next(w for w in WORKFLOWS if w.title=='Video · Encode')
    args=compose_workflow(workflow,{'Input':'C:/media/{Output}.mp4','Output':'out.mp4','Video codec':'libx265'})
    assert 'C:/media/{Output}.mp4' in args
