"""Append-only audit logger. Every pipeline stage writes a JSONL record."""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()


class AuditLog:
    """Tamper-evident-ish JSONL audit log with monotonic event ids."""

    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._counter = 0

    def write(self, event: str, **fields: Any) -> None:
        with _LOCK:
            self._counter += 1
            record = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "seq": self._counter,
                "pid": os.getpid(),
                "event": event,
                **fields,
            }
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, default=str) + "\n")
