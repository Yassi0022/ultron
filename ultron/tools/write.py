"""Strumenti di scrittura confinati alla workspace."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..sandbox import resolve_safe


def _display_path(target: Path, root: str | Path) -> str:
    try:
        return str(target.relative_to(Path(root).resolve()))
    except ValueError:
        return str(target)


def write_file(
    path: str,
    content: str,
    root: str | Path = '.',
    overwrite: bool = False,
) -> dict[str, Any]:
    if not isinstance(path, (str, Path)) or not str(path).strip():
        return {'ok': False, 'error': 'path non valido.'}
    if not isinstance(content, str):
        return {'ok': False, 'error': 'content deve essere una stringa.'}
    try:
        target = resolve_safe(root, path)
        created = not target.exists()
        if not created and target.is_dir():
            return {'ok': False, 'error': 'il percorso è una directory, non un file'}
        if not created and not overwrite:
            return {'ok': False, 'error': f'il file esiste già: serve overwrite=True -> {path}'}
        target.parent.mkdir(parents=True, exist_ok=True)
        data = content.encode('utf-8')
        target.write_bytes(data)
        return {
            'ok': True,
            'path': _display_path(target, root),
            'bytes': len(data),
            'created': created,
        }
    except (PermissionError, ValueError, TypeError, OSError) as exc:
        return {'ok': False, 'error': str(exc)}


def append_file(
    path: str,
    content: str,
    root: str | Path = '.',
) -> dict[str, Any]:
    if not isinstance(path, (str, Path)) or not str(path).strip():
        return {'ok': False, 'error': 'path non valido.'}
    if not isinstance(content, str):
        return {'ok': False, 'error': 'content deve essere una stringa.'}
    try:
        target = resolve_safe(root, path)
        if target.exists() and target.is_dir():
            return {'ok': False, 'error': 'il percorso è una directory, non un file'}
        target.parent.mkdir(parents=True, exist_ok=True)
        data = content.encode('utf-8')
        with target.open('ab') as file:
            file.write(data)
        return {
            'ok': True,
            'path': _display_path(target, root),
            'bytes_added': len(data),
        }
    except (PermissionError, ValueError, TypeError, OSError) as exc:
        return {'ok': False, 'error': str(exc)}
