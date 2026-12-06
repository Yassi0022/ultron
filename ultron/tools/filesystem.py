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
    return {"name": path.name, "type": "directory" if path.is_dir() else "file", "size": info.st_size, "mtime": datetime.fromtimestamp(info.st_mtime, tz=timezone.utc).isoformat()}


def list_directory(path: str = ".", root: str | Path = ".") -> list[dict[str, Any]]:
    root_path = _workspace_root(root)
    base = resolve_safe(root_path, path)
    if not base.exists():
        base.mkdir(parents=True, exist_ok=True)
        return []
    if not base.is_dir():
        raise NotADirectoryError(str(path))
    result = []
    for child in sorted(base.iterdir(), key=lambda item: item.name.casefold()):
        result.append(_entry(resolve_safe(root_path, child)))
        if len(result) == 200:
            break
    return result


def read_file(path: str, root: str | Path = ".", max_bytes: int = 65536) -> str:
    if max_bytes <= 0:
        raise ValueError("max_bytes deve essere positivo.")
    root_path = _workspace_root(root)
    target = resolve_safe(root_path, path)
    if not target.is_file():
        raise FileNotFoundError(str(path))
    with target.open("rb") as stream:
        data = stream.read(max_bytes + 1)
    truncated = len(data) > max_bytes
    selected = data[:max_bytes] if truncated else data
    if b"\x00" in selected:
        raise ValueError("Il file sembra binario; sono supportati solo file UTF-8.")
    try:
        return selected.decode("utf-8")
    except UnicodeDecodeError as exc:
        if truncated:
            for trim in range(1, min(4, len(selected) + 1)):
                try:
                    return selected[:-trim].decode("utf-8")
                except UnicodeDecodeError:
                    continue
        raise ValueError("Il file non contiene testo UTF-8 valido (file binario o codifica non supportata).") from exc


def tree(path: str = ".", root: str | Path = ".", depth: int = 2) -> list[dict[str, Any]]:
    if depth < 0:
        raise ValueError("depth non può essere negativo.")
    root_path = _workspace_root(root)
    base = resolve_safe(root_path, path)
    if not base.exists():
        base.mkdir(parents=True, exist_ok=True)
        return []
    if not base.is_dir():
        raise NotADirectoryError(str(path))
    result: list[dict[str, Any]] = []

    def visit(directory: Path, levels: int) -> None:
        if levels <= 0 or len(result) >= 500:
            return
        for child in sorted(directory.iterdir(), key=lambda item: item.name.casefold()):
            safe = resolve_safe(root_path, child)
            result.append({"path": safe.relative_to(root_path).as_posix(), "type": "directory" if safe.is_dir() else "file"})
            if len(result) >= 500:
                return
            if safe.is_dir():
                visit(safe, levels - 1)
                if len(result) >= 500:
                    return

    visit(base, depth)
    return result
