import os
import sys
from pathlib import Path
from runtime import prepare_runtime
if prepare_runtime(): raise SystemExit(0)
from kaizen.config import Config
from kaizen.gui import launch


def prepare_update_metadata():
    """Point the updater at the real frozen bundle directory, if one exists.

    Nothing is invented: KAIZEN_APP_DIR is set only when a release manifest is
    actually present in the bundle or beside the executable, and an explicit
    operator-provided value is never replaced.  This performs no network I/O.
    """
    if not getattr(sys, 'frozen', False) or os.environ.get('KAIZEN_APP_DIR', '').strip():
        return
    roots = []
    bundle = getattr(sys, '_MEIPASS', None)
    if bundle:
        roots.append(Path(bundle))
    roots.append(Path(sys.executable).resolve().parent)
    for root in roots:
        if any((root / name).is_file() for name in ('kaizen-release.json', 'release.json')):
            os.environ['KAIZEN_APP_DIR'] = str(root)
            return


if os.name=='nt': config_dir=Path(os.environ.get('LOCALAPPDATA',Path.home()))/'Kaizen-GNOME'
elif sys.platform=='darwin': config_dir=Path.home()/'Library'/'Application Support'/'Kaizen'
else: config_dir=Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))/'kaizen'
config_dir.mkdir(parents=True,exist_ok=True)
os.chdir(config_dir)
config_path=config_dir/'kaizen-desktop.json'
cfg=Config.from_json(config_path) if config_path.is_file() else Config(output_dir=str(Path.home()/'Videos'/'Kaizen'))
prepare_update_metadata()
if '--gui-smoke-test' in sys.argv:
    def smoke(app):
        from gi.repository import GLib
        def finish():
            assert app.stack.get_child_by_name('workbench') is not None
            assert app.stack.get_child_by_name('updates') is not None
            app.window.destroy(); app.quit(); return False
        GLib.idle_add(finish)
    raise SystemExit(launch(cfg,test_hook=smoke))
raise SystemExit(launch(cfg))
