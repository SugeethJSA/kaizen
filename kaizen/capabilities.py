"""Discover capabilities from the installed FFmpeg, not a fixed codec list."""
from __future__ import annotations
import re
import subprocess
from functools import lru_cache

SECTIONS = {
    'All options': ['-h', 'full'], 'Encoders': ['-encoders'],
    'Decoders': ['-decoders'], 'Filters': ['-filters'],
    'Formats': ['-formats'], 'Muxers': ['-muxers'], 'Demuxers': ['-demuxers'],
    'Protocols': ['-protocols'], 'Devices': ['-devices'],
    'Pixel formats': ['-pix_fmts'], 'Sample formats': ['-sample_fmts'],
    'Channel layouts': ['-layouts'], 'Hardware acceleration': ['-hwaccels'],
    'Bitstream filters': ['-bsfs'], 'Build information': ['-version'],
}

@lru_cache(maxsize=48)
def discover(executable: str, section: str, detail: str = '') -> str:
    if section not in SECTIONS:
        raise ValueError('Unknown capability section')
    args = list(SECTIONS[section])
    if detail:
        kind = {'Encoders':'encoder','Decoders':'decoder','Filters':'filter',
                'Muxers':'muxer','Demuxers':'demuxer','Bitstream filters':'bsf'}.get(section)
        if not kind or not re.fullmatch(r'[A-Za-z0-9_]+', detail):
            raise ValueError('Choose a valid component name from the catalog')
        args = ['-h', f'{kind}={detail}']
    result = subprocess.run([executable, '-hide_banner', *args], capture_output=True,
        text=True, encoding='utf-8', errors='replace', timeout=30,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout)[-2000:])
    return (result.stdout + '\n' + result.stderr).strip()


def search(text: str, query: str) -> str:
    if not query.strip():
        return text
    terms = query.casefold().split()
    lines = text.splitlines()
    selected = set()
    for index, line in enumerate(lines):
        if all(term in line.casefold() for term in terms):
            selected.update(range(max(0,index-1), min(len(lines),index+3)))
    return '\n'.join(lines[i] for i in sorted(selected)) or 'No matching options in this section.'
