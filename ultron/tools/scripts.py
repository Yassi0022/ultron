"""Runner per script Python locali allowlisted."""
from __future__ import annotations

from pathlib import Path
from typing import Sequence

from ..sandbox import run_script


class ScriptTool:
    def __init__(self, scripts_dir: str | Path, allowed_scripts: Sequence[str], timeout: int = 30) -> None:
        self.scripts_dir = Path(scripts_dir)
        self.allowed_scripts = tuple(allowed_scripts)
        self.timeout = timeout

    def run(
        self,
        script: str,
        args: Sequence[str] | None = None,
        confirmed: bool = False,
    ) -> dict[str, object]:
        try:
            result = run_script(
                self.scripts_dir,
                self.allowed_scripts,
                script,
                args=args,
                confirmed=confirmed,
                timeout=self.timeout,
            )
            ok = result.get("returncode") == 0
            payload: dict[str, object] = {"ok": ok, **result}
            if not ok:
                payload["error"] = str(
                    result.get("stderr") or f"Script terminato con codice {result.get('returncode')}"
                )
            return payload
        except (PermissionError, ValueError, TimeoutError, OSError) as exc:
            return {"ok": False, "error": str(exc)}
