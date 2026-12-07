"""Avvio del demone HTTP locale di Ultron."""
from __future__ import annotations

import ipaddress
import logging
import sys

from ultron.config import Settings, load
from ultron.daemon import create_server
from ultron.logging_config import configure_logging


def validate_settings(settings: Settings) -> None:
    token = settings.token
    if not isinstance(token, str) or len(token) < 24:
        raise ValueError("ULTRON_TOKEN deve contenere almeno 24 caratteri.")

    host = settings.host.strip()
    if host.casefold() == "localhost":
        return
    try:
        address = ipaddress.ip_address(host)
    except ValueError as exc:
        raise ValueError("ULTRON_HOST deve essere localhost o un indirizzo loopback.") from exc
    if not address.is_loopback or address.version != 4:
        raise ValueError("ULTRON_HOST deve essere localhost o un indirizzo IPv4 loopback.")


def main() -> int:
    settings = load()
    validate_settings(settings)
    configure_logging(
        settings.log_level,
        log_dir=settings.log_dir,
        max_bytes=settings.log_max_bytes,
        backup_count=settings.log_backup_count,
    )
    server = create_server(settings)
    logging.info("Ultron in ascolto su %s:%s", settings.host, settings.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logging.info("Arresto di Ultron richiesto dall'utente.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValueError as exc:
        print(f"Configurazione non valida: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
