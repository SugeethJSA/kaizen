"""Discover capabilities from the installed FFmpeg, not a fixed codec list."""
from __future__ import annotations
import re
import subprocess
from functools import lru_cache

from .ffmpeg_options import from_ffmpeg, parse_options

SECTIONS = {
    'All options': ['-h', 'full'], 'Encoders': ['-encoders'],
    'Decoders': ['-decoders'], 'Filters': ['-filters'],
    'Formats': ['-formats'], 'Muxers': ['-muxers'], 'Demuxers': ['-demuxers'],
    'Protocols': ['-protocols'], 'Devices': ['-devices'],
    'Pixel formats': ['-pix_fmts'], 'Sample formats': ['-sample_fmts'],
    'Channel layouts': ['-layouts'], 'Hardware acceleration': ['-hwaccels'],
    'Bitstream filters': ['-bsfs'], 'Build information': ['-version'],
}

# Component-name lookup shared by the raw and the readable readers.
_KIND_BY_SECTION = {
    'Encoders': 'encoder', 'Decoders': 'decoder', 'Filters': 'filter',
    'Muxers': 'muxer', 'Demuxers': 'demuxer', 'Bitstream filters': 'bsf',
}

@lru_cache(maxsize=48)
def discover(executable: str, section: str, detail: str = '') -> str:
    if section not in SECTIONS:
        raise ValueError('Unknown capability section')
    args = list(SECTIONS[section])
    if detail:
        kind = _KIND_BY_SECTION.get(section)
        if not kind or not re.fullmatch(r'[A-Za-z0-9_]+', detail):
            raise ValueError('Choose a valid component name from the catalog')
        args = ['-h', f'{kind}={detail}']
    result = subprocess.run([executable, '-hide_banner', *args], capture_output=True,
        text=True, encoding='utf-8', errors='replace', timeout=30,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout)[-2000:])
    return (result.stdout + '\n' + result.stderr).strip()


def help_for(executable: str, section: str, detail: str = ''):
    """Return D-007's FfmpegHelp for a section or one named component.

    A component is read through ``from_ffmpeg`` (``-h encoder=name`` and its
    siblings); a plain section keeps its original command via ``discover``
    and is parsed from that text. Both paths retain unparsed lines.
    """
    if section not in SECTIONS:
        raise ValueError('Unknown capability section')
    if detail:
        if section not in _KIND_BY_SECTION or not re.fullmatch(r'[A-Za-z0-9_]+', detail):
            raise ValueError('Choose a valid component name from the catalog')
        return from_ffmpeg(executable, section, detail)
    return parse_options(discover(executable, section, ''))


def readable(executable: str, section: str, detail: str = '') -> str:
    """Human-readable rendering of a capability section, keeping all raw text.

    Every option is rendered in plain language and every line FFmpeg printed
    that could not be parsed is kept verbatim by ``FfmpegHelp.summarize``.
    """
    return help_for(executable, section, detail).summarize()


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
