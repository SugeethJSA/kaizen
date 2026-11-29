import os
from pathlib import Path
from runtime import prepare_runtime
if prepare_runtime(): raise SystemExit(0)
from kaizen.config import Config
from kaizen.gui import launch
if os.name=='nt': config_dir=Path(os.environ.get('LOCALAPPDATA',Path.home()))/'Kaizen-GNOME'
elif __import__('sys').platform=='darwin': config_dir=Path.home()/'Library'/'Application Support'/'Kaizen'
else: config_dir=Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))/'kaizen'
config_dir.mkdir(parents=True,exist_ok=True)
os.chdir(config_dir)
config_path=config_dir/'kaizen-desktop.json'
cfg=Config.from_json(config_path) if config_path.is_file() else Config(output_dir=str(Path.home()/'Videos'/'Kaizen'))
if '--gui-smoke-test' in __import__('sys').argv:
    def smoke(app):
        from gi.repository import GLib
        def finish():
            assert app.stack.get_child_by_name('workbench') is not None
            app.window.destroy(); app.quit(); return False
        GLib.idle_add(finish)
    raise SystemExit(launch(cfg,test_hook=smoke))
raise SystemExit(launch(cfg))
