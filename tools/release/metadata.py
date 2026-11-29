"""Validate the release manifest and emit CI metadata without shell interpolation."""
import argparse
import json
import os
import re
from pathlib import Path

VERSION = re.compile(r'(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?')


def validate(data):
    if not isinstance(data,dict): raise ValueError('release.json must be an object')
    if set(data)-{'version','release_notes','prerelease'}: raise ValueError('Unknown release.json fields')
    version=data.get('version'); notes=data.get('release_notes'); prerelease=data.get('prerelease',False)
    match=VERSION.fullmatch(version) if isinstance(version,str) else None
    if not match: raise ValueError('version must be SemVer, e.g. 1.2.3 or 1.2.3-beta.1 (without v)')
    if match[4] and any(part.isdigit() and len(part)>1 and part.startswith('0') for part in match[4].split('.')):
        raise ValueError('Numeric prerelease identifiers cannot have leading zeroes')
    if any(int(part)>65534 for part in match.group(1,2,3)): raise ValueError('Version components must fit Windows file version fields')
    if not isinstance(notes,str) or not notes.strip(): raise ValueError('release_notes must be nonempty Markdown text')
    if len(notes.encode('utf-8'))>100000: raise ValueError('release_notes is too large')
    if type(prerelease) is not bool: raise ValueError('prerelease must be boolean')
    if match[4] and not prerelease: raise ValueError('Prerelease versions must set prerelease=true')
    return {'version':version,'tag':'v'+version,'numeric_version':'.'.join(match.group(1,2,3)),
            'release_notes':notes,'prerelease':prerelease}


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--manifest',default='release.json'); parser.add_argument('--directory',default='release-metadata')
    args=parser.parse_args(); data=validate(json.loads(Path(args.manifest).read_text(encoding='utf-8-sig')))
    directory=Path(args.directory); directory.mkdir(parents=True,exist_ok=True)
    (directory/'notes.md').write_text(data['release_notes'],encoding='utf-8')
    (directory/'metadata.json').write_text(json.dumps(data,indent=2),encoding='utf-8')
    outputs={key:str(value).lower() if isinstance(value,bool) else value for key,value in data.items() if key!='release_notes'}
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'],'a',encoding='utf-8') as stream:
            for key,value in outputs.items(): stream.write(f'{key}={value}\n')
    print(json.dumps(outputs))

if __name__=='__main__': main()
