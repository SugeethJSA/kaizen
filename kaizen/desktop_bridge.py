"""One-run JSON-lines bridge for the native desktop process."""
import contextlib
import json
import sys
import threading
from .config import Config
from .pipeline import run


def main():
    lock = threading.Lock()
    output = sys.stdout
    def emit(event):
        with lock:
            output.write(json.dumps(event, ensure_ascii=True) + '\n')
            output.flush()
    stop = threading.Event()
    try:
        cfg = Config(**json.loads(sys.stdin.readline()))
        if '--validate' in sys.argv:
            emit({'type':'valid'})
            return 0
        def controls():
            for line in sys.stdin:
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
