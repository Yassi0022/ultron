"""Audit JSONL per azioni, con fallback stdout."""
from __future__ import annotations
import json
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
_LOCK = threading.Lock()

def log_action(tool: str, parameters: Any, result: Any, duration_ms: float, ip: str, log_dir: str | Path = "logs") -> None:
    record = {"timestamp": datetime.now(timezone.utc).isoformat(), "tool": tool, "parameters": parameters, "result": result, "duration_ms": round(float(duration_ms), 3), "ip": ip}
    line = json.dumps(record, ensure_ascii=False, default=str, separators=(",", ":"))
    with _LOCK:
        try:
            directory = Path(log_dir)
            directory.mkdir(parents=True, exist_ok=True)
            with (directory / "actions.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(line + "\n")
        except Exception as exc:
            try:
                print(line, file=sys.stdout, flush=True)
                print(f"Ultron: log non scrivibile ({exc}); usato stdout.", file=sys.stderr, flush=True)
            except Exception:
                pass
