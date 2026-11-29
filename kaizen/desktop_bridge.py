"""One-run JSON-lines bridge for the native desktop process."""
import contextlib
import json
import sys
import threading

from . import update_bridge
from .config import Config
from .pipeline import run


def _is_bridge_mode(argv):
    """Non-encoding modes are selected by argv, never by a stdin config line."""
    return '--update' in argv or '--ffmpeg-options' in argv


def main(argv=None, stdin=None, stdout=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    input_stream = sys.stdin if stdin is None else stdin
    output = sys.stdout if stdout is None else stdout
    lock = threading.Lock()

    def emit(event):
        with lock:
            output.write(json.dumps(event, ensure_ascii=True) + '\n')
            output.flush()

    # WinUI/GTK send update and ffmpeg-options as argv flags with no JSON config
    # line on stdin. Dispatch them before reading stdin so we never block, and
    # emit exactly one JSON line for the native process to consume.
    if _is_bridge_mode(argv):
        try:
            payload = update_bridge.dispatch(argv)
        except Exception as exc:
            payload = {'mode': 'error', 'type': 'error', 'ok': False,
                       'success': False,
                       'error': f'{type(exc).__name__}: {exc}'}
        emit(payload)
        return 0 if not payload.get('error') else 1

    stop = threading.Event()
    try:
        cfg = Config(**json.loads(input_stream.readline()))
        if '--validate' in argv:
            emit({'type': 'valid'})
            return 0
        def controls():
            for line in input_stream:
                if line.strip() == 'stop':
                    stop.set()
        threading.Thread(target=controls, daemon=True).start()
        with contextlib.redirect_stdout(sys.stderr):
            results = run(cfg, on_event=emit, stop_event=stop)
        emit({'type': 'complete', 'count': len(results),
              'failures': sum(row.get('returncode', 0) != 0 for row in results), 'stopped': stop.is_set()})
    except Exception as exc:
        emit({'type': 'fatal', 'text': str(exc)})
        return 1
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
