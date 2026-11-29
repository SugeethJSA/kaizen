"""Parsing tests use real-format sample text; the only live test is opt-in."""
from __future__ import annotations

import shutil

import pytest

from kaizen.ffmpeg_options import (
    FfmpegOption,
    from_ffmpeg,
    human_type,
    humanize_legend,
    parse_options,
    parse_sections,
    render_human,
    render_text,
    search_options,
    summarize,
)

# Copied from the shape of real `ffmpeg -hide_banner -h full` output.
AVOPTIONS_SAMPLE = """\
AVCodecContext AVOptions:
  -b                 <int64>      E..VA...... set bitrate (in bits/s) (from 0 to I64_MAX) (default 200000)
  -strict            <int>        ED.VA...... how strictly to follow the standards (from INT_MIN to INT_MAX) (default normal)
     very            2            ED.VA...... strictly conform to a older more strict version of the spec or reference software
     strict          1            ED.VA...... strictly conform to all the things in the spec no matter what the consequences
     normal          0            ED.VA......
     unofficial      -1           ED.VA...... allow unofficial extensions
  -flags             <flags>      ED.VAS..... (default 0)
     unaligned                    .D.V....... allow decoders to produce unaligned output
     mv4                          E..V....... use four motion vectors per macroblock (MPEG-4)
  -f_strict          <int>        ED......... how strictly to follow the standards (deprecated; use strict, save via avconv) (from INT_MIN to INT_MAX) (default normal)
"""

TOP_LEVEL_SAMPLE = """\
Getting help:
    -h      -- print basic options

Global options (affect whole program instead of just one file):
-v <loglevel>       set logging level
-y                  overwrite output files
-c[:<stream_spec>] <codec>  select encoder/decoder ('copy' to copy stream without reencoding)
"""

FILTER_SAMPLE = """\
scale AVOptions:
   w                 <string>     ..FV.....T. Output video width
   flags             <string>     ..FV....... Flags to pass to libswscale (default "")
   in_color_matrix   <int>        ..FV....... set input YCbCr type (from -1 to 17) (default auto)
     auto            -1           ..FV.......
     bt709           1            ..FV.......
"""

LEGEND_SAMPLE = """\
Filters:
  T.. = Timeline support
  .S. = Slice threading
  A = Audio input/output
  V = Video input/output
"""


@pytest.mark.parametrize('raw, readable', [
    ('<int>', 'integer'), ('<int64>', '64-bit integer'),
    ('<flags>', 'bitmask (combine values)'), ('<float>', 'decimal number'),
    ('<double>', 'decimal number'), ('<string>', 'text'),
    ('<bool>', 'boolean (true/false)'), ('<boolean>', 'boolean (true/false)'),
    ('<duration>', 'time duration'), ('<image_size>', 'WIDTHxHEIGHT'),
    ('<pix_fmt>', 'pixel format'), ('<sample_fmt>', 'sample format'),
    ('<video_rate>', 'frame rate'), ('<rational>', 'ratio'),
    ('<color>', 'color'), ('<channel_layout>', 'channel layout'),
    ('<dictionary>', 'key=value list'), ('<binary>', 'binary data'),
    ('<const>', 'enum constant'),
])
def test_human_type_mapping(raw, readable):
    assert human_type(raw) == readable


def test_unknown_type_is_kept_verbatim():
    assert human_type('<loglevel>') == '<loglevel>'


def test_parse_avoptions_flags_range_default_and_choices():
    options = parse_options(AVOPTIONS_SAMPLE)
    assert [option.name for option in options] == [
        '-b', '-strict', '-flags', '-f_strict']

    bitrate = options[0]
    assert bitrate.raw_type == '<int64>'
    assert bitrate.human_type == '64-bit integer'
    assert bitrate.flags == 'E..VA......'
    assert bitrate.flags_human == [
        'applies to encoding', 'applies to video', 'applies to audio']
    assert bitrate.description == 'set bitrate (in bits/s)'
    assert bitrate.min_value == '0'
    assert bitrate.max_value == 'I64_MAX'
    assert bitrate.default == '200000'
    assert 'largest 64-bit integer (I64_MAX)' in bitrate.range_human
    assert bitrate.raw_line.startswith('  -b')

    strict = options[1]
    assert [value for value, _, _ in strict.choices] == [
        'very [2]', 'strict [1]', 'normal [0]', 'unofficial [-1]']
    assert [is_default for _, _, is_default in strict.choices] == [
        False, False, True, False]
    assert strict.default_human == 'normal (named normal here)'

    flags = options[2]
    assert [value for value, _, _ in flags.choices] == ['unaligned', 'mv4']
    assert 'bitmask (combine values)' in render_human(flags)

    deprecated = options[3]
    assert 'deprecated; use strict' in deprecated.deprecated
    assert deprecated.description == 'how strictly to follow the standards'


def test_parse_top_level_options_without_flag_column():
    options = parse_options(TOP_LEVEL_SAMPLE)
    assert [option.name for option in options] == [
        '-h', '-v', '-y', '-c[:<stream_spec>]']
    assert options[0].section == 'Getting help'
    assert options[1].section.startswith('Global options')
    assert options[1].raw_type == '<loglevel>'
    assert options[1].human_type == '<loglevel>'
    assert options[2].raw_type == ''
    assert options[2].description == 'overwrite output files'


def test_parse_filter_options_and_timeline_flag():
    options = parse_options(FILTER_SAMPLE)
    assert options[0].section == 'scale AVOptions'
    assert options[0].flags_human == [
        'applies to filtering', 'applies to video', 'can be changed while running']
    assert options[1].default_human == 'empty text'
    assert [value for value, _, _ in options[2].choices] == [
        'auto [-1]', 'bt709 [1]']
    assert options[2].choices[0][2] is True


def test_sections_include_empty_blocks_and_preamble():
    text = 'Universal media converter\nusage: ffmpeg [options]\n\n' \
           'Getting help:\n  -h <topic>  show help\n\nEmpty section:\n'
    sections = parse_sections(text)
    assert [section.name for section in sections] == [
        'Preamble', 'Getting help', 'Empty section']
    assert len(sections[1].options) == 1
    assert sections[2].options == []
    assert sections[2].notes == []


def test_render_human_is_plain_language():
    option = parse_options(AVOPTIONS_SAMPLE)[0]
    rendered = render_human(option)
    assert rendered.startswith('-b (64-bit integer)')
    assert 'What it does: set bitrate (in bits/s)' in rendered
    assert 'When it applies: applies to encoding, applies to video' in rendered
    assert 'Default: 200000' in rendered
    assert 'Allowed values: from 0 to largest 64-bit integer (I64_MAX)' in rendered
    assert 'Section: AVCodecContext AVOptions' in rendered


def test_render_text_and_search():
    options = parse_options(AVOPTIONS_SAMPLE)
    text = render_text(options)
    assert text.count('What it does:') == len(options)
    assert search_options(options, 'bitrate') == [options[0]]
    assert search_options(options, 'bitrate encoding') == [options[0]]
    assert search_options(options, '') == options
    assert search_options(options, 'no-such-thing') == []


def test_summarize_keeps_non_option_lines_and_humanizes_legend():
    text = LEGEND_SAMPLE + '\nA free-form note from FFmpeg.\n\n' \
           'scale AVOptions:\n   w <string>  ..FV.....T. Output video width\n'
    summary = summarize(text)
    assert 'Other notes (kept verbatim):' in summary
    assert 'A free-form note from FFmpeg.' in summary
    assert 'Legend in plain language:' in summary
    assert 'Timeline support (code T..: timeline/runtime)' in summary
    assert 'Output video width' in summary
    assert humanize_legend('not a legend line') == ''


def test_summarize_explains_name_lists_and_skips_blank_notes():
    text = 'Encoders:\n ------\n V....D libx265           libx265 H.265 / HEVC (codec hevc)\n\n'
    summary = summarize(text)
    assert 'Names FFmpeg lists' in summary
    assert 'V....D libx265' in summary
    other = [line.strip() for line in
             summary.split('Other notes (kept verbatim):')[-1].splitlines()]
    assert '------' in other  # FFmpeg's list divider stays verbatim
    assert not any(line.startswith('V....D') for line in other)
    assert '\n\n\n' not in summary


def test_ffmpeghelp_keeps_notes_and_search_finds_them():
    parsed = parse_options('Odd section:\n  -x <int> E..V....... an option (default 1)\n'
                           'A stray line from FFmpeg.\n')
    assert isinstance(parsed.notes, list)
    assert 'A stray line from FFmpeg.' in parsed[0].notes
    assert 'A stray line from FFmpeg.' in render_text(parsed)
    assert parsed.search('stray').notes == []
    assert len(parsed.search('option')) == 1


def test_malformed_lines_do_not_crash_and_stay_raw():
    text = 'Odd section:\n  -x <int> ED..V...... broken (default \n' \
           '  no flags here at all\n  -y totally unstructured\n'
    options = parse_options(text)
    assert [option.name for option in options] == ['-x', '-y']
    assert all(isinstance(option, FfmpegOption) for option in options)
    assert options[0].raw_line.endswith('broken (default ')
    assert 'no flags here at all' in options[0].block
    assert 'Default: not stated' in render_human(options[0])


def test_from_ffmpeg_rejects_bad_component_requests():
    with pytest.raises(ValueError):
        from_ffmpeg(section=None, component='libx265')
    with pytest.raises(ValueError):
        from_ffmpeg(section='Encoders', component='bad name')


def _live_component(section: str, component: str):
    try:
        return from_ffmpeg(section=section, component=component)
    except RuntimeError as exc:
        pytest.skip(f'{component} is not in the installed FFmpeg build: {exc}')


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='ffmpeg not installed')
def test_real_ffmpeg_full_help_is_structured_and_keeps_notes():
    help_data = from_ffmpeg()
    assert len(help_data) >= 1000, 'a full help dump should contain thousands of options'
    assert len(help_data.sections) >= 50
    rendered = render_text(help_data)
    assert 'What it does:' in rendered
    assert 'Default:' in rendered
    assert 'Allowed values:' in rendered
    assert all(option.raw_line for option in help_data[:100])
    # Banner/usage lines are not options and must survive the live path.
    assert help_data.notes
    assert any('usage:' in note for note in help_data.notes)
    summary = help_data.summarize()
    assert 'Section:' in summary
    assert 'Other notes (kept verbatim):' in summary
    assert any('usage:' in line for line in summary.splitlines())


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='ffmpeg not installed')
def test_real_component_help_encoder_and_filter():
    encoder = _live_component('Encoders', 'libx265')
    assert len(encoder) >= 1
    assert any('crf' in option.name for option in encoder)
    assert any('Default:' in render_human(option) for option in encoder)
    assert encoder.sections

    filt = _live_component('Filters', 'scale')
    assert len(filt) >= 10
    assert any('color_matrix' in option.name for option in filt)
    assert any('applies to filtering' in option.flags_human for option in filt)
    assert filt.sections


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='ffmpeg not installed')
def test_live_unparsed_lines_survive_component_help():
    encoder = _live_component('Encoders', 'libx265')
    notes = encoder.notes
    assert any('capabilities' in note.casefold() for note in notes)
    assert 'Other notes (kept verbatim):' in render_text(encoder)
    assert 'capabilities' in encoder.summarize().casefold()
