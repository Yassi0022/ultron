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

    def run(self, script: str, args: Sequence[str] | None = None, confirmed: bool = False) -> dict[str, object]:
        return run_script(self.scripts_dir, self.allowed_scripts, script, args=args, confirmed=confirmed, timeout=self.timeout)
