"""Local format/audio/subtitle/concat/bitstream workflow integration coverage."""
import subprocess
from kaizen.workflows import WORKFLOWS,compose_workflow
from kaizen.inspection import inspect_media


def test_format_audio_subtitle_concat_and_bitstream_workflows(tmp_path):
    source=tmp_path/'source.mp4'
    made=subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=64x64:rate=10','-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','1','-c:v','libx264','-c:a','aac',str(source)],capture_output=True,text=True,timeout=30)
    assert made.returncode==0,made.stderr
    subtitle=tmp_path/'track.srt'; subtitle.write_text('1\n00:00:00,000 --> 00:00:00,800\nExample subtitle\n')
    concat=tmp_path/'list.ffconcat'; concat.write_text('ffconcat version 1.0\n'+''.join("file '"+source.as_posix()+"'\n" for _ in range(2)))
    cases=[
        ('Video · Pixel format','pixels.mkv',{'Video codec':'libx264','Pixel format':'yuv444p'}),
        ('Audio · Sample and channel format','audio.wav',{'Audio codec':'pcm_s16le','Sample format':'s16','Sample rate':'48000','Channel layout':'stereo'}),
        ('Audio · Loudness normalisation','normal.mp4',{}),
        ('Subtitles · Add track','subtitles.mkv',{'Subtitle file':str(subtitle),'Subtitle codec':'srt'}),
        ('Subtitles · Extract','extracted.srt',{}),
        ('Multiple inputs · Concatenate','concat.mp4',{'Concat list':str(concat)}),
        ('Bitstream · Transform','annexb.ts',{'Bitstream filter':'h264_mp4toannexb'}),
    ]
    for title,filename,extra in cases:
        output=tmp_path/filename
        input_path=tmp_path/'subtitles.mkv' if title=='Subtitles · Extract' else source
        values={'Input':str(input_path),'Output':str(output),**extra}
        workflow=next(w for w in WORKFLOWS if w.title==title)
        result=subprocess.run(['ffmpeg',*compose_workflow(workflow,values)],capture_output=True,text=True,timeout=30)
        assert result.returncode==0,(title,result.stderr)
        assert output.stat().st_size>0
    pixels=inspect_media('ffprobe',str(tmp_path/'pixels.mkv'))
    assert next(s for s in pixels['streams'] if s['codec_type']=='video')['pix_fmt']=='yuv444p'
    audio=inspect_media('ffprobe',str(tmp_path/'audio.wav'))['streams'][0]
    assert audio['sample_rate']=='48000' and audio['channels']==2
    subtitles=inspect_media('ffprobe',str(tmp_path/'subtitles.mkv'))['streams']
    assert any(s['codec_type']=='subtitle' for s in subtitles)
    assert float(inspect_media('ffprobe',str(tmp_path/'concat.mp4'))['format']['duration'])>1.5
