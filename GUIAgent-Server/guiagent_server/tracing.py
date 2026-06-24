"""Local JSONL tracing for GUIAgent server protocol diagnostics."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import threading
from typing import Any


class TraceRecorder:
    """Append summarized structured events to one local JSONL trace file."""

    def __init__(self, trace_dir: Path, prefix: str = "server") -> None:
        self.trace_dir = Path(trace_dir)
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.path = self.trace_dir / f"{prefix}_{timestamp}.jsonl"
        self._lock = threading.Lock()
        self._seq = 0

    def record(self, event: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._seq += 1
            entry = {
                "seq": self._seq,
                "time": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                "event": event,
                "payload": summarize_payload(payload),
            }
            with self.path.open("a", encoding="utf-8") as trace_file:
                trace_file.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")))
                trace_file.write("\n")
            return entry


def summarize_payload(value: Any) -> Any:
    if isinstance(value, dict):
        summarized: dict[str, Any] = {}
        for key, item in value.items():
            if key == "base64" and isinstance(item, str):
                summarized["base64Bytes"] = len(item)
            else:
                summarized[key] = summarize_payload(item)
        return summarized
    if isinstance(value, list):
        return [summarize_payload(item) for item in value]
    return value
