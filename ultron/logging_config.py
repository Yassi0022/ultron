"""Logger standard con timestamp e rotazione su file."""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


def configure_logging(
    level: str = "INFO",
    log_dir: str | Path | None = "logs",
    max_bytes: int = 1_048_576,
    backup_count: int = 5,
) -> None:
    numeric = getattr(logging, str(level).upper(), None)
    if not isinstance(numeric, int):
        raise ValueError(f"Livello di log non valido: {level!r}")
    if max_bytes <= 0:
        raise ValueError(f"max_bytes deve essere positivo (ricevuto {max_bytes})")
    if backup_count < 0:
        raise ValueError(f"backup_count non può essere negativo (ricevuto {backup_count})")

    if hasattr(logging, "logAsyncioTasks"):
        logging.logAsyncioTasks = False

    root = logging.getLogger()
    for existing in list(root.handlers):
        root.removeHandler(existing)
        try:
            existing.close()
        except Exception:
            pass

    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
    )

    handlers: list[logging.Handler] = []
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    handlers.append(stream_handler)

    if log_dir is not None:
        try:
            directory = Path(log_dir)
            directory.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                directory / "ultron.log",
                maxBytes=max_bytes,
                backupCount=backup_count,
                encoding="utf-8",
            )
            file_handler.setFormatter(formatter)
            handlers.append(file_handler)
        except OSError as exc:
            print(
                f"Ultron: impossibile aprire il file di log ({exc}); uso solo console.",
                file=sys.stderr,
                flush=True,
            )

    root.setLevel(numeric)
    for handler in handlers:
        root.addHandler(handler)
