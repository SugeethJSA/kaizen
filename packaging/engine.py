from runtime import prepare_runtime
if prepare_runtime(): raise SystemExit(0)
from kaizen.desktop_bridge import main
raise SystemExit(main())
