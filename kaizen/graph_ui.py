"""Native visual node/link forms for complex FFmpeg filter graphs."""
import threading
from .filter_graph import FilterNode,graph_job
from .capabilities import discover
from .visual_job import parse_options


def build_graph_editor(executable,review):
    from gi.repository import Gtk,Adw,GLib
    page=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=16,margin_top=24,margin_bottom=24,margin_start=24,margin_end=24)
    title=Gtk.Label(label='Filter graph & stream mapping',xalign=0); title.add_css_class('title-1'); page.append(title)
    page.append(Gtk.Label(label='Connect named filter outputs to other nodes. Source links use input indices, such as 0:v or 1:a. Each output label connects once; use split/asplit for branches.',xalign=0,wrap=True))
    inputs=[]; outputs=[]; nodes=[]
    source_group=Adw.PreferencesGroup(title='Input locations'); page.append(source_group)
    def add_input(*_):
        row=Adw.EntryRow(title=f'Input {len(inputs)} · file or URL'); inputs.append(row); source_group.add(row)
    add_input(); add=Gtk.Button(label='Add input',halign=Gtk.Align.START); add.connect('clicked',add_input); page.append(add)
    node_box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=16); page.append(node_box)
    status=Gtk.Label(xalign=0,wrap=True)
    def add_node(*_):
        group=Adw.PreferencesGroup(title=f'Filter node {len(nodes)+1}')
        enabled=Adw.SwitchRow(title='Include this node',active=True)
        name=Adw.EntryRow(title='Filter name',text='scale')
        links=Adw.EntryRow(title='Incoming links · comma separated',text='0:v')
        labels=Adw.EntryRow(title='Outgoing labels · comma separated',text=f'n{len(nodes)+1}')
        for row in (enabled,name,links,labels): group.add(row)
        params={}; parameter_box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        load=Gtk.Button(label='Discover parameter controls',halign=Gtk.Align.START)
        def fill(options,error):
            load.set_sensitive(True)
            while parameter_box.get_first_child(): parameter_box.remove(parameter_box.get_first_child())
            params.clear()
            form=Adw.PreferencesGroup()
            for option in options:
                check=Gtk.CheckButton(tooltip_text='Include '+option.name)
                if option.choices:
                    row=Adw.ComboRow(title=option.name,model=Gtk.StringList.new(option.choices))
                elif option.kind=='boolean':
                    row=Adw.ComboRow(title=option.name,model=Gtk.StringList.new(['true','false']))
                else: row=Adw.EntryRow(title=option.name)
                row.set_tooltip_text(option.description); row.add_prefix(check); form.add(row); params[option.name]=(check,row)
            parameter_box.append(form)
            status.set_text(error or f'{len(options)} parameter controls discovered.')
            return False
        def read_options(*_):
            filter_name=name.get_text().strip(); load.set_sensitive(False)
            def work():
                try: options=parse_options(discover(executable,'Filters',filter_name)); error=''
                except Exception as exc: options=[]; error=str(exc)
                GLib.idle_add(fill,options,error)
            threading.Thread(target=work,daemon=True).start()
        load.connect('clicked',read_options)
        block=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=10)
        block.append(group); block.append(load); block.append(parameter_box); node_box.append(block)
        nodes.append((enabled,name,links,labels,params))
    add_node(); add=Gtk.Button(label='Add filter node',halign=Gtk.Align.START); add.connect('clicked',add_node); page.append(add)
    output_box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=16); page.append(output_box)
    def add_output(*_):
        group=Adw.PreferencesGroup(title=f'Output {len(outputs)+1}')
        path=Adw.EntryRow(title='Output file or URL')
        mappings=Adw.EntryRow(title='Streams · comma separated labels or input selectors',text='n1')
        video=Adw.EntryRow(title='Video codec · blank for default',text='libx264')
        audio=Adw.EntryRow(title='Audio codec · blank for default',text='aac')
        for row in (path,mappings,video,audio): group.add(row)
        outputs.append((path,mappings,video,audio)); output_box.append(group)
    add_output(); add=Gtk.Button(label='Add output',halign=Gtk.Align.START); add.connect('clicked',add_output); page.append(add)
    page.append(status)
    send=Gtk.Button(label='Validate graph and review job',halign=Gtk.Align.END); send.add_css_class('suggested-action'); page.append(send)
    def generate(*_):
        try:
            graph=[]
            for enabled,name,links,labels,params in nodes:
                if not enabled.get_active(): continue
                values={key:(row.get_selected_item().get_string() if isinstance(row,Adw.ComboRow) else row.get_text()) for key,(check,row) in params.items() if check.get_active()}
                graph.append(FilterNode(name.get_text().strip(),[x.strip() for x in links.get_text().split(',') if x.strip()],
                    [x.strip() for x in labels.get_text().split(',') if x.strip()],values))
            jobs=[(path.get_text(),[x.strip() for x in mappings.get_text().split(',') if x.strip()],video.get_text().strip(),audio.get_text().strip()) for path,mappings,video,audio in outputs]
            review(graph_job([row.get_text() for row in inputs],jobs,graph))
        except ValueError as exc: status.set_text(str(exc))
    send.connect('clicked',generate)
    return page
