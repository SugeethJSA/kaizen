"""Read-only FFprobe inspection and scoped metadata job generation."""
import json
import os
from pathlib import Path
import subprocess


def inspect_media(executable,path):
    if not path.strip(): raise ValueError('Choose media to inspect.')
    result=subprocess.run([executable,'-v','error','-show_format','-show_streams','-show_chapters','-of','json',path],
        capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=60,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if result.returncode: raise RuntimeError(result.stderr.strip() or 'FFprobe failed')
    return json.loads(result.stdout)


def metadata_job(source,destination,changes,remove_existing=False):
    if not source.strip() or not destination.strip(): raise ValueError('Choose input and output locations.')
    same_location = source == destination
    if '://' not in source and '://' not in destination:
        same_location = os.path.normcase(str(Path(source).resolve())) == os.path.normcase(str(Path(destination).resolve()))
    if same_location: raise ValueError('Choose a different output; originals are preserved.')
    args=['-hide_banner','-i',source,'-map','0','-c','copy']
    if remove_existing: args+=['-map_metadata','-1']
    for scope,key,value in changes:
        if not key or '=' in key or '\0' in key or '\0' in value: raise ValueError('Metadata keys must be nonempty and cannot contain = or null characters.')
        if scope!='container' and (not isinstance(scope,int) or scope<0): raise ValueError('Invalid stream index')
        args+=['-metadata' if scope=='container' else f'-metadata:s:{scope}',key+'='+value]
    return args+[destination]


def build_inspection(ffprobe,review):
    from gi.repository import Gtk,Adw,Gio,GLib
    import threading
    page=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=16,margin_top=24,margin_bottom=24,margin_start=24,margin_end=24)
    heading=Gtk.Label(label='Inspect media & metadata',xalign=0); heading.add_css_class('title-1'); page.append(heading)
    group=Adw.PreferencesGroup(title='Read-only media inspection')
    source=Adw.EntryRow(title='Input file or URL'); group.add(source); page.append(group)
    choose=Gtk.Button(label='Choose local media',halign=Gtk.Align.START); page.append(choose)
    def choose_file(*_):
        dialog=Gtk.FileChooserNative(title='Inspect media',transient_for=page.get_root(),action=Gtk.FileChooserAction.OPEN,accept_label='Choose',cancel_label='Cancel')
        def response(dialog,code):
            if code==Gtk.ResponseType.ACCEPT and dialog.get_file() and dialog.get_file().get_path(): source.set_text(dialog.get_file().get_path())
            dialog.destroy()
        dialog.connect('response',response); dialog.show(); source._dialog=dialog
    choose.connect('clicked',choose_file)
    load=Gtk.Button(label='Inspect',halign=Gtk.Align.START); page.append(load)
    category=Gtk.DropDown.new_from_strings(['Summary','Format','Streams','Chapters']); page.append(category)
    output=Gtk.TextView(editable=False,monospace=True,wrap_mode=Gtk.WrapMode.WORD_CHAR)
    scroll=Gtk.ScrolledWindow(min_content_height=220,vexpand=True); scroll.set_child(output); page.append(scroll)
    state={'data':{}}
    status=Gtk.Label(xalign=0,wrap=True); page.append(status)
    def render(*_):
        data=state['data']; section=category.get_selected_item().get_string()
        value=({'stream_count':len(data.get('streams',[])),'chapter_count':len(data.get('chapters',[])),
                'duration':data.get('format',{}).get('duration'),'format':data.get('format',{}).get('format_name'),'tags':data.get('format',{}).get('tags',{})}
               if section=='Summary' else data.get(section.lower(),{}))
        output.get_buffer().set_text(json.dumps(value,indent=2,ensure_ascii=False))
    category.connect('notify::selected',render)
    def loaded(data,error):
        load.set_sensitive(True); state['data']=data; render(); status.set_text(error or 'Inspection complete. Original media was not changed.'); return False
    def inspect(*_):
        path=source.get_text(); load.set_sensitive(False); status.set_text('Reading stream information…')
        def work():
            try: data=inspect_media(ffprobe,path); error=''
            except Exception as exc: data={}; error=str(exc)
            GLib.idle_add(loaded,data,error)
        threading.Thread(target=work,daemon=True).start()
    load.connect('clicked',inspect)
    metadata=Adw.PreferencesGroup(title='Metadata changes',description='An empty value removes that tag. Stream indices are from the inspection above.')
    destination=Adw.EntryRow(title='Output file'); metadata.add(destination)
    remove=Adw.SwitchRow(title='Remove inherited container metadata'); metadata.add(remove); page.append(metadata)
    changes=[]
    def add_tag(*_):
        block=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=6,margin_bottom=12)
        enabled=Gtk.CheckButton(label='Apply tag change',active=True)
        scope=Gtk.DropDown.new_from_strings(['Container','Stream'])
        index=Gtk.SpinButton.new_with_range(0,10000,1); index.set_tooltip_text('Absolute stream index')
        key=Gtk.Entry(placeholder_text='Tag name, e.g. title'); value=Gtk.Entry(placeholder_text='Value; empty removes tag')
        for child in (enabled,scope,index,key,value): block.append(child)
        metadata.add(block); changes.append((enabled,scope,index,key,value))
    add=Gtk.Button(label='Add tag change',halign=Gtk.Align.START); add.connect('clicked',add_tag); page.append(add)
    build=Gtk.Button(label='Review metadata job',halign=Gtk.Align.END); build.add_css_class('suggested-action'); page.append(build)
    def compose(*_):
        try:
            tags=[('container' if scope.get_selected()==0 else int(index.get_value()),key.get_text(),value.get_text()) for enabled,scope,index,key,value in changes if enabled.get_active()]
            review(metadata_job(source.get_text(),destination.get_text(),tags,remove.get_active()))
        except ValueError as exc: status.set_text(str(exc))
    build.connect('clicked',compose)
    return page
