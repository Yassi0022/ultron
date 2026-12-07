"""Bridge Discord per il controllo remoto di Ultron."""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

DISCORD_API = "https://discord.com/api/v10"
POLL_INTERVAL = 3
MAX_MESSAGE_LEN = 1900

logger = logging.getLogger(__name__)


def _load_dotenv(path=".env") -> None:
    dotenv_path = Path(path)
    if not dotenv_path.is_file():
        return

    with dotenv_path.open("r", encoding="utf-8") as dotenv_file:
        for line in dotenv_file:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip("'\"")
            if key:
                os.environ.setdefault(key, value)


class DiscordBridge:
    def __init__(
        self,
        token: str,
        channel_id: str,
        registry,
        poll_interval: float = POLL_INTERVAL,
        max_message_len: int = MAX_MESSAGE_LEN,
    ) -> None:
        self.token = token
        self.channel_id = channel_id
        self.registry = registry
        self.poll_interval = poll_interval
        self.max_message_len = max_message_len
        self._last_fetch_succeeded = False
        self._last_channel_message_count = 0

    def _request(self, method, path, payload: dict | None = None) -> Any:
        url = f"{DISCORD_API}{path}"
        body = None
        if payload is not None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = Request(
            url,
            data=body,
            headers={
                "Authorization": f"Bot {self.token}",
                "Content-Type": "application/json",
                "User-Agent": "Ultron/1.0",
            },
            method=method,
        )
        try:
            with urlopen(request, timeout=15) as response:
                response_body = response.read()
            if not response_body:
                return None
            return json.loads(response_body.decode("utf-8"))
        except HTTPError as exc:
            response_body = exc.read().decode("utf-8", errors="replace")
            logger.error("Errore HTTP Discord %s: %s", exc.code, response_body)
            return None
        except URLError as exc:
            logger.error("Richiesta Discord non riuscita: %s", exc)
            return None
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            logger.error("Risposta Discord non valida: %s", exc)
            return None

    def whoami(self) -> dict | None:
        response = self._request("GET", "/users/@me")
        return response if isinstance(response, dict) else None

    def fetch_messages(
        self, after_id: str | None = None, limit: int = 20
    ) -> list[dict]:
        parameters = {"limit": str(limit)}
        if after_id is not None:
            parameters["after"] = after_id
        channel = quote(self.channel_id, safe="")
        response = self._request(
            "GET",
            f"/channels/{channel}/messages?{urlencode(parameters)}",
        )
        if not isinstance(response, list) or any(
            not isinstance(message, dict) for message in response
        ):
            self._last_fetch_succeeded = False
            return []
        self._last_fetch_succeeded = True
        return response

    def test_channel(self) -> bool:
        messages = self.fetch_messages(limit=1)
        self._last_channel_message_count = len(messages)
        print(f"Messaggi visibili nel canale: {self._last_channel_message_count}")
        return self._last_fetch_succeeded

    def send(self, content: str) -> None:
        channel = quote(self.channel_id, safe="")
        self._request(
            "POST",
            f"/channels/{channel}/messages",
            {"content": content[: self.max_message_len]},
        )

    def handle(self, message: dict) -> None:
        author = message.get("author", {})
        if isinstance(author, dict) and author.get("bot") is True:
            logger.debug("Messaggio ignorato: autore bot")
            return

        text = (message.get("content") or "").strip()
        if not text:
            logger.debug("Messaggio ignorato: contenuto vuoto")
            return

        lowered_text = text.lower()
        if lowered_text.startswith("!tools"):
            tools = self.registry.list_tools()
            lines = [
                f"{tool.get('name', '')}: {tool.get('description', '')}"
                for tool in tools
            ]
            self.send("\n".join(lines) if lines else "Nessuno strumento disponibile.")
            return

        if lowered_text.startswith("!run"):
            try:
                command = json.loads(text[len("!run") :].strip())
            except (json.JSONDecodeError, TypeError):
                self.send("JSON non valido")
                return
            if (
                not isinstance(command, dict)
                or not isinstance(command.get("tool"), str)
                or not isinstance(command.get("arguments", {}), dict)
                or not isinstance(command.get("confirmed", False), bool)
            ):
                self.send("JSON non valido")
                return
            try:
                result = self.registry.call(
                    command["tool"],
                    command.get("arguments", {}),
                    confirmed=command.get("confirmed", False),
                )
                rendered = json.dumps(result, ensure_ascii=False, indent=2)
                self.send(rendered[: self.max_message_len])
            except PermissionError as exc:
                self.send(f"permesso negato: {exc}")
            except KeyError:
                self.send("tool inesistente")
            except Exception as exc:
                self.send(f"errore: {type(exc).__name__}: {exc}")
            return

        if lowered_text.startswith("!help"):
            self.send(
                "!tools - elenca gli strumenti disponibili\n"
                '!run {"tool":"nome","arguments":{},"confirmed":false} - esegue uno strumento\n'
                "!help - mostra queste istruzioni"
            )

    def run_forever(self) -> None:
        logger.info("Bridge Discord connesso al canale %s", self.channel_id)
        last_id = None
        sleeper = threading.Event()
        while True:
            if last_id is None:
                messages = self.fetch_messages(limit=20)
            else:
                messages = self.fetch_messages(after_id=last_id)
            if not messages:
                sleeper.wait(self.poll_interval)
                continue

            logger.info("Nuovi messaggi in questo ciclo: %d", len(messages))
            for message in reversed(messages):
                self.handle(message)
                content = (message.get("content") or "")
                logger.info("Messaggio elaborato: %s", content[:80])

            latest_id = messages[0].get("id")
            if isinstance(latest_id, str):
                last_id = latest_id
            sleeper.wait(self.poll_interval)


def main() -> None:
    _load_dotenv()

    from . import config
    from .logging_config import configure_logging

    settings = config.load()
    configure_logging(
        settings.log_level,
        log_dir=settings.log_dir,
        max_bytes=settings.log_max_bytes,
        backup_count=settings.log_backup_count,
    )
    token = settings.discord_token or ""
    channel_id = settings.discord_channel_id or ""
    token_prefix = token[:8] if token else "N/D"
    token_status = "trovato" if token else "NON trovato"
    print(
        f"Token bot: {token_status} (primi 8: {token_prefix}, lunghezza {len(token)}) / "
        f"Channel ID: {channel_id or 'NON trovato'} / Python: {sys.version.split()[0]}"
    )

    if not token or not channel_id:
        print(
            "Configura il bridge Discord: visita https://discord.com/developers/applications, "
            "seleziona New Application, poi Bot e Reset Token. Abilita Message Content Intent. "
            "Invita il bot nel tuo server privato con permessi per visualizzare i canali, "
            "leggere la cronologia e inviare messaggi. Inserisci ULTRON_DISCORD_TOKEN e "
            "ULTRON_DISCORD_CHANNEL_ID nel file .env e riavvia il comando."
        )
        return

    from . import daemon

    registry = daemon.build_registry(settings)
    bridge = DiscordBridge(
        token,
        channel_id,
        registry,
        poll_interval=settings.discord_poll_interval,
        max_message_len=settings.discord_max_message_len,
    )

    identity = bridge.whoami()
    if identity is None:
        print("Token NON valido: Discord ha rifiutato l autenticazione (401)")
    else:
        print(f"Connesso come: {identity.get('username', 'sconosciuto')}")

    channel_ok = bridge.test_channel()
    if channel_ok:
        print(
            f"Lettura canale: OK ({bridge._last_channel_message_count} messaggi visibili)"
        )
    else:
        print(
            "Nessuna risposta dal canale: controlla il Channel ID e i permessi; "
            "una lista vuota può anche significare che il canale non contiene messaggi."
        )

    try:
        bridge.run_forever()
    except KeyboardInterrupt:
        print("Bridge fermato.")


if __name__ == "__main__":
    main()
