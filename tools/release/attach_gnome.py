"""Append the explicitly requested Windows GTK asset to an existing release."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

tag=os.environ['RELEASE_TAG']
assets=list(Path('release-assets').glob('*windows-gnome-x64.exe'))
if len(assets)!=1: raise SystemExit('Expected exactly one GNOME installer')
asset=assets[0]
digest=hashlib.sha256(asset.read_bytes()).hexdigest()
release=json.loads(subprocess.check_output(['gh','release','view',tag,'--json','isDraft,assets'],text=True))
if release['isDraft']: raise SystemExit('Expected an already published release')
with tempfile.TemporaryDirectory() as directory:
    temporary=Path(directory)
    if any(item['name']==asset.name for item in release['assets']):
        subprocess.run(['gh','release','download',tag,'--pattern',asset.name,'--dir',directory],check=True)
        if hashlib.sha256((temporary/asset.name).read_bytes()).hexdigest()!=digest:
            raise SystemExit('Existing installer differs; publish a new version rather than replacing it')
    else:
        subprocess.run(['gh','release','upload',tag,str(asset)],check=True)
    subprocess.run(['gh','release','download',tag,'--pattern','SHA256SUMS.txt','--dir',directory],check=True)
    checksums=temporary/'SHA256SUMS.txt'
    lines=[line for line in checksums.read_text().splitlines() if not line.endswith('  '+asset.name)]
    lines.append(digest+'  '+asset.name)
    checksums.write_text('\n'.join(sorted(lines))+'\n')
    subprocess.run(['gh','release','upload',tag,str(checksums),'--clobber'],check=True)
print('Attached '+asset.name+' and updated SHA256SUMS.txt')
