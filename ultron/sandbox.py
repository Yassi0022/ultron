"""Confinamento dei percorsi e runner allowlisted senza shell."""
from __future__ import annotations
import subprocess
import sys
from pathlib import Path
from typing import Sequence

def resolve_safe(root: str | Path, path: str | Path) -> Path:
    root_path = Path(root).expanduser().resolve()
    candidate = Path(path).expanduser()
    if ".." in candidate.parts:
        raise PermissionError("Il percorso non può contenere '..'.")
    target = candidate.resolve() if candidate.is_absolute() else (root_path / candidate).resolve()
    try:
        target.relative_to(root_path)
    except ValueError as exc:
        raise PermissionError(f"Percorso fuori dalla root consentita: {path}") from exc
    return target

def is_command_allowed(script: str, allowed_scripts: Sequence[str]) -> bool:
    name = str(script)
    return bool(name) and name == Path(name).name and "/" not in name and "\\" not in name and not name.startswith(".") and name.endswith(".py") and name in allowed_scripts

def run_script(scripts_dir: str | Path, allowed_scripts: Sequence[str], script: str, args: Sequence[str] | None = None, confirmed: bool = False, timeout: int = 30) -> dict[str, object]:
    if not is_command_allowed(script, allowed_scripts):
        raise PermissionError(f"Script non autorizzato: {script!r}")
    if confirmed is not True:
        raise PermissionError("Conferma esplicita richiesta per eseguire uno script.")
    if args is None:
        args = ()
    if isinstance(args, (str, bytes)) or not all(isinstance(item, str) for item in args):
        raise ValueError("args deve essere una sequenza di stringhe.")
    root = Path(scripts_dir).expanduser().resolve()
    target = resolve_safe(root, script)
    if target.parent != root or not target.is_file():
        raise PermissionError("Lo script deve essere un file .py direttamente in scripts_dir.")
    try:
        completed = subprocess.run([sys.executable, str(target), *args], cwd=root, shell=False, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(f"Esecuzione di {script} scaduta dopo {timeout} secondi.") from exc
    return {"returncode": completed.returncode, "stdout": completed.stdout[:8000], "stderr": completed.stderr[:8000]}
