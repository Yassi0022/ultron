"""Configurazione locale con parser dotenv minimale e senza dipendenze."""
from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8765
    log_level: str = "INFO"
    workspace: Path = Path("./sandbox")
    scripts_dir: Path = Path("./scripts")
    allowed_scripts: tuple[str, ...] = ()
    script_timeout: int = 30
    max_read_bytes: int = 65536
    token: str | None = None

def _read_dotenv(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return result
    for num, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            raise ValueError(f"dotenv riga {num}: atteso KEY=VALORE")
        key, value = (part.strip() for part in line.split("=", 1))
        if not key or not key.replace("_", "a").isalnum() or key[0].isdigit():
            raise ValueError(f"dotenv riga {num}: nome variabile non valido {key!r}")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            quote, value = value[0], value[1:-1]
            if quote == '"':
                value = value.replace(r"\n", "\n").replace(r"\t", "\t").replace(r'\"', '"').replace(r"\\", "\\")
        else:
            marker = value.find(" #")
            if marker >= 0:
                value = value[:marker].rstrip()
        result[key] = value
    return result

def _positive_int(name: str, value: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} deve essere un intero positivo (ricevuto {value!r})") from exc
    if number <= 0:
        raise ValueError(f"{name} deve essere maggiore di zero (ricevuto {number})")
    return number

def load(environ: Mapping[str, str] | None = None, dotenv_path: str | Path | None = None) -> Settings:
    values = _read_dotenv(Path(dotenv_path) if dotenv_path is not None else Path(".env"))
    values.update(dict(os.environ if environ is None else environ))
    scripts = tuple(item.strip() for item in values.get("ULTRON_ALLOWED_SCRIPTS", "").split(",") if item.strip())
    token = values.get("ULTRON_TOKEN", "").strip() or None
    return Settings(
        host=values.get("ULTRON_HOST", "127.0.0.1").strip(),
        port=_positive_int("ULTRON_PORT", values.get("ULTRON_PORT", "8765")),
        log_level=values.get("ULTRON_LOG_LEVEL", "INFO").strip().upper(),
        workspace=Path(values.get("ULTRON_WORKSPACE", "./sandbox")).expanduser(),
        scripts_dir=Path(values.get("ULTRON_SCRIPTS_DIR", "./scripts")).expanduser(),
        allowed_scripts=scripts, script_timeout=_positive_int("ULTRON_SCRIPT_TIMEOUT", values.get("ULTRON_SCRIPT_TIMEOUT", "30")),
        max_read_bytes=_positive_int("ULTRON_MAX_READ_BYTES", values.get("ULTRON_MAX_READ_BYTES", "65536")), token=token,
    )
