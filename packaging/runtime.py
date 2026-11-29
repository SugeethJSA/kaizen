"""Frozen runtime paths shared by the native engine and GTK release entrypoint."""
import os
import subprocess
import sys
from pathlib import Path


def prepare_runtime():
    if getattr(sys,'frozen',False):
        root=Path(sys._MEIPASS)
        os.environ['PATH']=str(root/'bin')+os.pathsep+os.environ.get('PATH','')
    if '--self-test' in sys.argv:
        from kaizen.config import Config
        from kaizen.encode import build_args
        assert 'libx265' in build_args('in.mp4','out.mp4','cpu',Config(),28)
        for tool in ('ffmpeg','ffprobe'):
            result=subprocess.run([tool,'-version'],capture_output=True,timeout=20)
            if result.returncode: raise RuntimeError(tool+' failed')
        print('Kaizen bundled engine and FFmpeg self-test passed')
        return True
    return False
