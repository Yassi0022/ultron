"""Strumenti filesystem in sola lettura confinati a una root."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..sandbox import resolve_safe


def _workspace_root(root: str | Path) -> Path:
    root_path = Path(root).expanduser().resolve()
    root_path.mkdir(parents=True, exist_ok=True)
    return root_path


def _entry(path: Path) -> dict[str, Any]:
    info = path.stat()
    return {
        "name": path.name,
        "type": "directory" if path.is_dir() else "file",
        "size": info.st_size,
        "mtime": datetime.fromtimestamp(info.st_mtime, tz=timezone.utc).isoformat(),
    }


def list_directory(path: str = ".", root: str | Path = ".") -> dict[str, Any]:
    if not isinstance(path, (str, Path)):
        return {"ok": False, "error": "path deve essere una stringa."}
    try:
        root_path = _workspace_root(root)
        base = resolve_safe(root_path, path)
        if not base.exists():
            base.mkdir(parents=True, exist_ok=True)
            return {"ok": True, "path": str(path), "entries": []}
        if not base.is_dir():
            return {"ok": False, "error": f"Non è una directory: {path}"}
        result: list[dict[str, Any]] = []
        for child in sorted(base.iterdir(), key=lambda item: item.name.casefold()):
            result.append(_entry(resolve_safe(root_path, child)))
            if len(result) == 200:
                break
        return {"ok": True, "path": str(path), "entries": result}
    except (PermissionError, NotADirectoryError, ValueError, OSError) as exc:
        return {"ok": False, "error": str(exc)}


def read_file(path: str, root: str | Path = ".", max_bytes: int = 65536) -> dict[str, Any]:
    if not isinstance(path, (str, Path)) or not str(path).strip():
        return {"ok": False, "error": "path non valido."}
    if not isinstance(max_bytes, int) or isinstance(max_bytes, bool) or max_bytes <= 0:
        return {"ok": False, "error": "max_bytes deve essere positivo."}
    try:
        root_path = _workspace_root(root)
        target = resolve_safe(root_path, path)
        if target.is_dir():
            return {"ok": False, "error": f"Il percorso è una directory: {path}"}
        if not target.is_file():
            return {"ok": False, "error": f"File non trovato: {path}"}
        with target.open("rb") as stream:
            data = stream.read(max_bytes + 1)
        truncated = len(data) > max_bytes
        selected = data[:max_bytes] if truncated else data
        if b"\x00" in selected:
            return {"ok": False, "error": "Il file sembra binario; sono supportati solo file UTF-8."}
        try:
            text = selected.decode("utf-8")
            return {"ok": True, "path": str(path), "content": text, "truncated": truncated}
        except UnicodeDecodeError:
            if truncated:
                for trim in range(1, min(4, len(selected) + 1)):
                    try:
                        text = selected[:-trim].decode("utf-8")
                        return {"ok": True, "path": str(path), "content": text, "truncated": True}
                    except UnicodeDecodeError:
                        continue
            return {
                "ok": False,
                "error": "Il file non contiene testo UTF-8 valido (file binario o codifica non supportata).",
            }
    except (PermissionError, FileNotFoundError, IsADirectoryError, ValueError, OSError) as exc:
        return {"ok": False, "error": str(exc)}


def tree(path: str = ".", root: str | Path = ".", depth: int = 2) -> dict[str, Any]:
    if not isinstance(path, (str, Path)):
        return {"ok": False, "error": "path deve essere una stringa."}
    if not isinstance(depth, int) or isinstance(depth, bool) or depth < 0:
        return {"ok": False, "error": "depth non può essere negativo."}
    try:
        root_path = _workspace_root(root)
        base = resolve_safe(root_path, path)
        if not base.exists():
            base.mkdir(parents=True, exist_ok=True)
            return {"ok": True, "path": str(path), "entries": []}
        if not base.is_dir():
            return {"ok": False, "error": f"Non è una directory: {path}"}
        result: list[dict[str, Any]] = []

        def visit(directory: Path, levels: int) -> None:
            if levels <= 0 or len(result) >= 500:
                return
            for child in sorted(directory.iterdir(), key=lambda item: item.name.casefold()):
                safe = resolve_safe(root_path, child)
                result.append(
                    {
                        "path": safe.relative_to(root_path).as_posix(),
                        "type": "directory" if safe.is_dir() else "file",
                    }
                )
                if len(result) >= 500:
                    return
                if safe.is_dir():
                    visit(safe, levels - 1)
                    if len(result) >= 500:
                        return

        visit(base, depth)
        return {"ok": True, "path": str(path), "entries": result}
    except (PermissionError, NotADirectoryError, ValueError, OSError) as exc:
        return {"ok": False, "error": str(exc)}
