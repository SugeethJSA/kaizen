# PyInstaller entry spec: GTK on Linux/macOS, headless backend for WinUI on Windows.
import os
import shutil
import sys
from pathlib import Path
root=Path(SPECPATH).parent
sys.path.insert(0,str(root/'tools'/'release'))
from metadata import validate
import json
release=validate(json.loads((root/'release.json').read_text(encoding='utf-8-sig')))
windows_gtk=sys.platform=='win32' and os.environ.get('KAIZEN_FRONTEND')=='gtk'
engine=sys.platform=='win32' and not windows_gtk
name='kaizen-engine' if engine else 'Kaizen-GNOME' if windows_gtk else 'Kaizen'
binaries=[]
for tool in ('ffmpeg','ffprobe'):
    source=os.environ.get('KAIZEN_'+tool.upper()) or shutil.which(tool)
    if not source: raise RuntimeError(tool+' is required for packaging')
    binaries.append((source,'bin'))
hidden=[] if engine else ['gi.repository.Gtk','gi.repository.Adw','gi.repository.Gdk','gi.repository.Pango','gi.repository.Gio','gi.repository.GLib']
# updater.current_version() looks for kaizen-release.json / release.json in the
# frozen bundle first. Bundling the already-validated manifest at the bundle
# root guarantees a real desktop version instead of a guessed library version.
# (The GTK entry point also uses it to set KAIZEN_APP_DIR.)
datas=[(str(root/'LICENSE'),'licenses'),(str(root/'release.json'),'.')]
a=Analysis([str(root/'packaging'/('engine.py' if engine else 'gtk_app.py'))],
    pathex=[str(root),str(root/'packaging')],binaries=binaries,
    datas=datas,hiddenimports=hidden,
    hooksconfig={} if engine else {'gi':{'module-versions':{'Gtk':'4.0','Gdk':'4.0','Adw':'1'},'icons':['Adwaita'],'themes':['Adwaita']}},
    noarchive=False)
pyz=PYZ(a.pure)
# Icon assets are owned by the artwork wave; only reference them here. Size
# flags (strip/upx) are intentionally unchanged.
exe_icon={'icon':str(root/'packaging'/'kaizen.ico')} if sys.platform=='win32' else {}
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name=name,console=engine or sys.platform.startswith('linux'),
    debug=False,strip=False,upx=False,argv_emulation=False,**exe_icon)
coll=COLLECT(exe,a.binaries,a.datas,name=name,strip=False,upx=False)
if sys.platform=='darwin':
    app=BUNDLE(coll,name='Kaizen.app',bundle_identifier='io.github.sugeethjsa.Kaizen',
        icon=str(root/'packaging'/'kaizen.icns'),
        info_plist={'CFBundleShortVersionString':release['numeric_version'],'CFBundleVersion':release['numeric_version'],
                    'NSHighResolutionCapable':True,'NSCameraUsageDescription':'Capture media from a device you select.',
                    'NSMicrophoneUsageDescription':'Capture audio from a device you select.'})
