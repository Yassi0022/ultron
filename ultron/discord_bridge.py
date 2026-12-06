"""Bridge Discord per il controllo remoto di Ultron."""

from __future__ import annotations

import json
import logging
import os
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


class DiscordBridge:
    def __init__(
        self,
        token: str,
        channel_id: str,
        registry,
        poll_interval: float = POLL_INTERVAL,
    ) -> None:
        self.token = token
        self.channel_id = channel_id
        self.registry = registry
        self.poll_interval = poll_interval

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

    def fetch_messages(self, after_id: str | None = None, limit: int = 20) -> list[dict]:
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
            return []
        return response

    def send(self, content: str) -> None:
        channel = quote(self.channel_id, safe="")
        self._request(
            "POST",
            f"/channels/{channel}/messages",
            {"content": content[:MAX_MESSAGE_LEN]},
        )

    def handle(self, message: dict) -> None:
        author = message.get("author", {})
        if isinstance(author, dict) and author.get("bot") is True:
            return
        content = message.get("content", "")
        if not isinstance(content, str) or not content.strip():
            return

        if content.startswith("!tools"):
            tools = self.registry.list_tools()
            lines = [
                f"{tool.get('name', '')}: {tool.get('description', '')}"
                for tool in tools
            ]
            self.send("\n".join(lines) if lines else "Nessuno strumento disponibile.")
            return

        if content.startswith("!run "):
            try:
                command = json.loads(content[len("!run "):])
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
                self.send(rendered[:MAX_MESSAGE_LEN])
            except PermissionError as exc:
                self.send(f"permesso negato: {exc}")
            except KeyError:
                self.send("tool inesistente")
            except Exception as exc:
                self.send(f"errore: {type(exc).__name__}: {exc}")
            return

        if content.startswith("!help"):
            self.send(
                "!tools - elenca gli strumenti disponibili\n"
                '!run {"tool":"nome","arguments":{},"confirmed":false} - esegue uno strumento\n'
                "!help - mostra queste istruzioni"
            )

    def run_forever(self) -> None:
        logger.info("Bridge Discord connesso al canale %s", self.channel_id)
        last_id = None
        sleeper = threading.Event()
        try:
            while True:
                messages = self.fetch_messages(after_id=last_id)
                for message in reversed(messages):
                    self.handle(message)
                if messages:
                    latest_id = messages[0].get("id")
                    if isinstance(latest_id, str):
                        last_id = latest_id
                sleeper.wait(self.poll_interval)
        except KeyboardInterrupt:
            logger.info("Bridge Discord arrestato.")


def main() -> None:
    from . import config

    dotenv_values = config._read_dotenv(Path(".env"))
    token = os.environ.get("ULTRON_DISCORD_TOKEN") or dotenv_values.get(
        "ULTRON_DISCORD_TOKEN", ""
    )
    channel_id = os.environ.get("ULTRON_DISCORD_CHANNEL_ID") or dotenv_values.get(
        "ULTRON_DISCORD_CHANNEL_ID", ""
    )
    token = token.strip()
    channel_id = channel_id.strip()
    if not token or not channel_id:
        print(
            "Configura il bridge Discord: visita https://discord.com/developers/applications, "
            "seleziona New Application, poi Bot e Reset Token. Abilita Message Content Intent. "
            "Invita il bot nel tuo server privato con permessi per visualizzare i canali, "
            "leggere la cronologia e inviare messaggi. Inserisci ULTRON_DISCORD_TOKEN e "
            "ULTRON_DISCORD_CHANNEL_ID nel file .env e riavvia il comando."
        )
        return

    settings = config.load()
    from . import daemon

    registry = daemon.build_registry(settings)
    bridge = DiscordBridge(token, channel_id, registry)
    bridge.run_forever()


if __name__ == "__main__":
    main()
