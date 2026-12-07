"""Bridge per l'esecuzione di task remoti da un repository GitHub privato."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re
import threading
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from .agent import Agent
from .config import Settings, load
from .llm import LLMClient
from .logging_config import configure_logging
from .registry import ToolRegistry
from .tools.filesystem import list_directory, read_file, tree
from .tools.git import GitTool

logger = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com"
TASK_PATH = "queue/task.json"
STATUS_PATH = "queue/status.json"
HEARTBEAT_PATH = "queue/heartbeat.json"
SAFE_TASK_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
BRIDGE_GIT_SUBCOMMANDS = frozenset(
    {"status", "diff", "log", "add", "commit", "branch", "rev-parse", "show", "ls-files", "checkout"}
)

_DANGEROUS_GOAL_PATTERNS = (
    re.compile(
        r"\b("
        r"rm|rmdir|rd|del|deltree|erase|format|mkfs|dd|shred|wipe|"
        r"fdisk|diskpart|shutdown|reboot|poweroff|sdelete|"
        r"remove-item|clear-disk|format-volume"
        r")\b",
        re.IGNORECASE,
    ),
    re.compile(r"\breg\s+delete\b", re.IGNORECASE),
    re.compile(r"\bcipher\s+/w\b", re.IGNORECASE),
)


def validate_safe_goal(goal: str) -> tuple[bool, str | None]:
    if not isinstance(goal, str) or not goal.strip():
        return False, "Il campo goal del task è vuoto o non valido."
    for pattern in _DANGEROUS_GOAL_PATTERNS:
        match = pattern.search(goal)
        if match:
            return False, f"Task rifiutato: contiene comando potenzialmente pericoloso ({match.group(0)!r})."
    return True, None


def parse_task(payload: str | bytes | dict[str, Any]) -> tuple[dict[str, Any], dict[str, str] | None]:
    if isinstance(payload, bytes):
        payload = payload.decode("utf-8")
    if isinstance(payload, str):
        try:
            data = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise ValueError(f"queue/task.json non contiene JSON valido: {exc}") from exc
    else:
        data = payload

    if not isinstance(data, dict):
        raise ValueError("queue/task.json deve essere un oggetto JSON.")

    pending = data.get("pending")
    if pending is None or pending == {}:
        return data, None
    if not isinstance(pending, dict):
        raise ValueError("Il campo 'pending' deve essere un oggetto JSON con 'id' e 'goal'.")

    task_id = pending.get("id")
    goal = pending.get("goal")
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("Il task pending deve avere un campo 'id' stringa non vuoto.")
    clean_id = task_id.strip()
    if ".." in clean_id or not SAFE_TASK_ID_RE.match(clean_id):
        raise ValueError(f"ID task non valido: {clean_id!r}")
    if not isinstance(goal, str) or not goal.strip():
        raise ValueError("Il task pending deve avere un campo 'goal' stringa non vuoto.")

    return data, {"id": clean_id, "goal": goal.strip()}


def build_bridge_registry(settings: Settings) -> ToolRegistry:
    """Costruisce il registro del bridge: solo filesystem, tree e git locale (niente script né rete)."""
    registry = ToolRegistry()
    git_tool = GitTool(str(settings.workspace), allowed_subcommands=BRIDGE_GIT_SUBCOMMANDS)

    registry.register(
        "list_directory",
        lambda path=".": list_directory(path, root=settings.workspace),
        description="Elenca una directory nella workspace.",
    )
    registry.register(
        "read_file",
        lambda path: read_file(path, root=settings.workspace, max_bytes=settings.max_read_bytes),
        description="Legge un file UTF-8 nella workspace.",
    )
    registry.register(
        "tree",
        lambda path=".", depth=2: tree(path, root=settings.workspace, depth=depth),
        description="Mostra l'albero della workspace.",
    )
    registry.register(
        "git",
        lambda args, confirmed=False: git_tool.run(args, confirmed=confirmed),
        description="Esegue un comando Git locale nella workspace (nessun comando di rete).",
    )
    return registry


class GitHubQueueStore:
    """Client minimale sulla GitHub Contents API per leggere/scrivere file di coda."""

    def __init__(
        self,
        token: str,
        repo: str,
        branch: str = "main",
        timeout: int = 15,
    ) -> None:
        parts = [part for part in repo.strip().split("/") if part]
        if len(parts) != 2:
            raise ValueError(f"ULTRON_GITHUB_REPO deve essere nel formato 'owner/repo' (ricevuto {repo!r})")
        self.token = token
        self.repo = f"{parts[0]}/{parts[1]}"
        self.branch = branch
        self.timeout = timeout

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        url = f"{GITHUB_API}{path}"
        body = None
        if payload is not None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = Request(
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
                "User-Agent": "Ultron/1.0",
            },
            method=method,
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
                return json.loads(raw.decode("utf-8")) if raw else None
        except HTTPError as exc:
            if exc.code == 404 and method == "GET":
                return None
            err_body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Errore HTTP GitHub {exc.code}: {err_body[:300]}") from exc
        except URLError as exc:
            raise RuntimeError(f"Errore di rete GitHub: {exc.reason}") from exc

    def _contents_path(self, file_path: str) -> str:
        owner, name = self.repo.split("/", 1)
        encoded = "/".join(quote(segment, safe="") for segment in file_path.split("/"))
        return f"/repos/{quote(owner, safe='')}/{quote(name, safe='')}/contents/{encoded}"

    def read_file(self, file_path: str) -> tuple[str | None, str | None]:
        query = urlencode({"ref": self.branch})
        response = self._request("GET", f"{self._contents_path(file_path)}?{query}")
        if response is None:
            return None, None
        if not isinstance(response, dict) or "content" not in response:
            raise RuntimeError(f"Risposta GitHub inattesa per {file_path}")
        raw_b64 = str(response["content"]).replace("\n", "")
        text = base64.b64decode(raw_b64).decode("utf-8")
        sha = response.get("sha")
        return text, str(sha) if sha else None

    def write_json(
        self,
        file_path: str,
        data: dict[str, Any],
        message: str,
        sha: str | None = None,
    ) -> None:
        if sha is None:
            _, existing_sha = self.read_file(file_path)
            sha = existing_sha
        rendered = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        payload: dict[str, Any] = {
            "message": message,
            "content": base64.b64encode(rendered.encode("utf-8")).decode("ascii"),
            "branch": self.branch,
        }
        if sha is not None:
            payload["sha"] = sha
        self._request("PUT", self._contents_path(file_path), payload)


class RemoteTaskBridge:
    """Esegue un polling periodico su queue/task.json e salva risultati e stato."""

    def __init__(
        self,
        store: GitHubQueueStore,
        agent_factory: Callable[[], Agent],
        poll_interval: float = 10.0,
        log_path: str | Path | None = None,
    ) -> None:
        self.store = store
        self.agent_factory = agent_factory
        self.poll_interval = poll_interval
        self.log_path = str(log_path) if log_path is not None else str(Path("logs") / "ultron.log")

    def _write_status(self, status_payload: dict[str, Any], message: str) -> None:
        _, status_sha = self.store.read_file(STATUS_PATH)
        self.store.write_json(STATUS_PATH, status_payload, message=message, sha=status_sha)

    def _write_heartbeat(self, state: str, task_id: str | None = None) -> None:
        _, hb_sha = self.store.read_file(HEARTBEAT_PATH)
        heartbeat_payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "status": state,
            "last_task_id": task_id,
        }
        self.store.write_json(
            HEARTBEAT_PATH,
            heartbeat_payload,
            message="bridge: update heartbeat",
            sha=hb_sha,
        )

    def run_once(self) -> dict[str, Any]:
        raw_task, task_sha = self.store.read_file(TASK_PATH)
        if raw_task is None:
            self._write_heartbeat("idle")
            return {"processed": False, "reason": "task_file_missing"}

        timestamp = datetime.now(timezone.utc).isoformat()
        try:
            task_doc, pending = parse_task(raw_task)
        except ValueError as exc:
            logger.error("Errore parsing %s: %s", TASK_PATH, exc)
            status_payload = {
                "last_task_id": None,
                "timestamp": timestamp,
                "outcome": "error",
                "error": str(exc),
            }
            self._write_status(status_payload, message="bridge: record task parse error")
            self._write_heartbeat("error")
            return {"processed": False, **status_payload}

        if pending is None:
            self._write_heartbeat("idle")
            return {"processed": False}

        task_id = pending["id"]
        goal = pending["goal"]
        result_path = f"queue/result_{task_id}.json"
        is_safe, reason = validate_safe_goal(goal)

        if not is_safe:
            logger.warning("Task %s rifiutato: %s", task_id, reason)
            result_payload: dict[str, Any] = {
                "id": task_id,
                "ok": False,
                "goal": goal,
                "error": reason,
                "log_path": self.log_path,
                "timestamp": timestamp,
            }
            status_payload = {
                "last_task_id": task_id,
                "timestamp": timestamp,
                "outcome": "rejected",
                "error": reason,
            }
        else:
            logger.info("Avvio task remoto %s", task_id)
            agent = self.agent_factory()
            output = agent.run(goal)
            result_payload = {
                "id": task_id,
                "ok": True,
                "goal": goal,
                "result": output,
                "log_path": self.log_path,
                "timestamp": timestamp,
            }
            status_payload = {
                "last_task_id": task_id,
                "timestamp": timestamp,
                "outcome": "success",
            }

        self.store.write_json(
            result_path,
            result_payload,
            message=f"bridge: write result for task {task_id}",
        )
        task_doc["pending"] = None
        self.store.write_json(
            TASK_PATH,
            task_doc,
            message=f"bridge: clear pending task {task_id}",
            sha=task_sha,
        )
        self._write_status(status_payload, message=f"bridge: update status for task {task_id}")
        self._write_heartbeat(status_payload["outcome"], task_id=task_id)
        return {"processed": True, **status_payload}

    def run_forever(self) -> None:
        logger.info("Bridge task remoti avviato (intervallo %.1fs)", self.poll_interval)
        sleeper = threading.Event()
        while True:
            try:
                self.run_once()
            except Exception:
                logger.exception("Errore durante il ciclo del bridge remoto")
            sleeper.wait(self.poll_interval)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bridge per task remoti di Ultron via GitHub.")
    parser.add_argument("--once", action="store_true", help="Esegue un solo ciclo di polling ed esce.")
    args = parser.parse_args(argv)

    settings = load()
    configure_logging(
        settings.log_level,
        log_dir=settings.log_dir,
        max_bytes=settings.log_max_bytes,
        backup_count=settings.log_backup_count,
    )

    if not settings.github_token or not settings.github_repo:
        logger.error(
            "Configura ULTRON_GITHUB_TOKEN e ULTRON_GITHUB_REPO (in .env o config.json) prima di avviare il bridge."
        )
        return 1

    store = GitHubQueueStore(
        token=settings.github_token,
        repo=settings.github_repo,
        branch=settings.github_branch,
    )
    registry = build_bridge_registry(settings)

    def _make_agent() -> Agent:
        llm = LLMClient.from_settings(settings)
        return Agent(llm, registry, max_steps=settings.agent_max_steps, verbose=True)

    bridge = RemoteTaskBridge(
        store,
        _make_agent,
        poll_interval=settings.bridge_poll_interval,
        log_path=Path(settings.log_dir) / "ultron.log",
    )
    if args.once:
        outcome = bridge.run_once()
        logger.info("Ciclo singolo completato: %s", json.dumps(outcome, ensure_ascii=False))
        return 0

    try:
        bridge.run_forever()
    except KeyboardInterrupt:
        logger.info("Bridge remoto fermato dall'utente.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
