"""Optional GTK 4/libadwaita desktop frontend; the CLI remains dependency-free."""
from __future__ import annotations

import threading
import queue
import os
import json
from dataclasses import asdict
from pathlib import Path


def parse_ui_state(text):
    """Read ui.json text without trusting it: malformed or non-object data is empty."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError, UnicodeError):
        return {}
    return data if isinstance(data, dict) else {}


def merge_ui_state(data, **changes):
    """Return a new ui.json dict with changes applied, preserving other keys."""
    merged = dict(data) if isinstance(data, dict) else {}
    merged.update(changes)
    return merged


def load_ui_state(path):
    try:
        return parse_ui_state(Path(path).read_text(encoding='utf-8'))
    except (OSError, UnicodeError):
        return {}


def save_ui_state(path, **changes):
    """Persist one key without dropping the others (e.g. ``introduced``)."""
    path = Path(path)
    state = merge_ui_state(load_ui_state(path), **changes)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding='utf-8')
    except OSError:
        pass  # preferences are best-effort; the app still works
    return state


def launch(cfg, *, test_hook=None):
    try:
        import gi
        gi.require_version('Gtk', '4.0')
        gi.require_version('Adw', '1')
        from gi.repository import Adw, Gio, GLib, Gtk, Gdk, Pango
    except (ImportError, ValueError) as exc:
        raise RuntimeError('The desktop UI requires GTK 4, libadwaita and PyGObject. See README.md for setup.') from exc

    from .pipeline import run

    class Application(Adw.Application):
        def __init__(self):
            super().__init__(application_id='io.github.sugeethjsa.Kaizen', flags=Gio.ApplicationFlags.NON_UNIQUE)
            self.busy = False
            self.events = queue.Queue(maxsize=2000)
            self.stop_event = threading.Event()
            self.details = {}
            self.settings = {}
            self.sources = list(cfg.inputs)
            self.skip_sources = set()
            self.job_rows = {}
            self.job_states = {}
            self.ui_state_path = Path(GLib.get_user_config_dir()) / 'kaizen' / 'ui.json'
            ui_state = load_ui_state(self.ui_state_path)
            self.introduced = bool(ui_state.get('introduced', False))
            # Automatic checks are opt-in: no startup network without consent.
            self.auto_check = bool(ui_state.get('auto_check', False))

        def _read_ui_state(self):
            return load_ui_state(self.ui_state_path)

        def _save_ui_state(self, **changes):
            save_ui_state(self.ui_state_path, **changes)

        def _update_checks_allowed(self):
            return self.auto_check and os.environ.get('KAIZEN_NO_UPDATE_CHECK', '').strip() != '1'

        def set_auto_check(self, enabled):
            self.auto_check = bool(enabled)
            self._save_ui_state(auto_check=self.auto_check)
            if self._update_checks_allowed():
                GLib.timeout_add_seconds(2, self._run_update_check_once)

        def schedule_update_checks(self):
            if not self._update_checks_allowed():
                return
            GLib.timeout_add_seconds(2, self._run_update_check_once)
            GLib.timeout_add_seconds(3600, self._periodic_update_check)

        def _periodic_update_check(self):
            if self._update_checks_allowed():
                self._run_update_check_once()
            return True  # keep the hourly timer even if checks are later disabled

        def _run_update_check_once(self):
            if not self._update_checks_allowed():
                return False
            page = getattr(self, 'updates_page', None)
            is_busy = getattr(page, 'is_busy', None)
            if callable(is_busy) and is_busy():
                return False  # never supersede an in-flight apply or its restart notes
            trigger = getattr(page, 'check_for_updates', None)
            if callable(trigger):
                trigger()
            return False

        def do_activate(self):
            if self.get_active_window():
                self.get_active_window().present()
                return
            self.window = Adw.ApplicationWindow(application=self, title='Kaizen', default_width=940, default_height=620)
            layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            header = Adw.HeaderBar()
            header.set_title_widget(Adw.WindowTitle(title='Kaizen', subtitle='Video optimisation'))
            layout.append(header)
            css = Gtk.CssProvider()
            css.load_from_string("""
                .kaizen-sidebar { background: @sidebar_bg_color; padding: 14px 8px; }
                .kaizen-sidebar row { padding: 10px 12px; border-radius: 8px; margin: 2px 4px; }
                .kaizen-page { padding: 12px; }
                .kaizen-log { padding: 16px; font-size: 12px; }
                .kaizen-engine { padding: 20px; }
                .kaizen-update-error { color: #ff6b6b; }
            """)
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_top=24, margin_bottom=24, margin_start=24, margin_end=24)
            title = Gtk.Label(label='Video queue', xalign=0)
            title.add_css_class('title-1')
            page.add_css_class('kaizen-page')
            page.append(title)
            intro = Gtk.Label(label='One collection. Two encoding lanes. Each video is processed once.', xalign=0, wrap=True)
            intro.add_css_class('dim-label')
            intro.set_max_width_chars(56)
            page.append(intro)
            actions = Gtk.Box(spacing=8)
            self.add = Gtk.Button(label='Add videos…')
            self.add.connect('clicked', self.choose)
            actions.append(self.add)
            self.add.add_css_class('suggested-action')
            self.clear = Gtk.Button(label='Clear queue')
            self.clear.add_css_class('flat')
            self.clear.connect('clicked', self.clear_queue)
            actions.append(self.clear)
            page.append(actions)
            self.files = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
            self.files.add_css_class('boxed-list')
            scroll = Gtk.ScrolledWindow(vexpand=True, min_content_height=160)
            scroll.set_child(self.files)
            self.empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.CENTER, margin_top=24, margin_bottom=24)
            empty_icon = Gtk.Image.new_from_icon_name('video-x-generic-symbolic')
            empty_icon.set_pixel_size(48)
            empty_icon.add_css_class('dim-label')
            self.empty.append(empty_icon)
            empty_title = Gtk.Label(label='Your next collection starts here')
            empty_title.add_css_class('heading')
            self.empty.append(empty_title)
            empty_hint = Gtk.Label(label='Add videos to build your encoding queue.', wrap=True)
            empty_hint.add_css_class('dim-label')
            self.empty.append(empty_hint)
            self.queue_view = Gtk.Stack(vexpand=True)
            self.queue_view.add_named(self.empty, 'empty')
            self.queue_view.add_named(scroll, 'files')
            page.append(self.queue_view)
            group = Adw.PreferencesGroup(title='Destination', description='Completed videos are saved here. Originals stay in place.')
            self.output = Adw.EntryRow(title='Destination folder', text=str(Path(cfg.output_dir).expanduser().resolve()))
            self.browse_output = Gtk.Button(label='Choose folder…', valign=Gtk.Align.CENTER)
            self.browse_output.connect('clicked', self.choose_output)
            self.output.add_suffix(self.browse_output)
            group.add(self.output)
            destination_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20, margin_top=32, margin_bottom=32, margin_start=32, margin_end=32)
            destination_heading = Gtk.Label(label='Choose a destination', xalign=0)
            destination_heading.add_css_class('title-1')
            destination_page.append(destination_heading)
            destination_page.append(group)
            self.output_path = Gtk.Label(xalign=0, wrap=True, selectable=True)
            self.output_path.set_wrap_mode(Pango.WrapMode.CHAR)
            self.output_path.set_max_width_chars(65)
            self.output_path.add_css_class('dim-label')
            self.output.connect('changed', self.update_output_path)
            self.update_output_path()
            destination_page.append(self.output_path)
            reveal = Gtk.Button(label='Open output folder')
            def open_output(*_):
                try:
                    path = self.destination_path()
                    path.mkdir(parents=True, exist_ok=True)
                    if os.name == "nt":
                        os.startfile(str(path))
                    else:
                        Gio.AppInfo.launch_default_for_uri(path.as_uri(), None)
                except Exception as exc:
                    self.status.set_text(f'Could not open folder: {exc}')
            reveal.connect('clicked', open_output)
            reveal.add_css_class('flat')
            reveal.set_halign(Gtk.Align.START)
            destination_page.append(reveal)
            self.status = Gtk.Label(label='Ready when you are.', xalign=0, wrap=True, selectable=True)
            page.append(self.status)
            self.start = Gtk.Button(label='Start encoding')
            self.start.add_css_class('suggested-action')
            self.start.connect('clicked', self.begin)
            footer = Gtk.Box(spacing=12)
            self.start.set_hexpand(True)
            footer.append(self.start)
            self.stop = Gtk.Button(label='Finish active jobs and stop')
            self.stop.set_sensitive(False)
            self.stop.connect('clicked', lambda *_: (self.stop_event.set(), self.status.set_text('Stopping after active jobs finish.')))
            footer.append(self.stop)
            destination_page.append(footer)
            stack = Gtk.Stack(hexpand=True, vexpand=True)
            queue_clamp = Adw.Clamp(maximum_size=860, tightening_threshold=640)
            queue_clamp.set_child(page)
            queue_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            queue_scroll.set_child(queue_clamp)
            stack.add_titled(queue_scroll, 'queue', 'Video queue')
            tracking = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=24, margin_bottom=24, margin_start=24, margin_end=24)
            tracking_title = Gtk.Label(label='Live encoding', xalign=0)
            tracking_title.add_css_class('title-1')
            tracking.append(tracking_title)
            tracking_hint = Gtk.Label(label='Progress and diagnostics, straight from the encoding engine.', xalign=0)
            tracking_hint.add_css_class('dim-label')
            tracking.append(tracking_hint)
            self.overall = Gtk.ProgressBar(show_text=True, text='No jobs started')
            tracking.append(self.overall)
            self.lane_labels = {}
            self.lane_bars = {}
            for lane in ('cpu', 'gpu'):
                label = Gtk.Label(label=f'{lane.upper()} · Idle', xalign=0, wrap=True, selectable=True)
                self.lane_labels[lane] = label
                engine = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
                engine.add_css_class('kaizen-engine')
                heading = Gtk.Label(label='CPU · Software encoding' if lane == 'cpu' else 'GPU · Hardware encoding', xalign=0)
                heading.add_css_class('heading')
                engine.append(heading)
                engine.append(label)
                bar = Gtk.ProgressBar(show_text=True, text='Waiting for a video')
                self.lane_bars[lane] = bar
                engine.append(bar)
                frame = Gtk.Frame(child=engine)
                tracking.append(frame)
            self.log = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
            log_scroll = Gtk.ScrolledWindow(vexpand=True)
            self.log.add_css_class('kaizen-log')
            log_scroll.set_child(self.log)
            logs = Gtk.Expander(label='Commands and diagnostics', expanded=False, vexpand=True)
            logs.set_child(log_scroll)
            tracking.append(logs)
            self.live_queue = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
            self.live_queue.add_css_class('boxed-list')
            tracking.append(self.live_queue)
            self.live_stop = Gtk.Button(label='Finish active videos and stop', halign=Gtk.Align.START)
            self.live_stop.connect('clicked', lambda *_: self.stop_event.set())
            tracking.append(self.live_stop)
            tracking_clamp = Adw.Clamp(maximum_size=960)
            tracking_clamp.set_child(tracking)
            stack.add_titled(tracking_clamp, 'tracking', 'Live encoding')
            preferences = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, margin_top=24, margin_bottom=24, margin_start=24, margin_end=24)
            groups = {}
            for name, value in asdict(cfg).items():
                if name in ('inputs', 'output_dir'):
                    continue
                category = ('NVIDIA advanced' if name.startswith('nvenc_') else 'Intel advanced' if name.startswith('qsv_') else 'CPU encoding' if name.startswith('cpu_') else 'GPU encoding' if name.startswith('gpu_') else 'Quality checks' if name in ('target_vmaf', 'sample_seconds', 'max_adjustments') else 'Files and execution')
                if category not in groups:
                    groups[category] = Adw.PreferencesGroup(title=category)
                    preferences.append(groups[category])
                labels = {
                    'cpu_crf': 'CPU quality (CRF)', 'cpu_preset': 'CPU speed preset',
                    'cpu_encoder': 'Software encoder', 'gpu_encoder': 'Hardware encoder',
                    'gpu_quality': 'GPU quality', 'gpu_preset': 'GPU speed preset',
                    'target_vmaf': 'Target VMAF score', 'sample_seconds': 'Quality sample length (seconds)',
                    'max_adjustments': 'Maximum quality adjustments', 'lanes': 'Active lanes (cpu,gpu)',
                    'audio_bitrate': 'Audio bitrate', 'resume': 'Skip completed videos',
                    'dry_run': 'Preview commands without encoding', 'manifest': 'Encoding history file',
                    'ffmpeg': 'FFmpeg executable', 'ffprobe': 'FFprobe executable',
                }
                title = labels.get(name, name.replace('_', ' ').capitalize())
                options = {
                    'cpu_encoder': ['libx265'],
                    'cpu_preset': ['ultrafast','superfast','veryfast','faster','fast','medium','slow','slower','veryslow','placebo'],
                    'gpu_encoder': ['auto','hevc_nvenc','hevc_qsv','hevc_videotoolbox'],
                    'gpu_preset': ['auto','p1','p2','p3','p4','p5','p6','p7','veryfast','faster','fast','medium','slow','slower','veryslow'],
                    'audio_bitrate': ['64k','96k','128k','160k','192k','256k','320k'],
                    'lanes': ['cpu,gpu','cpu','gpu'],
                }
                bounds = {'cpu_crf': (0,51,1), 'gpu_quality': (0,51,1), 'sample_seconds': (0,600,1), 'target_vmaf': (0,100,1), 'max_adjustments': (0,20,1)}
                options.update({
                    'cpu_tune': ['none','grain','animation','fastdecode','zerolatency','psnr','ssim'],
                    'audio_mode': ['aac','copy','none'],
                    'nvenc_multipass': ['disabled','qres','fullres'],
                    'nvenc_b_ref_mode': ['auto','disabled','each','middle'],
                    **{key: ['auto','on','off'] for key in ('nvenc_spatial_aq','nvenc_temporal_aq','qsv_adaptive_i','qsv_adaptive_b','qsv_rdo')},
                })
                bounds.update({'cpu_bframes': (-1,16,1), 'gpu_bframes': (-1,16,1),
                    'cpu_lookahead': (-1,250,1), 'gpu_lookahead': (-1,250,1),
                    'cpu_aq_mode': (-1,4,1), 'cpu_aq_strength': (-1,3,0.1),
                    'nvenc_aq_strength': (1,15,1), 'gop_size': (-1,10000,1)})
                if name in options:
                    choices = options[name]
                    selected = ','.join(value) if isinstance(value, list) else str(value)
                    if selected not in choices:
                        choices.append(selected)
                    row = Adw.ComboRow(title=title, model=Gtk.StringList.new(choices))
                    row.set_selected(choices.index(selected))
                elif name in bounds:
                    low, high, step = bounds[name]
                    row = Adw.SpinRow.new_with_range(low, high, step)
                    row.set_title(title)
                    row.set_value(value)
                    if isinstance(value, float):
                        row.set_digits(1)
                elif isinstance(value, bool):
                    row = Adw.SwitchRow(title=title, active=value)
                else:
                    row = Adw.EntryRow(title=title, text=','.join(value) if isinstance(value, list) else str(value))
                hints = {
                    'cpu_bframes': '−1: encoder default. More B-frames can improve compression and increase latency.',
                    'gpu_bframes': '−1: device default. Supported limits depend on GPU and driver.',
                    'cpu_lookahead': '−1: preset default. More analysis uses more memory and CPU time.',
                    'gpu_lookahead': 'NVENC only. −1 keeps the default; not applied to Intel QSV.',
                    'cpu_aq_mode': '−1: default. 0 disables adaptive quantisation; 1–4 select x265 modes.',
                    'cpu_aq_strength': '−1: default. Changes how bits are distributed within a frame.',
                    'cpu_x265_params': 'Expert overrides: colon-separated key=value pairs. Applied after the controls above.',
                    'cpu_tune': 'Content-specific tradeoffs. Grain preservation can increase file size.',
                    'gop_size': '−1: default. Keyframe spacing affects compression, seeking, and recovery.',
                    'audio_mode': 'AAC uses the bitrate above. Copy preserves audio; MP4 compatibility depends on the source.',
                    'nvenc_multipass': 'NVIDIA rate-control analysis; this is not a whole-file two-pass encode.',
                    'qsv_rdo': 'Intel rate-distortion optimisation; availability depends on driver and mode.',
                }
                if name in hints:
                    row.set_tooltip_text(hints[name])
                self.settings[name] = (row, value)
                groups[category].add(row)
            def update_gpu_presets(*_):
                encoder_row = self.settings['gpu_encoder'][0]
                preset_row = self.settings['gpu_preset'][0]
                encoder = encoder_row.get_selected_item().get_string()
                choices = {'hevc_nvenc': ['auto','p1','p2','p3','p4','p5','p6','p7'],
                           'hevc_qsv': ['auto','veryfast','faster','fast','medium','slow','slower','veryslow'],
                           'hevc_videotoolbox': ['auto']}.get(encoder, ['auto'])
                previous = preset_row.get_selected_item().get_string() if preset_row.get_selected_item() else 'auto'
                preset_row.set_model(Gtk.StringList.new(choices))
                preset_row.set_selected(choices.index(previous) if previous in choices else 0)
            self.settings['gpu_encoder'][0].connect('notify::selected', update_gpu_presets)
            update_gpu_presets()
            save = Gtk.Button(label='Save settings')
            save.connect('clicked', self.save_settings)
            preferences.append(save)
            self.preferences = preferences
            prefs_scroll = Gtk.ScrolledWindow()
            prefs_clamp = Adw.Clamp(maximum_size=760)
            prefs_clamp.set_child(preferences)
            prefs_scroll.set_child(prefs_clamp)
            stack.add_titled(prefs_scroll, 'settings', 'Settings')
            sidebar = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, valign=Gtk.Align.FILL)
            sidebar.add_css_class('navigation-sidebar')
            nav_rows = {}
            for name, title in [('queue', 'Videos'), ('destination', 'Destination'), ('tracking', 'Live encoding'), ('settings', 'Settings'), ('updates', 'Updates'), ('capabilities', 'FFmpeg features'), ('workbench', 'FFmpeg workbench'), ('visual-job', 'Visual job builder'), ('workflows', 'Media workflows'), ('inspection', 'Inspect & metadata'), ('graph', 'Filter graph'), ('capture-stream', 'Capture & streaming')]:
                nav_row = Gtk.ListBoxRow()
                nav_row.set_child(Gtk.Label(label=title, xalign=0))
                nav_row.page_name = name
                nav_rows[name] = nav_row
                sidebar.append(nav_row)
            def navigate(_sidebar, row):
                if row:
                    stack.set_visible_child_name(row.page_name)
            sidebar.connect('row-activated', navigate)
            def sync_navigation(*_):
                sidebar.select_row(nav_rows.get(stack.get_visible_child_name()))
            stack.connect('notify::visible-child-name', sync_navigation)
            sidebar.set_size_request(210, -1)
            sidebar.add_css_class('kaizen-sidebar')
            body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, vexpand=True)
            body.append(sidebar)
            body.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
            body.append(stack)
            from .workbench import build_workbench
            workbench, self.workbench_state = build_workbench(cfg.ffmpeg)
            workbench_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            workbench_scroll.set_child(workbench)
            stack.add_titled(workbench_scroll, 'workbench', 'FFmpeg workbench')
            from .visual_job import build_visual_job
            def review_job(args):
                self.workbench_state['set_arguments'](args)
                stack.set_visible_child_name('workbench')
            from .capture_stream import build_capture_stream
            capture_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            capture_scroll.set_child(build_capture_stream(cfg.ffmpeg, review_job))
            stack.add_titled(capture_scroll, 'capture-stream', 'Capture & streaming')
            from .graph_ui import build_graph_editor
            graph_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            graph_scroll.set_child(build_graph_editor(cfg.ffmpeg, review_job))
            stack.add_titled(graph_scroll, 'graph', 'Filter graph')
            from .inspection import build_inspection
            inspection_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            inspection_scroll.set_child(build_inspection(cfg.ffprobe, review_job))
            stack.add_titled(inspection_scroll, 'inspection', 'Inspect & metadata')
            from .workflows import build_workflows
            workflows = build_workflows(review_job)
            workflows_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            workflows_scroll.set_child(workflows)
            stack.add_titled(workflows_scroll, 'workflows', 'Media workflows')
            visual_job = build_visual_job(cfg.ffmpeg, review_job)
            visual_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            visual_scroll.set_child(visual_job)
            stack.add_titled(visual_scroll, 'visual-job', 'Visual job builder')
            from .catalog_ui import build_catalog
            catalog_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            catalog_scroll.set_child(build_catalog(cfg.ffmpeg))
            stack.add_titled(catalog_scroll, 'capabilities', 'FFmpeg features')
            from .update_ui import build_updates
            self.updates_page = build_updates(
                auto_check=self.auto_check, on_auto_check_changed=self.set_auto_check)
            updates_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            updates_scroll.set_child(self.updates_page)
            stack.add_titled(updates_scroll, 'updates', 'Updates')
            self.stack = stack
            dest_clamp = Adw.Clamp(maximum_size=800)
            dest_clamp.set_child(destination_page)
            dest_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            dest_scroll.set_child(dest_clamp)
            stack.add_titled(dest_scroll, 'destination', 'Destination')
            welcome = Adw.StatusPage(title='More space. Same stories.', description='Optimise your videos with CPU and GPU encoding. Your originals stay untouched.', icon_name='video-x-generic-symbolic')
            welcome_button = Gtk.Button(label='Choose your videos', halign=Gtk.Align.CENTER)
            welcome_button.add_css_class('suggested-action')
            welcome_button.connect('clicked', self.complete_intro)
            welcome.set_child(welcome_button)
            stack.add_named(welcome, 'welcome')
            self.result_page = Adw.StatusPage(title='Encoding complete', icon_name='emblem-ok-symbolic')
            result_actions = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
            again = Gtk.Button(label='Encode more videos')
            again.connect('clicked', lambda *_: stack.set_visible_child_name('queue'))
            settings_button = Gtk.Button(label='Settings')
            settings_button.connect('clicked', lambda *_: stack.set_visible_child_name('settings'))
            result_actions.append(again)
            result_actions.append(settings_button)
            self.result_page.set_child(result_actions)
            stack.add_named(self.result_page, 'results')
            next_button = Gtk.Button(label='Next: destination', halign=Gtk.Align.END)
            next_button.add_css_class('suggested-action')
            next_button.connect('clicked', self.go_destination)
            page.append(next_button)
            back = Gtk.Button(label='Back to videos', halign=Gtk.Align.START)
            back.connect('clicked', lambda *_: stack.set_visible_child_name('queue'))
            destination_page.prepend(back)
            settings_header = Gtk.Button(icon_name='emblem-system-symbolic', tooltip_text='Settings')
            settings_header.connect('clicked', lambda *_: stack.set_visible_child_name('settings'))
            header.pack_end(settings_header)
            updates_header = Gtk.Button(label='Updates', tooltip_text='Check for and install updates')
            updates_header.connect('clicked', lambda *_: stack.set_visible_child_name('updates'))
            header.pack_end(updates_header)
            stack.set_visible_child_name('queue' if self.introduced else 'welcome')
            layout.append(body)
            GLib.timeout_add(200, self.drain_events)
            self.schedule_update_checks()
            self.window.set_content(layout)
            self.window.connect('close-request', self.close_requested)
            self.refresh()
            self.window.present()

        def complete_intro(self, *_):
            self._save_ui_state(introduced=True)
            self.stack.set_visible_child_name('queue')

        def go_destination(self, *_):
            if not self.sources:
                self.status.set_text('Add at least one video to continue.')
                return
            self.stack.set_visible_child_name('destination')

        def refresh(self):
            while self.files.get_first_child():
                self.files.remove(self.files.get_first_child())
            for source in self.sources:
                row = Adw.ActionRow(title=GLib.markup_escape_text(Path(source).name), subtitle=GLib.markup_escape_text(source))
                row.set_title_lines(1)
                row.set_subtitle_lines(1)
                row.add_prefix(Gtk.Image.new_from_icon_name('video-x-generic-symbolic'))
                self.files.append(row)
            self.queue_view.set_visible_child_name('files' if self.sources else 'empty')
            self.clear.set_sensitive(bool(self.sources) and not self.busy)
            self.start.set_sensitive(bool(self.sources) and not self.busy)

        def destination_path(self):
            text = self.output.get_text().strip().strip('"')
            if not text:
                raise ValueError('Choose an output folder first.')
            path = Path(os.path.expandvars(text)).expanduser().resolve()
            if path.exists() and not path.is_dir():
                raise ValueError('The destination must be a folder, not a file.')
            return path

        def update_output_path(self, *_):
            try:
                text = str(self.destination_path())
            except (ValueError, OSError) as exc:
                text = str(exc)
            self.output_path.set_text(text)
            self.output.set_tooltip_text(text)

        def choose_output(self, *_):
            self.folder_dialog = Gtk.FileChooserNative(
                title='Choose output folder', transient_for=self.window,
                action=Gtk.FileChooserAction.SELECT_FOLDER,
                accept_label='Use this folder', cancel_label='Cancel')
            try:
                path = self.destination_path()
                if path.is_dir():
                    self.folder_dialog.set_current_folder(Gio.File.new_for_path(str(path)))
            except (ValueError, OSError, GLib.Error):
                pass
            self.folder_dialog.connect('response', self.output_chosen)
            self.folder_dialog.show()

        def output_chosen(self, dialog, response):
            try:
                if response == Gtk.ResponseType.ACCEPT:
                    selected = dialog.get_file()
                    path = selected.get_path() if selected else None
                    if path:
                        self.output.set_text(str(Path(path).resolve()))
                        self.status.set_text('Output folder selected.')
                    else:
                        self.status.set_text('Choose a local output folder.')
            finally:
                dialog.destroy()
                self.folder_dialog = None

        def clear_queue(self, *_):
            self.sources.clear()
            self.refresh()

        def choose(self, *_):
            self.dialog = Gtk.FileChooserNative(title='Add videos', transient_for=self.window, action=Gtk.FileChooserAction.OPEN, accept_label='Add', cancel_label='Cancel')
            self.dialog.set_select_multiple(True)
            self.dialog.connect('response', self.chosen)
            self.dialog.show()

        def chosen(self, dialog, response):
            if response == Gtk.ResponseType.ACCEPT:
                files = dialog.get_files()
                for index in range(files.get_n_items()):
                    path = files.get_item(index).get_path()
                    if path and path not in self.sources:
                        self.sources.append(path)
                self.refresh()
            dialog.destroy()

        def begin(self, *_):
            destination = self.output.get_text().strip()
            if not destination:
                self.status.set_text('Enter a destination folder.')
                return
            try:
                effective = self.read_settings().overrides(inputs=list(self.sources), output_dir=str(self.destination_path()))
                effective.to_json('kaizen-desktop.json')
            except (ValueError, OSError, TypeError) as exc:
                self.status.set_text(f'Check settings: {exc}')
                return
            self.stop_event.clear()
            self.skip_sources.clear()
            self.job_states.clear()
            self.job_rows.clear()
            while self.live_queue.get_first_child():
                self.live_queue.remove(self.live_queue.get_first_child())
            from .probe import expand_inputs
            try:
                planned = expand_inputs(effective.inputs)
            except (ValueError, OSError) as exc:
                self.status.set_text(str(exc))
                return
            for source in planned:
                row = Adw.ActionRow(title=GLib.markup_escape_text(Path(source).name), subtitle='Queued')
                row.set_title_lines(1)
                remove = Gtk.Button(icon_name='list-remove-symbolic', tooltip_text='Remove queued video', valign=Gtk.Align.CENTER)
                def remove_job(button, path=source, item=row):
                    if self.job_states.get(path, 'queued') == 'queued':
                        self.skip_sources.add(path)
                        item.set_subtitle('Removed from this run')
                        button.set_sensitive(False)
                remove.connect('clicked', remove_job)
                row.add_suffix(remove)
                self.job_rows[source] = (row, remove)
                self.live_queue.append(row)
            self.overall.set_fraction(0)
            self.overall.set_text(f'0 of {len(planned)} videos finished')
            self.stack.set_visible_child_name('tracking')
            self.stop.set_sensitive(True)
            self.preferences.set_sensitive(False)
            self.busy = True
            for widget in (self.add, self.clear, self.output, self.start):
                widget.set_sensitive(False)
            self.status.set_text('Encodingâ€¦ Detailed job results are available in the terminal and manifest.')
            def work():
                try:
                    results = run(effective, on_event=self.post_event, stop_event=self.stop_event, skip_sources=self.skip_sources)
                    failures = sum(r.get('returncode', 0) != 0 for r in results)
                    message = f'Finished: {len(results)} jobs processed, {failures} failed.'
                except Exception as exc:
                    message = f'Encoding stopped: {exc}'
                GLib.idle_add(self.finished, message)
            threading.Thread(target=work, daemon=False).start()

        def finished(self, message):
            self.busy = False
            self.stop.set_sensitive(False)
            self.preferences.set_sensitive(True)
            self.status.set_text(message)
            self.drain_events()
            failed = any(state == 'failed' for state in self.job_states.values())
            incomplete = self.stop_event.is_set() or len(self.job_states) < len(self.job_rows) or message.startswith('Encoding stopped:')
            self.result_page.set_title('Encoding needs attention' if failed else 'Run stopped' if incomplete else 'Encoding complete')
            self.result_page.set_icon_name('dialog-warning-symbolic' if failed or incomplete else 'emblem-ok-symbolic')
            self.result_page.set_description(message)
            self.stack.set_visible_child_name('results')
            for widget in (self.add, self.clear, self.output):
                widget.set_sensitive(True)
            self.refresh()
            return False

        def read_settings(self):
            values = {}
            for name, (row, original) in self.settings.items():
                if isinstance(row, Adw.ComboRow):
                    text = row.get_selected_item().get_string()
                    value = text.split(',') if isinstance(original, list) else text
                elif isinstance(row, Adw.SpinRow):
                    value = type(original)(row.get_value())
                elif isinstance(original, bool):
                    value = row.get_active()
                else:
                    text = row.get_text().strip()
                    value = [part.strip() for part in text.split(',')] if isinstance(original, list) else type(original)(text)
                values[name] = value
            return cfg.overrides(**values)

        def save_settings(self, *_):
            try:
                self.read_settings().overrides(inputs=list(self.sources), output_dir=str(self.destination_path())).to_json('kaizen-desktop.json')
                self.status.set_text('Settings saved.')
            except (ValueError, OSError, TypeError) as exc:
                self.status.set_text(f'Could not save settings: {exc}')

        def post_event(self, event):
            try:
                self.events.put_nowait(event)
            except queue.Full:
                pass  # Never block encoding on a slow or hidden UI.

        def drain_events(self):
            for _ in range(200):
                try:
                    event = self.events.get_nowait()
                except queue.Empty:
                    break
                lane = event.get('lane', 'cpu')
                state = self.details.setdefault(lane, {})
                state.update(event)
                kind = event['type']
                if kind in ('command', 'log', 'finished', 'started'):
                    text = event.get('text') or str(event)
                    buffer = self.log.get_buffer()
                    buffer.insert(buffer.get_end_iter(), text + '\n')
                    if buffer.get_line_count() > 1500:
                        buffer.delete(buffer.get_start_iter(), buffer.get_iter_at_line(500).iter)
                if kind in ('started', 'finished'):
                    source = event['input']
                    self.job_states[source] = ('failed' if event.get('returncode', 0) else 'finished') if kind == 'finished' else 'active'
                    if source in self.job_rows:
                        row, remove = self.job_rows[source]
                        row.set_subtitle(f"{lane.upper()} · {self.job_states[source]}")
                        remove.set_sensitive(False)
                    count = sum(v in ('finished', 'failed') for v in self.job_states.values())
                    total = len(self.job_rows)
                    self.overall.set_fraction(count / total if total else 0)
                    self.overall.set_text(f'{count} of {total} videos finished')
                    if kind == 'finished':
                        self.lane_bars[lane].set_fraction(1 if event.get('returncode') == 0 else 0)
                        self.lane_bars[lane].set_text('Completed' if event.get('returncode') == 0 else 'Failed — see diagnostics')
                if kind == 'progress':
                    try:
                        seconds = float(state.get('out_time_us', 0)) / 1000000
                        duration = float(state.get('duration', 0))
                        speed = float(str(state.get('speed', '0')).rstrip('x'))
                        percent = f'{min(100, seconds / duration * 100):.1f}%' if duration else 'unknown'
                        eta = f'{max(0, duration-seconds)/speed:.0f}s' if speed > 0 and duration else 'unknown'
                        text = (f"{lane.upper()} · {Path(state['input']).name} · {percent}\n"
                                f"Frame {state.get('frame', '?')} · {state.get('fps', '?')} FPS · {state.get('speed', '?')} speed\n"
                                f"Bitrate {state.get('bitrate', '?')} · Bytes {state.get('total_size', '?')} · ETA {eta}\n"
                                f"Encoded {seconds:.1f}s · Elapsed {state.get('elapsed', 0):.1f}s · Dropped {state.get('drop_frames', '?')}")
                        self.lane_labels[lane].set_text(text)
                        if state.get('phase') == 'encoding' and duration:
                            self.lane_bars[lane].set_fraction(min(1, max(0, seconds / duration)))
                            self.lane_bars[lane].set_text(f'{percent} · About {eta} remaining')
                        else:
                            self.lane_bars[lane].pulse()
                            self.lane_bars[lane].set_text('Checking sample quality')
                    except (ValueError, TypeError):
                        pass
                elif kind in ('started', 'finished'):
                    if kind == 'started':
                        self.details[lane] = dict(event)
                    self.lane_labels[lane].set_text(f"{lane.upper()} · {Path(event['input']).name} · {kind}" + (f" · exit {event.get('returncode')}" if kind == 'finished' else ' · probing / quality sampling'))
            return True

        def close_requested(self, *_):
            if self.busy or self.workbench_state['busy']:
                self.status.set_text('Encoding is still running. Keep this window open until jobs finish.')
            return self.busy or self.workbench_state['busy']

    app = Application()
    if test_hook is not None:
        app.connect_after('activate', lambda application: test_hook(application))
    return app.run([])
