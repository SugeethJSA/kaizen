"""Typed FFmpeg option discovery and ordered multi-input/output job composition."""
from dataclasses import dataclass, field
import re

@dataclass
class Option:
    name: str
    kind: str
    description: str
    choices: list[str] = field(default_factory=list)


def parse_options(text):
    options=[]; current=None; seen=set()
    for line in text.splitlines():
        match=re.match(r'^\s{1,4}-?([\w][\w:.-]*)\s+<([^>]+)>\s+(.+)$',line)
        if match:
            name,kind,description=match.groups()
            if name in seen:
                current=None; continue
            current=Option(name,kind,description); options.append(current); seen.add(name)
        elif line.startswith('-'):
            cli=re.match(r'^-([A-Za-z0-9_?:.-]+)(?:\s+<([^>]*)>)?\s{2,}(.+)$',line)
            if cli and cli[1] not in seen:
                name,kind,description=cli.groups()
                current=Option(name,kind or 'flag',description)
                options.append(current); seen.add(name)
            else: current=None
        elif current:
            choice=re.match(r'^\s{5,}(\S+)\s+(-?\d+|0x[0-9a-fA-F]+)\s+',line)
            if choice and choice[1] not in current.choices: current.choices.append(choice[1])
            elif line and not line[0].isspace(): current=None
    return options


def option_tokens(name,value):
    if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_:.-]*',name):
        raise ValueError('Invalid option name')
    if value is None: return ['-'+name]
    if '\0' in value: raise ValueError('Options cannot contain null characters')
    return ['-'+name,value]


def compose(inputs,outputs,global_options=(),input_options=(),output_options=()):
    if not inputs or not outputs: raise ValueError('Add at least one input and output')
    args=['-hide_banner']
    for name,value in global_options: args+=option_tokens(name,value)
    for index,url in enumerate(inputs):
        if not url.strip(): raise ValueError('Input locations cannot be empty')
        for target,name,value in input_options:
            if target==index: args+=option_tokens(name,value)
        args+=['-i',url]
    for index,url in enumerate(outputs):
        if not url.strip(): raise ValueError('Output locations cannot be empty')
        for target,name,value in output_options:
            if target==index: args+=option_tokens(name,value)
        args+=[url]
    return args


def build_visual_job(executable,send_to_workbench):
    from gi.repository import Gtk,Adw,GLib
    from .capabilities import discover
    import threading
    page=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=16,margin_top=24,margin_bottom=24,margin_start=24,margin_end=24)
    heading=Gtk.Label(label='Visual job builder',xalign=0); heading.add_css_class('title-1'); page.append(heading)
    page.append(Gtk.Label(label='Compose files, device addresses or stream URLs. Load component options, assign their scope, then review the complete command in the workbench.',wrap=True,xalign=0))
    input_rows=[]; output_rows=[]
    for title,rows in [('Inputs',input_rows),('Outputs',output_rows)]:
        group=Adw.PreferencesGroup(title=title)
        def add_location(_button=None,group=group,rows=rows,title=title):
            row=Adw.EntryRow(title=f'{title[:-1]} {len(rows)+1} · file path, device or URL')
            rows.append(row); group.add(row)
        add_location(); page.append(group)
        add=Gtk.Button(label=f'Add {title[:-1].lower()}',halign=Gtk.Align.START)
        add.connect('clicked',add_location); page.append(add)
    group=Adw.PreferencesGroup(title='Installed component options')
    category=Adw.ComboRow(title='Component category',model=Gtk.StringList.new(['All options','Encoders','Decoders','Filters','Muxers','Demuxers','Bitstream filters']))
    component=Adw.EntryRow(title='Component name',text='')
    component.set_tooltip_text('For example: hevc_qsv, libx265, scale, mp4. Leave blank for All options.')
    group.add(category); group.add(component); page.append(group)
    load=Gtk.Button(label='Discover option controls',halign=Gtk.Align.START); page.append(load)
    search=Gtk.SearchEntry(placeholder_text='Search installed options'); page.append(search)
    status=Gtk.Label(xalign=0,wrap=True); page.append(status)
    controls=Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE); controls.add_css_class('boxed-list')
    scroller=Gtk.ScrolledWindow(vexpand=True,min_content_height=240); scroller.set_child(controls); page.append(scroller)
    selected=[]; catalog=[]
    selected_group=Adw.PreferencesGroup(title='Selected options · execution order')
    page.append(selected_group)
    def render(*_):
        while controls.get_first_child(): controls.remove(controls.get_first_child())
        query=search.get_text().casefold()
        matches=[o for o in catalog if query in (o.name+' '+o.description).casefold()]
        for option in matches[:50]:
            row=Adw.ActionRow(title=option.name,subtitle=option.description)
            row.set_subtitle_lines(2)
            add=Gtk.Button(label='Add',valign=Gtk.Align.CENTER)
            def select(_button,option=option):
                container=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=8,margin_bottom=12)
                enabled=Gtk.CheckButton(label=option.name,active=True)
                scope=Gtk.DropDown.new_from_strings(['Global','Input','Output'])
                scope.set_selected(2)
                target=Gtk.SpinButton.new_with_range(1,100,1)
                target.set_tooltip_text('Input or output number (starts at 1)')
                specifier=Gtk.Entry(placeholder_text='Optional stream specifier, e.g. v:0 or a:1')
                if option.choices:
                    value=Gtk.DropDown.new_from_strings(option.choices)
                elif option.kind=='boolean': value=Gtk.DropDown.new_from_strings(['true','false','auto'])
                elif option.kind=='flag':
                    value=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=6)
                    value.flag=Gtk.CheckButton(label='No value (flag)',active=True)
                    value.entry=Gtk.Entry(placeholder_text='Value, if this option requires one')
                    value.append(value.flag); value.append(value.entry)
                else: value=Gtk.Entry(placeholder_text=option.kind)
                container.append(enabled); container.append(scope); container.append(target); container.append(specifier); container.append(value)
                selected.append((option,enabled,scope,target,value,specifier)); selected_group.add(container)
            add.connect('clicked',select); row.add_suffix(add); controls.append(row)
        status.set_text(f'{len(catalog)} discovered options · {len(matches)} match · showing up to 50; search to narrow.')
    search.connect('search-changed',render)
    def loaded(options,error):
        catalog.clear(); catalog.extend(options); load.set_sensitive(True); render()
        if error: status.set_text(error)
        return False
    def discover_options(*_):
        name=category.get_selected_item().get_string(); detail=component.get_text().strip()
        load.set_sensitive(False); status.set_text('Discovering installed option types…')
        def work():
            try: result=parse_options(discover(executable,name,detail)); error=''
            except Exception as exc: result=[]; error=str(exc)
            GLib.idle_add(loaded,result,error)
        threading.Thread(target=work,daemon=True).start()
    load.connect('clicked',discover_options)
    send=Gtk.Button(label='Review in workbench',halign=Gtk.Align.END); send.add_css_class('suggested-action'); page.append(send)
    def build(*_):
        try:
            global_opts=[]; input_opts=[]; output_opts=[]
            for option,enabled,scope,target,value,specifier in selected:
                if not enabled.get_active(): continue
                text=(None if value.flag.get_active() else value.entry.get_text()) if hasattr(value,'flag') else value.get_selected_item().get_string() if isinstance(value,Gtk.DropDown) else value.get_text()
                option_name=option.name+(':'+specifier.get_text().strip() if specifier.get_text().strip() else '')
                index=int(target.get_value())-1; where=scope.get_selected()
                if where==0: global_opts.append((option_name,text))
                else:
                    count=len(input_rows) if where==1 else len(output_rows)
                    if index>=count: raise ValueError(f'{option.name}: selected location does not exist')
                    (input_opts if where==1 else output_opts).append((index,option_name,text))
            if category.get_selected_item().get_string()=='Filters' and any(enabled.get_active() for _,enabled,*_ in selected):
                raise ValueError('Filter parameters belong inside -vf/-af or -filter_complex, not as top-level flags. Use the workbench argument editor for this job.')
            args=compose([r.get_text() for r in input_rows],[r.get_text() for r in output_rows],global_opts,input_opts,output_opts)
            send_to_workbench(args)
        except ValueError as exc: status.set_text(str(exc))
    send.connect('clicked',build)
    return page
