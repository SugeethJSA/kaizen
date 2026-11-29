import socket
import subprocess
import time
from kaizen.capture_stream import list_directshow
from kaizen.probe import probe

def test_device_discovery_does_not_activate_devices():
    devices,diagnostics=list_directshow()
    assert isinstance(devices,list) and isinstance(diagnostics,str)
    assert all(d['type'] in ('video','audio') for d in devices)

def test_local_hls_playlist_and_segments(tmp_path):
    playlist=tmp_path/'index.m3u8'
    result=subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=64x64:rate=10','-t','2','-c:v','libx264','-g','10','-f','hls','-hls_time','1',str(playlist)],capture_output=True,text=True,timeout=20)
    assert result.returncode==0,result.stderr
    assert '#EXTM3U' in playlist.read_text() and list(tmp_path.glob('*.ts'))
    assert probe(playlist)['duration']>0

def test_udp_localhost_receiver(tmp_path):
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    output=tmp_path/'received.ts'
    receiver=subprocess.Popen(['ffmpeg','-v','error','-probesize','2048','-analyzeduration','0','-i',f'udp://127.0.0.1:{port}?timeout=3000000','-t','1','-c','copy',str(output)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        time.sleep(.4)
        sender=subprocess.run(['ffmpeg','-v','error','-re','-f','lavfi','-i','testsrc2=size=64x64:rate=10','-t','3','-c:v','mpeg2video','-g','5','-f','mpegts',f'udp://127.0.0.1:{port}'],capture_output=True,text=True,timeout=15)
        assert sender.returncode==0,sender.stderr
        _,stderr=receiver.communicate(timeout=10)
        assert receiver.returncode==0,stderr
        assert output.stat().st_size>0 and probe(output)['duration']>0
    finally:
        if receiver.poll() is None: receiver.kill(); receiver.wait()

def test_windows_desktop_capture(tmp_path):
    import os,pytest
    if os.environ.get('KAIZEN_DESKTOP_CAPTURE_TEST')!='1': pytest.skip('Explicit local screen capture opt-in')
    output=tmp_path/'screen.mp4'
    result=subprocess.run(['ffmpeg','-v','error','-f','gdigrab','-framerate','2','-i','desktop','-t','0.5','-vf','scale=320:-2','-c:v','libx264',str(output)],capture_output=True,text=True,timeout=20)
    assert result.returncode==0,result.stderr
    assert probe(output)['duration']>0
