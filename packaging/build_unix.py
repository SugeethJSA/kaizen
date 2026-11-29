"""Wrap the frozen GTK application as an AppImage or macOS DMG."""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools' / 'release'))
from metadata import validate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--appimagetool', type=Path)
    args = parser.parse_args()
    release = validate(json.loads((ROOT / 'release.json').read_text(encoding='utf-8-sig')))
    assets = ROOT / 'release-assets'
    assets.mkdir(exist_ok=True)
    if sys.platform == 'darwin':
        stage = ROOT / 'build' / 'dmg'
        stage.mkdir(parents=True, exist_ok=True)
        shutil.copytree(ROOT / 'dist' / 'Kaizen.app', stage / 'Kaizen.app', symlinks=True, dirs_exist_ok=True)
        if not (stage / 'Applications').exists():
            (stage / 'Applications').symlink_to('/Applications')
        output = assets / f"Kaizen-{release['version']}-macos-{platform.machine()}.dmg"
        subprocess.run(['hdiutil', 'create', '-volname', 'Kaizen', '-srcfolder', str(stage), '-ov', '-format', 'UDZO', str(output)], check=True)
    elif sys.platform.startswith('linux'):
        if not args.appimagetool:
            parser.error('--appimagetool is required on Linux')
        appdir = ROOT / 'build' / 'Kaizen.AppDir'
        destination = appdir / 'usr' / 'lib' / 'kaizen'
        shutil.copytree(ROOT / 'dist' / 'Kaizen', destination, symlinks=True, dirs_exist_ok=True)
        shutil.copy2(ROOT / 'packaging' / 'AppRun', appdir / 'AppRun')
        (appdir / 'AppRun').chmod(0o755)
        shutil.copy2(ROOT / 'packaging' / 'kaizen.desktop', appdir / 'kaizen.desktop')
        shutil.copy2(ROOT / 'packaging' / 'kaizen.svg', appdir / 'kaizen.svg')
        output = assets / f"Kaizen-{release['version']}-linux-x86_64.AppImage"
        env = {**os.environ, 'ARCH': 'x86_64'}
        subprocess.run([str(args.appimagetool.resolve()), '--appimage-extract-and-run', str(appdir), str(output)], check=True, env=env)
        output.chmod(0o755)
    else:
        parser.error('Run this script on Linux or macOS')
    print(output)


if __name__ == '__main__':
    main()
