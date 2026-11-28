"""Full-source encode + full-reference VMAF; local evidence only."""
import json, subprocess, threading, time, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from kaizen.config import Config
from kaizen.pipeline import run
from kaizen.probe import probe
from kaizen.quality import measure_vmaf
root=Path('test-runs')/time.strftime('%Y%m%d-%H%M%S'); root.mkdir(parents=True)
source=Path.home()/'Videos'/'IEEE Response Quest Video Submission - ResQNet.mp4'
stat=source.stat(); start=time.time(); stop=threading.Event()
def telemetry():
    with (root/'telemetry.jsonl').open('w') as log:
        while not stop.is_set():
            cmd="Get-CimInstance Win32_PerfFormattedData_Counters_ProcessorInformation | Where-Object Name -eq '_Total' | Select-Object PercentProcessorTime,ProcessorFrequency,PercentofMaximumFrequency | ConvertTo-Json -Compress"
            p=subprocess.run(['powershell','-NoProfile','-Command',cmd],capture_output=True,text=True)
            log.write(json.dumps({'elapsed':time.time()-start,'cpu':p.stdout.strip()})+'\n'); log.flush()
            stop.wait(10)
thread=threading.Thread(target=telemetry); thread.start()
report={'thermal_status':'UNAVAILABLE: ACPI temperature sensor not exposed', 'contending_cpu_encodes':2,'source':str(source)}
try:
    cfg=Config(inputs=[str(source)],lanes=['gpu'],gpu_encoder='hevc_qsv',target_vmaf=0,
        output_dir=str(root/'encoded'),manifest=str(root/'manifest.jsonl'))
    with (root/'progress.jsonl').open('w') as stream:
        def event(e): stream.write(json.dumps(e)+'\n'); stream.flush()
        results=run(cfg,on_event=event)
    entry=results[0]; report['encode']=entry
    if entry['returncode']==0:
        report['output_probe']=probe(entry['output'])
        print('ENCODE COMPLETE; full-reference VMAF running',flush=True)
        report['full_length_vmaf']=measure_vmaf(cfg,str(source),entry['output'],0,probe(source)['duration'])
        decoded=subprocess.run(['ffmpeg','-v','error','-i',entry['output'],'-f','null','-'],capture_output=True,text=True)
        report['full_decode_returncode']=decoded.returncode
        report['decode_errors']=decoded.stderr
    report['source_unchanged']=(source.stat().st_size,source.stat().st_mtime_ns)==(stat.st_size,stat.st_mtime_ns)
finally:
    stop.set(); thread.join(); report['wall_seconds']=time.time()-start
    (root/'report.json').write_text(json.dumps(report,indent=2))
    print(json.dumps({'report':str(root/'report.json'),**report},indent=2),flush=True)
