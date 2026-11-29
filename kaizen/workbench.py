"""Expert FFmpeg jobs: exact argument arrays, no shell evaluation."""
import json
import subprocess
import threading


def parse_arguments(text):
    args=json.loads(text)
    if not isinstance(args,list) or not all(isinstance(a,str) and '\0' not in a for a in args):
        raise ValueError('Arguments must be a JSON array of strings without null characters.')
    if not args: raise ValueError('Add FFmpeg arguments before running.')
    return args


def execute(executable,args,on_line,stop):
    with subprocess.Popen([executable,'-nostdin',*args],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
            text=True,encoding='utf-8',errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as child:
        def cancel():
            while child.poll() is None:
                if stop.wait(.2):
                    child.terminate()
                    try: child.wait(timeout=5)
                    except subprocess.TimeoutExpired: child.kill()
                    return
        watcher=threading.Thread(target=cancel,daemon=True); watcher.start()
        try:
            for line in child.stdout: on_line(line)
            return child.wait()
        finally:
            if child.poll() is None: child.terminate(); child.wait()
            watcher.join(timeout=6)


def build_workbench(executable):
    from gi.repository import Gtk, GLib
    import queue
    page=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=16,margin_top=24,margin_bottom=24,margin_start=24,margin_end=24)
    title=Gtk.Label(label='FFmpeg workbench',xalign=0); title.add_css_class('title-1'); page.append(title)
    page.append(Gtk.Label(label='Run any operation supported by your FFmpeg installation. Arguments run directly without a shell. These expert jobs can write files or stream to the destinations you specify; they bypass the guided queue and quality checks.',wrap=True,xalign=0))
    page.append(Gtk.Label(label='Arguments · JSON array, excluding the ffmpeg executable',xalign=0))
    editor=Gtk.TextView(monospace=True,wrap_mode=Gtk.WrapMode.WORD_CHAR)
    editor.get_buffer().set_text('["-hide_banner", "-version"]')
    edit_scroll=Gtk.ScrolledWindow(min_content_height=140); edit_scroll.set_child(editor); page.append(edit_scroll)
    preview=Gtk.Label(xalign=0,wrap=True,selectable=True); page.append(preview)
    status=Gtk.Label(label='Ready',xalign=0,wrap=True); page.append(status)
    actions=Gtk.Box(spacing=12); run=Gtk.Button(label='Run FFmpeg'); run.add_css_class('suggested-action'); cancel=Gtk.Button(label='Stop job',sensitive=False)
    actions.append(run); actions.append(cancel); page.append(actions)
    output=Gtk.TextView(editable=False,monospace=True,wrap_mode=Gtk.WrapMode.WORD_CHAR)
    logs=Gtk.ScrolledWindow(vexpand=True,min_content_height=180); logs.set_child(output); page.append(logs)
    events=queue.Queue(maxsize=500); stop=threading.Event(); state={'busy':False,'thread':None}
    def arguments():
        buf=editor.get_buffer(); return parse_arguments(buf.get_text(buf.get_start_iter(),buf.get_end_iter(),True))
    def validate(*_):
        try: preview.set_text(subprocess.list2cmdline([executable,*arguments()])); run.set_sensitive(not state['busy'])
        except (ValueError,TypeError) as exc: preview.set_text(str(exc)); run.set_sensitive(False)
    editor.get_buffer().connect('changed',validate)
    def poll():
        for _ in range(100):
            try: kind,value=events.get_nowait()
            except queue.Empty: break
            if kind=='line':
                buf=output.get_buffer(); buf.insert(buf.get_end_iter(),value)
                if buf.get_char_count()>100000: buf.delete(buf.get_start_iter(),buf.get_iter_at_offset(50000))
            else:
                state['busy']=False; editor.set_editable(True); cancel.set_sensitive(False)
                status.set_text(value); validate()
        return True
    GLib.timeout_add(100,poll)
    def start(*_):
        if state['busy']: return
        try: args=arguments()
        except ValueError as exc: status.set_text(str(exc)); return
        state['busy']=True; stop.clear(); run.set_sensitive(False); cancel.set_sensitive(True); editor.set_editable(False)
        output.get_buffer().set_text(''); status.set_text('FFmpeg is running…')
        def line(value):
            try: events.put_nowait(('line',value))
            except queue.Full: pass
        def work():
            try: code=execute(executable,args,line,stop); result=f'Job stopped · exit {code}' if stop.is_set() else f'Job finished · exit {code}'
            except Exception as exc: result='Job failed: '+str(exc)
            events.put(('done',result))
        state['thread']=threading.Thread(target=work,daemon=False); state['thread'].start()
    state['set_arguments'] = lambda args: editor.get_buffer().set_text(json.dumps(args, indent=2))
    run.connect('clicked',start); cancel.connect('clicked',lambda *_: stop.set()); validate()
    return page,state
