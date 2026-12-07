"""Tests for ultron.bridge task parsing, dangerous command rejection, and loop."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from ultron.agent import Agent
from ultron.bridge import (
    HEARTBEAT_PATH,
    RemoteTaskBridge,
    STATUS_PATH,
    TASK_PATH,
    build_bridge_registry,
    main as bridge_main,
    parse_task,
    validate_safe_goal,
)
from ultron.config import Settings
from ultron.logging_config import configure_logging


class FakeQueueStore:
    def __init__(self, initial_files: dict[str, str] | None = None) -> None:
        self.files: dict[str, tuple[str, str]] = {}
        for path, content in (initial_files or {}).items():
            self.files[path] = (content, f"sha-1-{path}")
        self._counter = 1

    def read_file(self, file_path: str) -> tuple[str | None, str | None]:
        entry = self.files.get(file_path)
        if entry is None:
            return None, None
        return entry

    def write_json(
        self,
        file_path: str,
        data: dict[str, Any],
        message: str,
        sha: str | None = None,
    ) -> None:
        self._counter += 1
        self.files[file_path] = (
            json.dumps(data, ensure_ascii=False, indent=2),
            f"sha-{self._counter}-{file_path}",
        )


class FakeLLM:
    def __init__(self, content: str) -> None:
        self.content = content
        self.calls: int = 0

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        self.calls += 1
        return {"choices": [{"message": {"role": "assistant", "content": self.content}}]}


def test_parse_task_valid_empty_and_invalid() -> None:
    doc, pending = parse_task('{"pending": {"id": "task-01", "goal": "Controlla status git"}}')
    assert pending == {"id": "task-01", "goal": "Controlla status git"}
    assert "pending" in doc

    _, none_pending = parse_task('{"pending": null}')
    assert none_pending is None

    _, empty_pending = parse_task("{}")
    assert empty_pending is None

    with pytest.raises(ValueError):
        parse_task("{non-json")

    with pytest.raises(ValueError):
        parse_task('{"pending": {"id": "../evil", "goal": "ciao"}}')

    with pytest.raises(ValueError):
        parse_task('{"pending": {"id": "t1"}}')


@pytest.mark.parametrize(
    "goal",
    [
        "esegui rm -rf /tmp/test",
        "rm notes.txt",
        "del C:\\temp\\file.txt",
        "format D:",
        "lancia rmdir sandbox",
        "Remove-Item -Recurse ./logs",
        "esegui mkfs /dev/sda1",
        "shutdown now",
    ],
)
def test_validate_safe_goal_rejects_dangerous_commands(goal: str) -> None:
    ok, reason = validate_safe_goal(goal)
    assert ok is False
    assert reason is not None
    assert "rifiutato" in reason.lower()


@pytest.mark.parametrize(
    "goal",
    [
        "Leggi README.md e riassumi il contenuto",
        "Mostra l'albero della workspace e lo stato git",
        "Verifica il formato dei file di configurazione nel modello",
    ],
)
def test_validate_safe_goal_allows_safe_goals(goal: str) -> None:
    ok, reason = validate_safe_goal(goal)
    assert ok is True
    assert reason is None


def test_bridge_registry_whitelist_blocks_scripts_write_and_network_git(tmp_path: Path) -> None:
    settings = Settings(workspace=tmp_path)
    registry = build_bridge_registry(settings)
    names = {tool["name"] for tool in registry.list_tools()}

    assert names == {"git", "list_directory", "read_file", "tree"}
    assert "run_script" not in names
    assert "write_file" not in names

    push_result = registry.call("git", {"args": ["push"]})
    assert push_result["ok"] is False
    assert "non consentito" in push_result["error"]

    pull_result = registry.call("git", {"args": ["pull"]})
    assert pull_result["ok"] is False
    assert "non consentito" in pull_result["error"]


def test_remote_task_bridge_executes_safe_task_and_updates_queue(tmp_path: Path) -> None:
    store = FakeQueueStore(
        {
            TASK_PATH: json.dumps(
                {"pending": {"id": "42", "goal": "Controlla i file nella workspace"}}
            )
        }
    )
    settings = Settings(workspace=tmp_path)
    registry = build_bridge_registry(settings)
    fake_llm = FakeLLM("Tutto in ordine nella workspace.")

    bridge = RemoteTaskBridge(
        store,
        lambda: Agent(fake_llm, registry, max_steps=4, verbose=False),
        poll_interval=10.0,
        log_path=tmp_path / "logs" / "ultron.log",
    )
    outcome = bridge.run_once()

    assert outcome["processed"] is True
    assert outcome["outcome"] == "success"
    assert fake_llm.calls == 1

    result_raw, _ = store.read_file("queue/result_42.json")
    assert result_raw is not None
    result_data = json.loads(result_raw)
    assert result_data["ok"] is True
    assert result_data["result"] == "Tutto in ordine nella workspace."
    assert result_data["log_path"] == str(tmp_path / "logs" / "ultron.log")

    task_raw, _ = store.read_file(TASK_PATH)
    assert json.loads(task_raw)["pending"] is None

    status_raw, _ = store.read_file(STATUS_PATH)
    status_data = json.loads(status_raw)
    assert status_data["last_task_id"] == "42"
    assert status_data["outcome"] == "success"

    hb_raw, _ = store.read_file(HEARTBEAT_PATH)
    assert hb_raw is not None
    hb_data = json.loads(hb_raw)
    assert hb_data["status"] == "success"
    assert hb_data["last_task_id"] == "42"
    assert hb_data["timestamp"]


def test_remote_task_bridge_updates_heartbeat_when_idle(tmp_path: Path) -> None:
    store = FakeQueueStore({TASK_PATH: json.dumps({"pending": None})})
    settings = Settings(workspace=tmp_path)
    registry = build_bridge_registry(settings)
    fake_llm = FakeLLM("unused")

    bridge = RemoteTaskBridge(
        store,
        lambda: Agent(fake_llm, registry, max_steps=4, verbose=False),
        log_path=tmp_path / "logs" / "ultron.log",
    )
    outcome = bridge.run_once()

    assert outcome["processed"] is False
    assert fake_llm.calls == 0
    hb_raw, _ = store.read_file(HEARTBEAT_PATH)
    assert hb_raw is not None
    hb_data = json.loads(hb_raw)
    assert hb_data["status"] == "idle"
    assert hb_data["last_task_id"] is None
    assert hb_data["timestamp"]


def test_remote_task_bridge_rejects_dangerous_task_without_running_agent(tmp_path: Path) -> None:
    store = FakeQueueStore(
        {
            TASK_PATH: json.dumps(
                {"pending": {"id": "99", "goal": "Esegui rm -rf / sulla macchina"}}
            )
        }
    )
    settings = Settings(workspace=tmp_path)
    registry = build_bridge_registry(settings)
    fake_llm = FakeLLM("Non dovrebbe mai essere chiamato")

    bridge = RemoteTaskBridge(
        store,
        lambda: Agent(fake_llm, registry, max_steps=4, verbose=False),
    )
    outcome = bridge.run_once()

    assert outcome["processed"] is True
    assert outcome["outcome"] == "rejected"
    assert fake_llm.calls == 0

    result_raw, _ = store.read_file("queue/result_99.json")
    result_data = json.loads(result_raw)
    assert result_data["ok"] is False
    assert "pericoloso" in result_data["error"]
    assert "log_path" in result_data

    task_raw, _ = store.read_file(TASK_PATH)
    assert json.loads(task_raw)["pending"] is None


def test_bridge_main_once_requires_github_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        "ultron.bridge.load",
        lambda: Settings(log_dir=tmp_path / "logs", github_token=None, github_repo=None),
    )
    try:
        code = bridge_main(["--once"])
        assert code == 1
    finally:
        configure_logging(level="INFO", log_dir=None)
