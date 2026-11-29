import subprocess
import pytest
from kaizen.filter_graph import FilterNode,compile_graph,graph_job

def test_graph_sort_and_validate_links():
    nodes=[FilterNode('hflip',['scaled'],['out']),FilterNode('scale',['0:v'],['scaled'],{'w':'64','h':'64'})]
    graph,terminal=compile_graph(nodes,1)
    assert graph.startswith('[0:v]scale') and terminal==['out']
    with pytest.raises(ValueError): compile_graph([FilterNode('null',['missing'],['out'])],1)
    with pytest.raises(ValueError): compile_graph([FilterNode('null',['b'],['a']),FilterNode('null',['a'],['b'])],1)

def test_real_graph_expression_overlay_audio_and_multi_output(tmp_path):
    # Lavfi sources make this independent of the user's media and devices.
    source=tmp_path/'source.mkv'
    made=subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=96x96:rate=5','-f','lavfi','-i','sine=frequency=440','-t','1','-c:v','libx264','-c:a','pcm_s16le',str(source)],capture_output=True,text=True,timeout=30)
    assert made.returncode==0,made.stderr
    nodes=[FilterNode('scale',['0:v'],['scaled'],{'w':'if(gt(iw,80),80,iw)','h':'-2'}),
           FilterNode('split',['scaled'],['base','small']),
           FilterNode('scale',['small'],['thumb'],{'w':'16','h':'16'}),
           FilterNode('overlay',['base','thumb'],['video'],{'x':'4','y':'4'}),
           FilterNode('volume',['0:a'],['audio'],{'volume':'0.5'})]
    args=graph_job([str(source)],[(str(tmp_path/'video.mkv'),['video'],'libx264',''),(str(tmp_path/'audio.wav'),['audio'],'','pcm_s16le')],nodes)
    result=subprocess.run(['ffmpeg',*args],capture_output=True,text=True,timeout=30)
    assert result.returncode==0,result.stderr
    assert (tmp_path/'video.mkv').stat().st_size>0 and (tmp_path/'audio.wav').stat().st_size>0
