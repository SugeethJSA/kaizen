"""Runtime device enumeration and protocol job helpers."""
import re
import subprocess


def list_directshow(executable='ffmpeg'):
    result=subprocess.run([executable,'-hide_banner','-list_devices','true','-f','dshow','-i','dummy'],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=20,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    devices=[]
    for line in result.stderr.splitlines():
        match=re.search(r'"(.+?)"\s+\((video|audio)\)',line)
        if match: devices.append({'name':match[1],'type':match[2]})
    return devices,result.stderr


def build_capture_stream(executable,review):
    from gi.repository import Gtk,Adw,GLib
    import threading
    page=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=16,margin_top=24,margin_bottom=24,margin_start=24,margin_end=24)
    title=Gtk.Label(label='Capture & streaming',xalign=0); title.add_css_class('title-1'); page.append(title)
    page.append(Gtk.Label(label='Discover devices without activating them. Capture and transmission begin only when you run the reviewed workbench job.',xalign=0,wrap=True))
    group=Adw.PreferencesGroup(title='Windows capture')
    kind=Adw.ComboRow(title='Source',model=Gtk.StringList.new(['Desktop','DirectShow video','DirectShow audio']))
    device=Adw.ComboRow(title='Discovered device',model=Gtk.StringList.new([]))
    destination=Adw.EntryRow(title='Recording file · Matroska recommended')
    group.add(kind); group.add(device); group.add(destination); page.append(group)
    status=Gtk.Label(xalign=0,wrap=True); page.append(status)
    load=Gtk.Button(label='Enumerate capture devices',halign=Gtk.Align.START); page.append(load)
    diagnostics=Gtk.TextView(editable=False,monospace=True,wrap_mode=Gtk.WrapMode.WORD_CHAR)
    scroll=Gtk.ScrolledWindow(min_content_height=120); scroll.set_child(diagnostics); page.append(scroll)
    state={'devices':[]}
    def devices_ready(devices,text):
        state['devices']=devices; device.set_model(Gtk.StringList.new([d['type']+': '+d['name'] for d in devices]))
        load.set_sensitive(True); status.set_text(f'{len(devices)} device(s) listed; none activated.'); diagnostics.get_buffer().set_text(text); return False
    def enumerate_devices(*_):
        load.set_sensitive(False)
        def work():
            try: devices,text=list_directshow(executable)
            except Exception as exc: devices=[]; text=str(exc)
            GLib.idle_add(devices_ready,devices,text)
        threading.Thread(target=work,daemon=True).start()
    load.connect('clicked',enumerate_devices)
    capture=Gtk.Button(label='Review recording job',halign=Gtk.Align.START); page.append(capture)
    def capture_job(*_):
        output=destination.get_text().strip()
        if not output: status.set_text('Choose a recording filename.'); return
        if kind.get_selected()==0: args=['-f','gdigrab','-framerate','30','-i','desktop','-c:v','libx264',output]
        else:
            index=device.get_selected()
            if index>=len(state['devices']): status.set_text('Enumerate and choose a capture device first.'); return
            selected=state['devices'][index]; expected='video' if kind.get_selected()==1 else 'audio'
            if selected['type']!=expected: status.set_text('Choose a device matching the source type.'); return
            args=['-f','dshow','-i',expected+'='+selected['name']]
            args+=['-c:v','libx264'] if expected=='video' else ['-c:a','aac']
            args+=[output]
        review(args)
    capture.connect('clicked',capture_job)
    stream_group=Adw.PreferencesGroup(title='Streaming')
    source=Adw.EntryRow(title='Input media')
    url=Adw.EntryRow(title='Destination URL or local playlist')
    protocol=Adw.ComboRow(title='Output',model=Gtk.StringList.new(['RTMP / FLV','UDP / MPEG-TS','SRT / MPEG-TS','HLS playlist']))
    for row in (source,url,protocol): stream_group.add(row)
    page.append(stream_group)
    send=Gtk.Button(label='Review streaming job',halign=Gtk.Align.END); page.append(send)
    def stream_job(*_):
        if not source.get_text().strip() or not url.get_text().strip(): status.set_text('Enter streaming input and destination.'); return
        formats=['flv','mpegts','mpegts','hls']
        args=['-re','-i',source.get_text(),'-c:v','libx264','-c:a','aac','-f',formats[protocol.get_selected()]]
        if protocol.get_selected()==3: args+=['-hls_time','6']
        review(args+[url.get_text()])
    send.connect('clicked',stream_job)
    return page
