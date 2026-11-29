"""Verify frozen GTK without depending on the build machine's MSYS2 PATH."""
import os
from pathlib import Path
import subprocess

root=Path(__file__).resolve().parents[2]
executable=root/'dist'/'Kaizen-GNOME'/'Kaizen-GNOME.exe'
env=os.environ.copy()
windows=Path(env.get('SystemRoot','C:/Windows'))
env['PATH']=str(windows/'System32')+os.pathsep+str(windows)
for key in ('GI_TYPELIB_PATH','GSETTINGS_SCHEMA_DIR','GTK_DATA_PREFIX','GDK_PIXBUF_MODULE_FILE','GIO_EXTRA_MODULES'):
    env.pop(key,None)
for option in ('--self-test','--gui-smoke-test'):
    result=subprocess.run([str(executable),option],env=env,timeout=90)
    if result.returncode: raise SystemExit(f'{option} failed with exit code {result.returncode}')
print('Frozen Windows GTK and bundled FFmpeg tests passed without MSYS2 on PATH')
