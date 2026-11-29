"""Turn FFmpeg's raw help dumps into structured, human-readable option entries.

This module only reads text. It never invents an option, value or capability:
lines that cannot be understood are carried through verbatim instead.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field

# Raw AVOption type -> plain-English name. Unknown raw types are kept as-is.
_TYPE_NAMES = {
    'int': 'integer',
    'int64': '64-bit integer',
    'uint': 'unsigned integer',
    'unsigned': 'unsigned integer',
    'uint64': '64-bit unsigned integer',
    'flags': 'bitmask (combine values)',
    'float': 'decimal number',
    'double': 'decimal number',
    'string': 'text',
    'bool': 'boolean (true/false)',
    'boolean': 'boolean (true/false)',
    'duration': 'time duration',
    'image_size': 'WIDTHxHEIGHT',
    'size': 'WIDTHxHEIGHT',
    'pix_fmt': 'pixel format',
    'sample_fmt': 'sample format',
    'video_rate': 'frame rate',
    'rational': 'ratio',
    'color': 'color',
    'channel_layout': 'channel layout',
    'dictionary': 'key=value list',
    'binary': 'binary data',
    'const': 'enum constant',
}

# FFmpeg prints eleven option flags in this order (libavutil/opt.c):
# E D F V A S X R B T P
_FLAG_CHARS = 'EDFVASXRBTP'
_FLAG_MEANINGS = (
    'applies to encoding',
    'applies to decoding',
    'applies to filtering',
    'applies to video',
    'applies to audio',
    'applies to subtitles',
    'exported for other components to read',
    'read-only (cannot be changed)',
    'bitstream filter option',
    'can be changed while running',
    'deprecated',
)

_FLAG_LEGEND_TEXT = [
    f'  {char} = {meaning}' for char, meaning in zip(_FLAG_CHARS, _FLAG_MEANINGS)
]

_LEGEND_EXPANSIONS = {
    'E': 'encoding', 'D': 'decoding', 'F': 'filtering', 'V': 'video',
    'A': 'audio', 'S': 'subtitles', 'X': 'exported', 'R': 'read-only',
    'B': 'bitstream filter', 'T': 'timeline/runtime', 'P': 'deprecated',
    'N': 'variable input/output count', '|': 'source or sink filter',
}

_BOUND_NAMES = {
    'INT_MIN': 'smallest integer (INT_MIN)',
    'INT_MAX': 'largest integer (INT_MAX)',
    'UINT32_MAX': 'largest 32-bit unsigned integer (UINT32_MAX)',
    'UINT64_MAX': 'largest 64-bit unsigned integer (UINT64_MAX)',
    'I64_MAX': 'largest 64-bit integer (I64_MAX)',
    'I64_MIN': 'smallest 64-bit integer (I64_MIN)',
    'INT64_MAX': 'largest 64-bit integer (INT64_MAX)',
    'INT64_MIN': 'smallest 64-bit integer (INT64_MIN)',
    'FLT_MAX': 'largest decimal value (FLT_MAX)',
    '-FLT_MAX': 'smallest decimal value (-FLT_MAX)',
    'FLT_MIN': 'smallest positive decimal value (FLT_MIN)',
    '-FLT_MIN': 'largest negative decimal value (-FLT_MIN)',
    'DBL_MAX': 'largest decimal value (DBL_MAX)',
    '-DBL_MAX': 'smallest decimal value (-DBL_MAX)',
}

_DEFAULT_WORDS = {
    'true': 'on (true)', 'false': 'off (false)', 'auto': 'automatic',
    'none': 'none', 'normal': 'normal', 'all': 'all', '""': 'empty text',
    "''": 'empty text',
}

_KIND_WORDS = (
    'bitstream filter', 'input device', 'output device', 'encoder',
    'decoder', 'muxer', 'demuxer', 'protocol', 'device', 'filter',
)
_KIND_BY_SECTION = {
    'Encoders': 'encoder', 'Decoders': 'decoder', 'Filters': 'filter',
    'Muxers': 'muxer', 'Demuxers': 'demuxer',
    'Bitstream filters': 'bsf', 'Protocols': 'protocol',
}

_FLAG_TOKEN = re.compile(r'^[.A-Z]{11}$')
# Filter options are printed without a leading dash, so the dash is optional
# here; the required <type> column separates them from enum choice lines.
_OPT_WITH_FLAGS = re.compile(
    r'^\s*(?P<name>\S*\w\S*)\s+<(?P<type>[^>]*)>\s+'
    r'(?P<flags>[.A-Z]{11})(?:\s+(?P<rest>.*))?$'
)
_OPT_PLAIN = re.compile(
    r'^\s*(?P<name>-{1,2}\S*\w\S*)(?:\s+<(?P<type>[^>]*)>)?(?:\s+(?P<rest>.*))?$'
)
_CHOICE = re.compile(
    r'^\s+(?P<name>\S+)(?:\s+(?P<value>\S+))?\s+'
    r'(?P<flags>[.A-Z]{11})(?:\s+(?P<desc>.*))?$'
)
_LEGEND = re.compile(r'^\s*([.A-Z|]{1,12})\s*=\s*(.+?)\s*$')
_NAME_LIST = re.compile(
    r'^\s*(?:[.A-Z|]{1,8})\s+(?P<name>[A-Za-z0-9_.+-]+)\s{2,}(?P<rest>.*)$')


@dataclass
class FfmpegOption:
    """One option from an FFmpeg help dump; raw text is always retained."""
    name: str = ''
    raw_type: str = ''
    human_type: str = ''
    flags: str = ''
    flags_human: list[str] = field(default_factory=list)
    section: str = ''
    description: str = ''
    default: str = ''
    default_human: str = ''
    min_value: str = ''
    max_value: str = ''
    range_human: str = ''
    choices: list[tuple[str, str, bool]] = field(default_factory=list)
    since: str = ''
    deprecated: str = ''
    or_use: str = ''
    raw_line: str = ''
    block: str = ''
    notes: str = ''

    @property
    def flags_text(self) -> str:
        return ', '.join(self.flags_human)


@dataclass
class Section:
    """A top-level block of an FFmpeg help dump, including empty ones."""
    name: str
    header: str = ''
    kind: str = ''
    component: str = ''
    raw_lines: list[str] = field(default_factory=list)
    options: list[FfmpegOption] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


class FfmpegHelp(list[FfmpegOption]):
    """Options from one help dump, plus its sections and unparsed lines.

    It is a plain list of options for callers that only need options, while
    keeping the honesty guarantee that nothing the build printed is dropped.
    """
    def __init__(self, options=(), sections=()):
        super().__init__(options)
        self.sections: list[Section] = list(sections)

    @property
    def options(self) -> list[FfmpegOption]:
        return list(self)

    @property
    def notes(self) -> list[str]:
        return [line for section in self.sections for line in section.notes]

    def render(self) -> str:
        return render_text(self)

    def summarize(self) -> str:
        return _summarize_sections(self.sections)

    def search(self, query: str):
        found = search_options(self, query)
        terms = (query or '').casefold().split()
        matched = [line for line in self.notes
                   if all(term in line.casefold() for term in terms)]
        sections = [Section(name='Matching notes', notes=matched)] if matched else []
        return FfmpegHelp(found, sections)


def human_type(raw: str) -> str:
    """Give a raw FFmpeg type token a readable name; keep unknown tokens."""
    text = raw or ''
    key = text.strip().strip('<>').strip()
    return _TYPE_NAMES.get(key, text)


def _is_name_list_line(line: str) -> bool:
    """Detect catalog lines such as `` V....D libx265   libx265 H.265 ...``."""
    return bool(_NAME_LIST.match(line or ''))


def humanize_legend(line: str) -> str:
    """Return a plain-language version of a legend line, or '' if not one."""
    match = _LEGEND.match(line or '')
    if not match:
        return ''
    code, description = match.groups()
    meanings = [_LEGEND_EXPANSIONS.get(char, char) for char in code if char != '.']
    if meanings:
        return f'{description} (code {code}: {", ".join(meanings)})'
    return f'{description} (code {code})'


def _after_keyword(keyword: str, text: str) -> str:
    """Strip the leading ``keyword`` from a parenthetical annotation."""
    if not text:
        return ''
    match = re.match(re.escape(keyword) + r'\s+(.*)$', text, re.DOTALL)
    return match.group(1).strip() if match else text.strip()


def _humanize_bound(token: str) -> str:
    value = (token or '').strip()
    return _BOUND_NAMES.get(value, value)


def _humanize_default(raw: str, choices: list[tuple[str, str, bool]]) -> str:
    value = (raw or '').strip()
    if not value:
        return 'not stated in FFmpeg help'
    text = _humanize_bound(value)
    # A named choice is the most informative answer, so prefer it over a
    # generic one-word meaning such as "auto" or "normal".
    for choice, _desc, is_default in choices:
        if not is_default:
            continue
        name = choice.split(' [', 1)[0]
        if name == value:
            readable = _DEFAULT_WORDS.get(value.casefold())
            if readable and readable.casefold() != value.casefold():
                return f'{readable} (named {name} here)'
            return f'{text} (named {name} here)'
    if value.casefold() in _DEFAULT_WORDS:
        return _DEFAULT_WORDS[value.casefold()]
    if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
        return value[1:-1] or 'empty text'
    return text


def _range_human(minimum: str, maximum: str, raw_type: str) -> str:
    if minimum and maximum:
        return f'from {_humanize_bound(minimum)} to {_humanize_bound(maximum)}'
    if raw_type.strip('<>').casefold() == 'flags':
        return 'any combination of the named flags'
    if minimum:
        return f'at least {_humanize_bound(minimum)}'
    if maximum:
        return f'at most {_humanize_bound(maximum)}'
    return 'no explicit limit stated in FFmpeg help'


def _humanize_flags(flags: str, description: str, block: str) -> list[str]:
    result = []
    for char, meaning in zip(flags, _FLAG_MEANINGS):
        if char != '.':
            result.append(meaning)
    combined = f'{description} {block}'.casefold()
    if 'per-frame' in combined or 'per frame' in combined:
        result.append('applies to per-frame values')
    if 'not in build' in combined:
        result.append('not in build')
    return result


_ANNOTATION_KEYS = {'default', 'from', 'min', 'deprecated', 'since', 'or'}


def _extract_parentheticals(text: str) -> tuple[dict[str, str], str]:
    """Split '(default X)' style annotations out without losing quoted text.

    Descriptive parentheses such as ``(in bits/s)`` stay in the description.
    """
    found: dict[str, str] = {}
    spans: list[tuple[int, int]] = []
    index, size = 0, len(text)
    while index < size:
        char = text[index]
        if char == '"':
            index += 1
            while index < size:
                if text[index] == '\\':
                    index += 2
                    continue
                if text[index] == '"':
                    index += 1
                    break
                index += 1
            continue
        if char == '(':
            depth, cursor, quoted = 1, index + 1, False
            while cursor < size and depth:
                current = text[cursor]
                if current == '"' and (cursor == 0 or text[cursor - 1] != '\\'):
                    quoted = not quoted
                elif not quoted:
                    if current == '(':
                        depth += 1
                    elif current == ')':
                        depth -= 1
                cursor += 1
            if depth == 0:
                inner = text[index + 1:cursor - 1].strip()
                words = inner.split(None, 1)
                key = words[0].strip('.,;:').casefold() if words else ''
                if key in _ANNOTATION_KEYS:
                    found.setdefault(key, inner)
                    spans.append((index, cursor))
                index = cursor
                continue
        index += 1
    cleaned = text
    for start, end in reversed(spans):
        cleaned = cleaned[:start] + cleaned[end:]
    return found, re.sub(r'\s+', ' ', cleaned).strip()


def _is_section_header(line: str) -> bool:
    stripped = line.rstrip()
    return bool(stripped) and stripped[0] not in ' \t-' and stripped.endswith(':') \
        and len(stripped) < 200


def _section_meta(header: str) -> tuple[str, str]:
    lower = header.casefold()
    kind = next((word for word in _KIND_WORDS if word in lower), '')
    match = re.search(
        r'\b(?:encoder|decoder|muxer|demuxer|bitstream filter|filter)\s+'
        r'([A-Za-z0-9_.+-]+)', header, re.IGNORECASE)
    return kind, (match.group(1) if match else '')


def _make_option(match: re.Match[str], line: str, section: str) -> FfmpegOption:
    parts = match.groupdict()
    declared_type = parts.get('type')
    raw_type = f'<{declared_type}>' if declared_type is not None else ''
    flags = parts.get('flags') or ''
    annotations, description = _extract_parentheticals(parts.get('rest') or '')
    minimum = maximum = ''
    source = annotations.get('from', '')
    bounds = re.match(r'from\s+(\S+)\s+to\s+(\S+)', source)
    if not bounds:
        bounds = re.match(r'min\s+(\S+)\s+max\s+(\S+)', annotations.get('min', ''))
    if bounds:
        minimum, maximum = bounds.groups()
    option = FfmpegOption(
        name=parts.get('name') or '',
        raw_type=raw_type,
        human_type=human_type(raw_type),
        flags=flags,
        section=section,
        description=description,
        default=_after_keyword('default', annotations.get('default', '')),
        min_value=minimum,
        max_value=maximum,
        since=_after_keyword('since', annotations.get('since', '')),
        deprecated=annotations.get('deprecated', ''),
        or_use=_after_keyword('or', annotations.get('or', '')),
        raw_line=line,
        block=line,
    )
    option.flags_human = _humanize_flags(flags, description, line)
    return option


def _finalize(option: FfmpegOption) -> None:
    wanted = option.default.strip().strip('"\'')
    marked = []
    for value, description, _ in option.choices:
        name, _, numeric = value.partition(' [')
        numeric = numeric.rstrip(']')
        is_default = bool(wanted) and wanted in (name, numeric)
        marked.append((value, description, is_default))
    option.choices = marked
    option.default_human = _humanize_default(option.default, option.choices)
    option.range_human = _range_human(
        option.min_value, option.max_value, option.raw_type)
    option.notes = '\n'.join(option.block.splitlines()[1:]).strip()


def _parse_lines(lines: list[str], section: str) -> tuple[list[FfmpegOption], list[str]]:
    options: list[FfmpegOption] = []
    notes: list[str] = []
    current: FfmpegOption | None = None
    indent = 0
    for line in lines:
        match = _OPT_WITH_FLAGS.match(line) or _OPT_PLAIN.match(line)
        if match:
            if current is not None:
                _finalize(current)
            current = _make_option(match, line, section)
            indent = len(line) - len(line.lstrip())
            options.append(current)
            continue
        if current is None:
            notes.append(line)
            continue
        choice = _CHOICE.match(line)
        if choice and (len(line) - len(line.lstrip())) > indent:
            name = choice.group('name')
            value = choice.group('value') or ''
            labelled = f'{name} [{value}]' if value and not _FLAG_TOKEN.fullmatch(value) else name
            current.choices.append((labelled, (choice.group('desc') or '').strip(), False))
        current.block += '\n' + line
    if current is not None:
        _finalize(current)
    return options, notes


def parse_sections(text: str) -> list[Section]:
    """Split a help dump into sections; empty sections are kept honestly."""
    sections: list[Section] = []
    current: Section | None = None
    for line in (text or '').splitlines():
        if _is_section_header(line):
            kind, component = _section_meta(line)
            current = Section(name=line.rstrip().rstrip(':').strip(),
                              header=line, kind=kind, component=component)
            sections.append(current)
            continue
        if current is None:
            current = Section(name='Preamble')
            sections.append(current)
        current.raw_lines.append(line)
    for section in sections:
        section.options, section.notes = _parse_lines(section.raw_lines, section.name)
    return sections


def parse_options(text: str) -> FfmpegHelp:
    """Parse a ``-h full`` or per-component dump, keeping unparsed lines too."""
    sections = parse_sections(text)
    options = [option for section in sections for option in section.options]
    return FfmpegHelp(options, sections)


def render_human(option: FfmpegOption) -> str:
    """One readable block; FFmpeg's own descriptions and section names stay verbatim."""
    lines = [f'{option.name} ({option.human_type})']
    lines.append('  What it does: ' + (option.description or
                                       'FFmpeg help gives no description for this option.'))
    if option.flags_human:
        lines.append('  When it applies: ' + ', '.join(option.flags_human))
    else:
        lines.append('  When it applies: no particular scope marked in FFmpeg help')
    lines.append('  Default: ' + (option.default_human or 'not stated'))
    if option.range_human and not option.range_human.startswith('no explicit limit'):
        lines.append('  Allowed values: ' + option.range_human)
    if option.choices:
        lines.append('  Choices:')
        for value, description, is_default in option.choices:
            suffix = ' — this is the default' if is_default else ''
            lines.append(f'    - {value}: {description}{suffix}' if description
                         else f'    - {value}{suffix}')
    if option.since:
        lines.append('  Available since: ' + option.since)
    if option.deprecated:
        lines.append('  Deprecated: ' + option.deprecated)
    if option.or_use:
        lines.append('  Alternative: ' + option.or_use)
    if option.notes:
        lines.append('  Extra FFmpeg notes (kept verbatim):')
        lines.extend('    ' + line for line in option.notes.splitlines() if line.strip())
    if option.section:
        lines.append('  Section: ' + option.section)
    return '\n'.join(lines)


def render_text(options: list[FfmpegOption]) -> str:
    """Render options as readable text, including notes carried by a FfmpegHelp."""
    blocks = [render_human(option) for option in options]
    notes = getattr(options, 'notes', None)
    if notes:
        kept = [note for note in notes if note.strip()]
        if kept:
            blocks.append('Other notes (kept verbatim):\n' + '\n'.join(kept))
    return '\n\n'.join(blocks) + ('\n' if blocks else '') or 'No options found.'


def _summarize_sections(sections: list[Section]) -> str:
    lines = ['FFmpeg options in plain language', '=' * 32,
             'Flag legend (what the letters in FFmpeg help mean):']
    lines.extend(_FLAG_LEGEND_TEXT)
    lines.append('')
    for section in sections:
        heading = 'Section: ' + section.name
        if section.kind:
            heading += f' (kind: {section.kind})'
        if section.component:
            heading += f' (component: {section.component})'
        lines.append(heading)
        if section.options:
            for option in section.options:
                lines.append(render_human(option))
                lines.append('')
        else:
            lines.append('  No individual options were listed in this section.')
            lines.append('')
    other = [note for section in sections for note in section.notes]
    legends = [legend for note in other
               if (legend := humanize_legend(note))]
    names = [note for note in other if _is_name_list_line(note)]
    untouched = [note for note in other
                 if note.strip() and not humanize_legend(note)
                 and not _is_name_list_line(note)]
    if legends:
        lines.append('Legend in plain language:')
        lines.append('-' * 28)
        lines.extend('  - ' + legend for legend in legends)
        lines.append('')
    if names:
        lines.append('Names FFmpeg lists (each entry is a name followed by '
                     "FFmpeg's short description, kept verbatim):")
        lines.append('-' * 28)
        lines.extend('  - ' + name.strip() for name in names)
        lines.append('')
    if untouched:
        lines.append('Other notes (kept verbatim):')
        lines.append('-' * 28)
        lines.extend(untouched)
    return '\n'.join(lines)


def summarize(text: str) -> str:
    """Replace a raw help dump with a readable listing, keeping all other lines."""
    return _summarize_sections(parse_sections(text))


def search_options(options: list[FfmpegOption], query: str):
    """Return the options whose structured fields match every query term."""
    terms = (query or '').casefold().split()
    if not terms:
        return list(options)
    result = []
    for option in options:
        haystack = ' '.join([
            option.name, option.raw_type, option.human_type, option.description,
            option.default, option.default_human, option.section, option.flags,
            option.flags_text, option.min_value, option.max_value, option.since,
            option.deprecated, option.or_use,
            ' '.join(f'{value} {desc}' for value, desc, _ in option.choices),
        ]).casefold()
        if all(term in haystack for term in terms):
            result.append(option)
    return result


def from_ffmpeg(executable: str = 'ffmpeg', section: str | None = None,
                component: str | None = None) -> FfmpegHelp:
    """Read options from FFmpeg; keep sections and unparsed lines as well.

    The result is a list of options, so GTK callers can iterate it directly;
    ``.sections`` and ``.notes`` preserve anything that was not an option.
    """
    args = ['-h', 'full']
    if component:
        kind = _KIND_BY_SECTION.get(section or '', '')
        if not kind:
            raise ValueError('Name a section (Encoders, Decoders, Filters, Muxers, '
                             'Demuxers, Bitstream filters) when reading a component')
        if not re.fullmatch(r'[A-Za-z0-9_]+', component):
            raise ValueError('Invalid component name; use a name from the catalog')
        args = ['-h', f'{kind}={component}']
    try:
        result = subprocess.run(
            [executable, '-hide_banner', *args], capture_output=True, text=True,
            encoding='utf-8', errors='replace', timeout=30,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except OSError as exc:
        raise RuntimeError(f'Could not run {executable}: {exc}') from exc
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout)[-2000:])
    return parse_options((result.stdout + '\n' + result.stderr).strip())
