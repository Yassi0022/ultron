from pathlib import Path

from ..sandbox import resolve_safe


def _display_path(target: Path, root: str | Path) -> str:
    try:
        return str(target.relative_to(Path(root).resolve()))
    except ValueError:
        return str(target)


def write_file(path: str, content: str, root: str | Path = '.', overwrite: bool = False) -> dict:
    target = resolve_safe(root, path)
    created = not target.exists()
    if not created and target.is_dir():
        raise PermissionError('il percorso è una directory, non un file')
    if not created and not overwrite:
        raise PermissionError(f'il file esiste già: serve overwrite=True -> {path}')
    target.parent.mkdir(parents=True, exist_ok=True)
    data = content.encode('utf-8')
    target.write_bytes(data)
    return {'path': _display_path(target, root), 'bytes': len(data), 'created': created}


def append_file(path: str, content: str, root: str | Path = '.') -> dict:
    target = resolve_safe(root, path)
    if target.exists() and target.is_dir():
        raise PermissionError('il percorso è una directory, non un file')
    target.parent.mkdir(parents=True, exist_ok=True)
    data = content.encode('utf-8')
    with target.open('ab') as file:
        file.write(data)
    return {'path': _display_path(target, root), 'bytes_added': len(data)}
