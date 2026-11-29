"""Expert FFmpeg jobs: exact argument arrays, no shell evaluation."""
import json
import subprocess
import threading
from contextlib import ExitStack
from pathlib import Path


def parse_arguments(text):
    args=json.loads(text)
    if not isinstance(args,list) or not all(isinstance(a,str) and '\0' not in a for a in args):
        raise ValueError('Arguments must be a JSON array of strings without null characters.')
    if not args: raise ValueError('Add FFmpeg arguments before running.')
    return args


def execute(executable,args,on_line,stop,stdin_path=None,stdout_path=None):
    if stdin_path and stdout_path and Path(stdin_path).resolve()==Path(stdout_path).resolve():
        raise ValueError('Media input and output files must be different.')
    with ExitStack() as resources:
        stdin = resources.enter_context(open(stdin_path,'rb')) if stdin_path else subprocess.PIPE
        stdout = resources.enter_context(open(stdout_path,'xb')) if stdout_path else subprocess.PIPE
        return _execute_process(executable,args,on_line,stop,stdin,stdout,bool(stdout_path))


def _execute_process(executable,args,on_line,stop,stdin,stdout,binary_output):
    with subprocess.Popen([executable,*(['-nostdin'] if stdin != subprocess.PIPE else []),*args],stdin=stdin,stdout=stdout,stderr=subprocess.PIPE if binary_output else subprocess.STDOUT,
            text=True,encoding='utf-8',errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as child:
        def cancel():
            while child.poll() is None:
                if stop.wait(.2):
                    if stdin == subprocess.PIPE:
                        try:
                            child.stdin.write('q\n'); child.stdin.flush()
                            child.wait(timeout=5)
                            return
                        except (OSError,ValueError,subprocess.TimeoutExpired): pass
                    if child.poll() is None: child.terminate()
                    try: child.wait(timeout=5)
                    except subprocess.TimeoutExpired: child.kill()
                    return
        watcher=threading.Thread(target=cancel,daemon=True); watcher.start()
        try:
            for line in (child.stderr if binary_output else child.stdout): on_line(line)
            return child.wait()
        finally:
            if child.poll() is None: child.terminate(); child.wait()
            watcher.join(timeout=6)


def export_recipe(args,stdin_path='',stdout_path=''):
    parse_arguments(json.dumps(args))
    return json.dumps({'schema':1,'arguments':args,'stdin_file':stdin_path,'stdout_file':stdout_path},indent=2)


def import_recipe(text):
    recipe=json.loads(text)
    if not isinstance(recipe,dict) or recipe.get('schema')!=1:
        raise ValueError('Expected a Kaizen recipe with schema 1.')
    parse_arguments(json.dumps(recipe.get('arguments')))
    for key in ('stdin_file','stdout_file'):
        if not isinstance(recipe.get(key,''),str): raise ValueError('Recipe media paths must be strings.')
    return recipe


def build_workbench(executable):
    from gi.repository import Gtk, GLib, Adw
    import queue
    page=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=16,margin_top=24,margin_bottom=24,margin_start=24,margin_end=24)
    title=Gtk.Label(label='FFmpeg workbench',xalign=0); title.add_css_class('title-1'); page.append(title)
    page.append(Gtk.Label(label='Run any operation supported by your FFmpeg installation. Arguments run directly without a shell. These expert jobs can write files or stream to the destinations you specify; they bypass the guided queue and quality checks.',wrap=True,xalign=0))
    page.append(Gtk.Label(label='Arguments · JSON array, excluding the ffmpeg executable',xalign=0))
    editor=Gtk.TextView(monospace=True,wrap_mode=Gtk.WrapMode.WORD_CHAR)
    editor.get_buffer().set_text('["-hide_banner", "-version"]')
    edit_scroll=Gtk.ScrolledWindow(min_content_height=140); edit_scroll.set_child(editor); page.append(edit_scroll)
    io=Adw.PreferencesGroup(title='Media pipes',description='Optional. Use pipe:0 or pipe:1 in the job. Binary output creates a new file and never overwrites an existing file.')
    stdin_file=Adw.EntryRow(title='Read binary stdin from file (optional)')
    stdout_file=Adw.EntryRow(title='Save binary stdout to new file (optional)')
    io.add(stdin_file); io.add(stdout_file); page.append(io)
    recipes=Gtk.Box(spacing=12)
    load_recipe=Gtk.Button(label='Import recipe'); save_recipe=Gtk.Button(label='Export recipe')
    recipes.append(load_recipe); recipes.append(save_recipe); page.append(recipes)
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
        input_path=stdin_file.get_text().strip() or None
        output_path=stdout_file.get_text().strip() or None
        state['busy']=True; stop.clear(); run.set_sensitive(False); cancel.set_sensitive(True); editor.set_editable(False)
        output.get_buffer().set_text(''); status.set_text('FFmpeg is running…')
        def line(value):
            try: events.put_nowait(('line',value))
            except queue.Full: pass
        def work():
            try: code=execute(executable,args,line,stop,input_path,output_path); result=f'Job stopped · exit {code}' if stop.is_set() else f'Job finished · exit {code}'
            except Exception as exc: result='Job failed: '+str(exc)
            events.put(('done',result))
        state['thread']=threading.Thread(target=work,daemon=False); state['thread'].start()
    def recipe_dialog(_button,save=False):
        if state['busy']: return
        dialog=Gtk.FileChooserNative(title='Export recipe' if save else 'Import recipe',transient_for=page.get_root(),
            action=Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN,accept_label='Save' if save else 'Open',cancel_label='Cancel')
        def response(dialog,code):
            try:
                if code==Gtk.ResponseType.ACCEPT and dialog.get_file() and dialog.get_file().get_path():
                    path=Path(dialog.get_file().get_path())
                    if save:
                        path.write_text(export_recipe(arguments(),stdin_file.get_text(),stdout_file.get_text()),encoding='utf-8')
                        status.set_text('Recipe saved.')
                    else:
                        recipe=import_recipe(path.read_text(encoding='utf-8'))
                        editor.get_buffer().set_text(json.dumps(recipe['arguments'],indent=2))
                        stdin_file.set_text(recipe.get('stdin_file','')); stdout_file.set_text(recipe.get('stdout_file',''))
                        status.set_text('Recipe loaded. Review before running.')
            except (OSError,ValueError) as exc: status.set_text(str(exc))
            finally: dialog.destroy()
        dialog.connect('response',response); dialog.show(); page._recipe_dialog=dialog
    load_recipe.connect('clicked',recipe_dialog)
    save_recipe.connect('clicked',lambda button:recipe_dialog(button,True))
    state['set_arguments'] = lambda args: editor.get_buffer().set_text(json.dumps(args, indent=2))
    run.connect('clicked',start); cancel.connect('clicked',lambda *_: stop.set()); validate()
    return page,state
