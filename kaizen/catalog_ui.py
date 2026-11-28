"""GTK interface to FFmpeg's installed capabilities."""
import threading
from .capabilities import SECTIONS, discover, search


def build_catalog(executable):
    from gi.repository import Gtk, Adw, GLib
    page=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=16,
        margin_top=24,margin_bottom=24,margin_start=24,margin_end=24)
    title=Gtk.Label(label='FFmpeg capabilities',xalign=0); title.add_css_class('title-1'); page.append(title)
    hint=Gtk.Label(label='Explore the features in your installed FFmpeg build. Listed hardware features still require compatible devices and drivers.',xalign=0,wrap=True)
    page.append(hint)
    section=Gtk.DropDown.new_from_strings(list(SECTIONS)); page.append(section)
    query=Gtk.SearchEntry(placeholder_text='Search options and descriptions'); page.append(query)
    detail=Adw.EntryRow(title='Component name',text='')
    detail.set_tooltip_text('Optional: enter an encoder, decoder, filter, muxer, demuxer or bitstream filter name to read its options.')
    group=Adw.PreferencesGroup(); group.add(detail); page.append(group)
    load=Gtk.Button(label='Load installed features',halign=Gtk.Align.START); page.append(load)
    status=Gtk.Label(label='Choose a section to explore.',xalign=0,wrap=True); page.append(status)
    text=Gtk.TextView(editable=False,monospace=True,wrap_mode=Gtk.WrapMode.WORD_CHAR)
    scroll=Gtk.ScrolledWindow(vexpand=True,min_content_height=240); scroll.set_child(text); page.append(scroll)
    cache={'text':'','generation':0}
    def render(*_): text.get_buffer().set_text(search(cache['text'],query.get_text()))
    query.connect('search-changed',render)
    def finish(generation,result):
        if generation!=cache['generation']: return False
        cache['text']=result; render(); load.set_sensitive(True); status.set_text('Loaded from '+executable)
        return False
    def request(*_):
        cache['generation']+=1; generation=cache['generation']
        name=section.get_selected_item().get_string(); component=detail.get_text().strip()
        load.set_sensitive(False); status.set_text('Reading installed FFmpeg…')
        def work():
            try: result=discover(executable,name,component)
            except Exception as exc: result='Could not read features: '+str(exc)
            GLib.idle_add(finish,generation,result)
        threading.Thread(target=work,daemon=True).start()
    load.connect('clicked',request)
    return page
