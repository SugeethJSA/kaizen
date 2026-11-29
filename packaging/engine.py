"""Frozen Python engine entrypoint.

``runtime.prepare_runtime()`` owns the offline self-test; it exits before this
module imports anything else. Every other mode — including ``--update`` and
``--ffmpeg-options`` — is dispatched by ``kaizen.desktop_bridge.main()``
*before* that bridge reads the stdin config line, so no update network call
ever happens at startup.
"""
from runtime import prepare_runtime
if prepare_runtime(): raise SystemExit(0)
from kaizen.desktop_bridge import main
raise SystemExit(main())
