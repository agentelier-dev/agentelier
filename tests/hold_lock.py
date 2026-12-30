"""Signal when a subprocess helper holds a lock so the parent can test cleanup."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "agentelier"))
from runtime import file_lock  # noqa: E402

with file_lock(Path(sys.argv[1]), create=True):
    print("ready", flush=True)
    time.sleep(10)
