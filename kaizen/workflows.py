"""Dedicated workflows which hand reviewable jobs to the full FFmpeg workbench."""
from dataclasses import dataclass
import re

@dataclass(frozen=True)
class Workflow:
    title: str
    description: str
    fields: tuple
    arguments: tuple

WORKFLOWS = [
    Workflow('Video · Pixel format', 'Convert pixel format with a selected encoder. Encoder support is checked by FFmpeg.',
        ('Input','Output','Video codec','Pixel format'), ('-i','{Input}','-c:v','{Video codec}','-pix_fmt','{Pixel format}','-c:a','copy','{Output}')),
    Workflow('Audio · Sample and channel format', 'Set sample format, sample rate and channel layout with a compatible audio codec.',
        ('Input','Output','Audio codec','Sample format','Sample rate','Channel layout'), ('-i','{Input}','-vn','-c:a','{Audio codec}','-sample_fmt','{Sample format}','-ar','{Sample rate}','-channel_layout','{Channel layout}','{Output}')),
    Workflow('Subtitles · Add track', 'Mux a subtitle file as a new track. Select a codec compatible with the output container.',
        ('Input','Subtitle file','Output','Subtitle codec'), ('-i','{Input}','-i','{Subtitle file}','-map','0','-map','1:0','-c','copy','-c:s','{Subtitle codec}','{Output}')),

    Workflow('Video · Encode', 'Encode video with a selected codec and copy compatible audio.',
        ('Input','Output','Video codec'), ('-i','{Input}','-c:v','{Video codec}','-c:a','copy','{Output}')),
    Workflow('Container · Remux', 'Change the container without re-encoding streams. Destination compatibility still applies.',
        ('Input','Output'), ('-i','{Input}','-map','0','-c','copy','{Output}')),
    Workflow('Video · Trim', 'Accurately trim by re-encoding video. Times accept seconds or HH:MM:SS.',
        ('Input','Output','Start','Duration'), ('-ss','{Start}','-i','{Input}','-t','{Duration}','-c:v','libx265','-c:a','aac','{Output}')),
    Workflow('Video · Resize', 'Scale to a width and height; -2 preserves aspect ratio with even dimensions.',
        ('Input','Output','Width','Height'), ('-i','{Input}','-vf','scale={Width}:{Height}','-c:v','libx265','-c:a','copy','{Output}')),
    Workflow('Video · Filter graph', 'Apply a full FFmpeg video filter chain. Use installed filter help for parameters.',
        ('Input','Output','Video filter graph'), ('-i','{Input}','-vf','{Video filter graph}','-c:v','libx265','-c:a','copy','{Output}')),
    Workflow('Audio · Encode or extract', 'Choose an audio codec and omit video. Match the codec to the output extension.',
        ('Input','Output','Audio codec'), ('-i','{Input}','-vn','-c:a','{Audio codec}','{Output}')),
    Workflow('Audio · Loudness normalisation', 'Single-pass EBU R128 loudness normalisation. This is not a two-pass loudness measurement.',
        ('Input','Output'), ('-i','{Input}','-af','loudnorm=I=-16:TP=-1.5:LRA=11','-c:v','copy','-c:a','aac','{Output}')),
    Workflow('Audio · Filter graph', 'Apply an audio filter chain while copying compatible video.',
        ('Input','Output','Audio filter graph'), ('-i','{Input}','-af','{Audio filter graph}','-c:v','copy','-c:a','aac','{Output}')),
    Workflow('Subtitles · Extract', 'Extract the first subtitle stream. The output format must support its contents.',
        ('Input','Output'), ('-i','{Input}','-map','0:s:0','{Output}')),
    Workflow('Images · Thumbnail', 'Extract one video frame at a timestamp.',
        ('Input','Output','Start'), ('-ss','{Start}','-i','{Input}','-frames:v','1','{Output}')),
    Workflow('Multiple inputs · Overlay', 'Composite a second video or image on the first. X/Y accept FFmpeg expressions.',
        ('Input','Second input','Output','X','Y'), ('-i','{Input}','-i','{Second input}','-filter_complex','[0:v][1:v]overlay={X}:{Y}[video]','-map','[video]','-map','0:a?','-c:v','libx265','-c:a','aac','{Output}')),
    Workflow('Multiple inputs · Concatenate', 'Read an ffconcat list. Stream-copy concatenation requires matching stream layouts and codecs.',
        ('Concat list','Output'), ('-f','concat','-safe','0','-i','{Concat list}','-c','copy','{Output}')),
    Workflow('Streaming · HLS', 'Produce a local HLS playlist and segments; output should end in .m3u8.',
        ('Input','Output'), ('-i','{Input}','-c:v','libx264','-c:a','aac','-f','hls','-hls_time','6','-hls_playlist_type','vod','{Output}')),
    Workflow('Streaming · RTMP', 'Send to your stream destination. Running the reviewed job transmits media to that address.',
        ('Input','Stream URL'), ('-re','-i','{Input}','-c:v','libx264','-c:a','aac','-f','flv','{Stream URL}')),
    Workflow('Capture · Windows screen', 'Capture the desktop until stopped. Saving a partial recording depends on the container.',
        ('Output','Frame rate'), ('-f','gdigrab','-framerate','{Frame rate}','-i','desktop','-c:v','libx264','{Output}')),
    Workflow('Capture · DirectShow', 'Capture a Windows device using a DirectShow address such as video=Camera Name.',
        ('Device address','Output'), ('-f','dshow','-i','{Device address}','-c:v','libx264','{Output}')),
    Workflow('Bitstream · Transform', 'Apply a video bitstream filter without re-encoding. Use a compatible source and destination.',
        ('Input','Output','Bitstream filter'), ('-i','{Input}','-map','0','-c','copy','-bsf:v','{Bitstream filter}','{Output}')),
    Workflow('Metadata · Title', 'Update a title tag while copying compatible streams.',
        ('Input','Output','Title'), ('-i','{Input}','-map','0','-c','copy','-metadata','title={Title}','{Output}')),
]


def compose_workflow(workflow,values):
    for name in workflow.fields:
        if not values.get(name,'').strip(): raise ValueError(f'Enter {name.lower()}.')
        if '\0' in values[name]: raise ValueError('Null characters are not allowed.')
    args=['-hide_banner']
    # Replace known placeholders literally: braces inside a filter expression remain data.
    for token in workflow.arguments:
        token=re.sub(r'\{([^{}]+)\}',lambda match: values.get(match[1],match[0]),token)
        args.append(token)
    return args


def build_workflows(send_to_workbench):
    from gi.repository import Gtk,Adw,Gio
    page=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=16,margin_top=24,margin_bottom=24,margin_start=24,margin_end=24)
    title=Gtk.Label(label='Media workflows',xalign=0); title.add_css_class('title-1'); page.append(title)
    picker=Gtk.DropDown.new_from_strings([item.title for item in WORKFLOWS]); page.append(picker)
    description=Gtk.Label(xalign=0,wrap=True); page.append(description)
    fields=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12); page.append(fields)
    status=Gtk.Label(xalign=0,wrap=True); page.append(status)
    values={}
    def render(*_):
        while fields.get_first_child(): fields.remove(fields.get_first_child())
        values.clear(); workflow=WORKFLOWS[picker.get_selected()]; description.set_text(workflow.description); status.set_text('')
        group=Adw.PreferencesGroup()
        defaults={'Pixel format':'yuv420p','Sample format':'s16','Sample rate':'48000','Channel layout':'stereo','Subtitle codec':'srt','Video codec':'libx265','Audio codec':'aac','Start':'0','Duration':'10','Width':'1280','Height':'-2','X':'10','Y':'10','Frame rate':'30'}
        for name in workflow.fields:
            dropdowns={
                'Video codec':['libx265','libx264','hevc_qsv','hevc_nvenc','av1_qsv','libsvtav1','copy'],
                'Audio codec':['aac','libopus','flac','pcm_s16le','copy'],
                'Subtitle codec':['srt','ass','mov_text','webvtt','copy'],
                'Pixel format':['yuv420p','yuv420p10le','yuv422p','yuv444p','nv12','p010le','rgb24'],
                'Sample format':['u8','s16','s32','s64','flt','dbl','u8p','s16p','s32p','s64p','fltp','dblp'],
                'Channel layout':['mono','stereo','2.1','3.0','4.0','5.0','5.1','7.1'],
            }
            if name in dropdowns:
                row=Adw.ComboRow(title=name,model=Gtk.StringList.new(dropdowns[name]))
                row.set_selected(dropdowns[name].index(defaults.get(name,dropdowns[name][0])))
            else: row=Adw.EntryRow(title=name,text=defaults.get(name,''))
            values[name]=row
            if name in ('Input','Second input','Concat list','Subtitle file','Output'):
                button=Gtk.Button(icon_name='folder-open-symbolic',valign=Gtk.Align.CENTER,tooltip_text='Choose '+name.lower())
                def choose(_button,row=row,name=name):
                    action=Gtk.FileChooserAction.SAVE if name=='Output' else Gtk.FileChooserAction.OPEN
                    dialog=Gtk.FileChooserNative(title='Choose '+name.lower(),transient_for=page.get_root(),action=action,accept_label='Choose',cancel_label='Cancel')
                    def response(dialog,result):
                        if result==Gtk.ResponseType.ACCEPT and dialog.get_file() and dialog.get_file().get_path(): row.set_text(dialog.get_file().get_path())
                        dialog.destroy()
                    dialog.connect('response',response); dialog.show()
                    row._dialog=dialog
                button.connect('clicked',choose); row.add_suffix(button)
            group.add(row)
        fields.append(group)
    picker.connect('notify::selected',render); render()
    review=Gtk.Button(label='Review job in workbench',halign=Gtk.Align.END); review.add_css_class('suggested-action'); page.append(review)
    def compose(*_):
        try: send_to_workbench(compose_workflow(WORKFLOWS[picker.get_selected()],{name:row.get_selected_item().get_string() if isinstance(row,Adw.ComboRow) else row.get_text() for name,row in values.items()}))
        except ValueError as exc: status.set_text(str(exc))
    review.connect('clicked',compose)
    return page
