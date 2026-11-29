"""GTK interface to FFmpeg's installed capabilities, shown in plain language."""
import threading

from .capabilities import SECTIONS, help_for, search
from .ffmpeg_options import render_text

# Plain-language labels for FFmpeg's terse section names. The keys are the
# SECTIONS keys, so the dropdown can show readable text without losing the
# command that actually gets run.
_SECTION_LABELS = {
    'All options': 'All options — every setting in this FFmpeg build',
    'Encoders': 'Encoders — ways to compress video/audio',
    'Decoders': 'Decoders — ways to read compressed video/audio',
    'Filters': 'Filters — effects and transformations',
    'Formats': 'Formats — container formats FFmpeg recognises',
    'Muxers': 'Muxers — write video/audio into containers',
    'Demuxers': 'Demuxers — read video/audio from containers',
    'Protocols': 'Protocols — sources and destinations (files, network, devices)',
    'Devices': 'Devices — capture and output hardware FFmpeg can see',
    'Pixel formats': 'Pixel formats — how picture colours are stored',
    'Sample formats': 'Sample formats — how audio samples are stored',
    'Channel layouts': 'Channel layouts — speaker arrangements',
    'Hardware acceleration': 'Hardware acceleration — device APIs (needs compatible hardware)',
    'Bitstream filters': 'Bitstream filters — change compressed data without re-encoding',
    'Build information': 'Build information — version and enabled features',
}


def _verbatim(help_data):
    """Exactly what FFmpeg printed, including section header lines.

    ``parse_sections`` keeps a header only in ``Section.header`` and leaves it
    out of ``raw_lines``, so both fields are needed to reproduce the original
    text for plain sections and for component help alike.
    """
    lines=[]
    for section in help_data.sections:
        if section.header:
            lines.append(section.header)
        lines.extend(section.raw_lines)
    return '\n'.join(lines)


def _count_notes(help_data):
    """Verbatim lines kept by the parser: section notes plus option notes."""
    kept=[note for note in help_data.notes if note.strip()]
    for option in help_data:
        kept.extend(line for line in option.notes.splitlines() if line.strip())
    return len(kept)


def build_catalog(executable):
    from gi.repository import Gtk, Adw, GLib
    names = list(SECTIONS)
    page=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=16,
        margin_top=24,margin_bottom=24,margin_start=24,margin_end=24)
    title=Gtk.Label(label='FFmpeg capabilities',xalign=0); title.add_css_class('title-1'); page.append(title)
    hint=Gtk.Label(label='Explore the features in your installed FFmpeg build. '
        'Options are shown in plain language; lines FFmpeg prints that cannot be '
        'parsed are kept verbatim. Listed hardware features still require '
        'compatible devices and drivers.',xalign=0,wrap=True)
    page.append(hint)
    section=Gtk.DropDown.new_from_strings([_SECTION_LABELS.get(n,n) for n in names]); page.append(section)
    query=Gtk.SearchEntry(placeholder_text='Search options and descriptions'); page.append(query)
    detail=Adw.EntryRow(title='Component name',text='')
    detail.set_tooltip_text('Optional: enter an encoder, decoder, filter, muxer, demuxer or bitstream filter name to read its options in plain language.')
    group=Adw.PreferencesGroup(); group.add(detail); page.append(group)
    verbatim=Gtk.CheckButton(label='Verbatim FFmpeg output')
    verbatim.set_tooltip_text('Show the original FFmpeg text exactly as printed, including section headers; search still filters the raw lines.')
    page.append(verbatim)
    load=Gtk.Button(label='Load installed features',halign=Gtk.Align.START); page.append(load)
    status=Gtk.Label(label='Choose a section to explore.',xalign=0,wrap=True); page.append(status)
    text=Gtk.TextView(editable=False,wrap_mode=Gtk.WrapMode.WORD_CHAR)
    scroll=Gtk.ScrolledWindow(vexpand=True,min_content_height=240); scroll.set_child(text); page.append(scroll)
    cache={'generation':0,'help':None,'raw':'','error':'','loading':False}

    def render(*_):
        if cache['loading']:
            return  # keep the in-progress status; never show the previous load
        search_text=query.get_text().strip()
        help_data=cache['help']
        if cache['error']:
            body=summary=cache['error']
        elif help_data is None:
            body=summary='Choose a section and load its features.'
        elif verbatim.get_active():
            text.set_monospace(True)
            body=search(cache['raw'],search_text)
            total=len([line for line in cache['raw'].splitlines() if line.strip()])
            if not search_text:
                shown=total
            elif body=='No matching options in this section.':
                shown=0
            else:
                shown=len([line for line in body.splitlines() if line.strip()])
            summary=(f'Verbatim output from {executable}: {shown} of {total} lines shown; '
                     f'{len(help_data)} options, {_count_notes(help_data)} notes kept verbatim')
        else:
            text.set_monospace(False)
            if search_text:
                matched=help_data.search(search_text)
                body=render_text(matched)
                if not len(matched) and not matched.notes:
                    body='No matching options in this section.'
                summary=(f'Loaded from {executable}: {len(matched)} of {len(help_data)} options, '
                         f'{_count_notes(matched)} of {_count_notes(help_data)} notes kept verbatim '
                         f'match "{search_text}"')
            else:
                body=help_data.summarize()
                summary=(f'Loaded from {executable}: {len(help_data)} options, '
                         f'{_count_notes(help_data)} notes kept verbatim')
        text.get_buffer().set_text(body)
        status.set_text(summary)

    def finish(generation,help_data,raw,error):
        if generation!=cache['generation']: return False
        cache['help']=help_data; cache['raw']=raw; cache['error']=error
        cache['loading']=False
        render(); load.set_sensitive(True)
        return False

    def request(*_):
        cache['generation']+=1; generation=cache['generation']
        cache['loading']=True
        cache['help']=None; cache['raw']=''; cache['error']=''
        name=names[section.get_selected()]; component=detail.get_text().strip()
        load.set_sensitive(False)
        text.get_buffer().set_text('')
        status.set_text(f'Reading installed FFmpeg {name}…')
        def work():
            try:
                help_data=help_for(executable,name,component)
                raw=_verbatim(help_data)
                error=''
            except Exception as exc:
                help_data=None; raw=''
                error='Could not read features: '+str(exc)
            GLib.idle_add(finish,generation,help_data,raw,error)
        threading.Thread(target=work,daemon=True).start()

    query.connect('search-changed',render)
    verbatim.connect('toggled',render)
    load.connect('clicked',request)
    return page
