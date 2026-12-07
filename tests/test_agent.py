"""Tests for Agent.run loop behavior using a fake LLM."""

from __future__ import annotations

import json
from typing import Any

from ultron.agent import Agent
from ultron.registry import ToolRegistry


class FakeLLM:
    def __init__(self, responses: list[dict[str, Any] | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        self.calls.append(
            {
                "messages": [dict(m) for m in messages],
                "tools": tools,
                "temperature": temperature,
            }
        )
        if not self._responses:
            raise AssertionError("FakeLLM: nessuna risposta rimasta")
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


def _tool_response(name: str, arguments: str, call_id: str = "call_1", content: str = "") -> dict[str, Any]:
    return {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": content,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": arguments,
                            },
                        }
                    ],
                }
            }
        ]
    }


def _text_response(content: str | None) -> dict[str, Any]:
    return {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": content,
                }
            }
        ]
    }


def test_multi_step_tool_then_final_answer() -> None:
    registry = ToolRegistry()
    seen: list[str] = []

    def read_note(path: str) -> dict[str, Any]:
        seen.append(path)
        return {"ok": True, "content": "ciao mondo"}

    registry.register("read_file", read_note, description="Legge un file")

    llm = FakeLLM(
        [
            _tool_response("read_file", '{"path": "notes.md"}', call_id="c1"),
            _text_response("Ho letto notes.md: contiene 'ciao mondo'."),
        ]
    )
    steps: list[str] = []
    agent = Agent(llm, registry, max_steps=5, verbose=False, on_step=steps.append)

    result = agent.run("Leggi notes.md")

    assert result == "Ho letto notes.md: contiene 'ciao mondo'."
    assert seen == ["notes.md"]
    assert len(llm.calls) == 2
    second_messages = llm.calls[1]["messages"]
    tool_msgs = [m for m in second_messages if m.get("role") == "tool"]
    assert len(tool_msgs) == 1
    assert json.loads(tool_msgs[0]["content"]) == {"ok": True, "content": "ciao mondo"}
    assert any("passo 1" in s for s in steps)


def test_repeated_tool_call_three_times_aborts() -> None:
    registry = ToolRegistry()
    executions = 0

    def ping(target: str = "x") -> dict[str, Any]:
        nonlocal executions
        executions += 1
        return {"ok": False, "error": f"irraggiungibile: {target}"}

    registry.register("list_directory", ping, description="Ping")

    llm = FakeLLM(
        [
            _tool_response("list_directory", '{"target": "srv"}', call_id="c1"),
            _tool_response("list_directory", '{"target": "srv"}', call_id="c2"),
            _tool_response("list_directory", '{"target": "srv"}', call_id="c3"),
        ]
    )
    agent = Agent(llm, registry, max_steps=10, verbose=False)

    result = agent.run("Controlla srv")

    assert executions == 1
    assert result.startswith("Mi sono bloccato:")
    assert "irraggiungibile: srv" in result
    third_messages = llm.calls[2]["messages"]
    tool_msgs = [m for m in third_messages if m.get("role") == "tool"]
    assert len(tool_msgs) == 2
    assert "hai già chiamato questo tool" in tool_msgs[1]["content"]


def test_invalid_json_arguments_handled_gracefully() -> None:
    registry = ToolRegistry()
    received_args: list[dict[str, Any]] = []

    def list_dir(path: str = ".") -> dict[str, Any]:
        received_args.append({"path": path})
        return {"ok": True, "entries": []}

    registry.register("list_directory", list_dir, description="Elenca directory")

    llm = FakeLLM(
        [
            _tool_response("list_directory", "{json rotto", call_id="c1"),
            _text_response("Directory vuota."),
        ]
    )
    logs: list[str] = []
    agent = Agent(llm, registry, max_steps=5, verbose=False, on_step=logs.append)

    result = agent.run("Elenca")

    assert result == "Directory vuota."
    assert received_args == [{"path": "."}]
    assert any("argomenti JSON non validi" in entry for entry in logs)


def test_empty_response_retries_and_recovers() -> None:
    registry = ToolRegistry()
    llm = FakeLLM(
        [
            _text_response(""),
            _text_response("Ecco la risposta finale."),
        ]
    )
    agent = Agent(llm, registry, max_steps=5, verbose=False)

    result = agent.run("Dimmi ciao")

    assert result == "Ecco la risposta finale."
    assert len(llm.calls) == 2


def test_empty_response_fallback_after_tool_calls() -> None:
    registry = ToolRegistry()
    registry.register("list_directory", lambda path=".": {"ok": True, "items": ["a.txt"]})

    llm = FakeLLM(
        [
            _tool_response("list_directory", '{"path": "."}', call_id="c1"),
            _text_response(""),
            _text_response("   "),
            _text_response(None),
        ]
    )
    agent = Agent(llm, registry, max_steps=8, verbose=False)

    result = agent.run("Elenca")

    assert "il modello non ha prodotto una risposta finale" in result
    assert "a.txt" in result


def test_confirmation_required_tool_is_not_executed() -> None:
    registry = ToolRegistry()
    called = False

    def sensitive(**kwargs: Any) -> dict[str, Any]:
        nonlocal called
        called = True
        return {"ok": True}

    registry.register(
        "run_script",
        sensitive,
        description="Esegue script",
        requires_confirmation=True,
    )

    llm = FakeLLM(
        [
            _tool_response("run_script", '{"script": "test.py"}', call_id="c1"),
            _text_response("Lo script richiede conferma manuale dell'utente."),
        ]
    )
    agent = Agent(llm, registry, max_steps=5, verbose=False)

    result = agent.run("Lancia test.py")

    assert called is False
    assert result == "Lo script richiede conferma manuale dell'utente."
    tool_msgs = [m for m in llm.calls[1]["messages"] if m.get("role") == "tool"]
    assert "richiede conferma esplicita" in tool_msgs[0]["content"]


def test_max_steps_reached() -> None:
    registry = ToolRegistry()
    registry.register("list_directory", lambda path=".": {"ok": True, "path": path})

    llm = FakeLLM(
        [
            _tool_response("list_directory", '{"path": "a"}', call_id="c1"),
            _tool_response("list_directory", '{"path": "b"}', call_id="c2"),
            _tool_response("list_directory", '{"path": "c"}', call_id="c3"),
        ]
    )
    agent = Agent(llm, registry, max_steps=3, verbose=False)

    result = agent.run("Esplora")

    assert result.startswith("Limite di 3 passi raggiunto")


def test_non_dict_json_arguments_fallback_to_empty_dict() -> None:
    registry = ToolRegistry()
    calls: list[dict[str, Any]] = []

    def list_dir(path: str = ".") -> dict[str, Any]:
        calls.append({"path": path})
        return {"ok": True, "entries": []}

    registry.register("list_directory", list_dir, description="Elenca directory")
    llm = FakeLLM(
        [
            _tool_response("list_directory", '["not", "a", "dict"]', call_id="c1"),
            _text_response("Fatto."),
        ]
    )
    logs: list[str] = []
    agent = Agent(llm, registry, max_steps=5, verbose=False, on_step=logs.append)

    result = agent.run("Elenca")

    assert result == "Fatto."
    assert calls == [{"path": "."}]
    assert any("atteso oggetto dict" in entry for entry in logs)


def test_llm_error_returns_friendly_message() -> None:
    registry = ToolRegistry()
    llm = FakeLLM([RuntimeError("server offline")])
    agent = Agent(llm, registry, max_steps=5, verbose=False)

    result = agent.run("Ciao")

    assert "Errore durante la comunicazione con il modello" in result
    assert "server offline" in result


def test_schemas_aligned_to_registered_tools_and_multiple_calls() -> None:
    registry = ToolRegistry()
    registry.register("list_directory", lambda path=".": {"ok": True, "path": path}, description="Elenca")
    registry.register("custom_tool", lambda x="": {"ok": True, "x": x}, description="Tool custom")

    multi_call_response = {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "c1",
                            "type": "function",
                            "function": {"name": "list_directory", "arguments": '{"path": "."}'},
                        },
                        {
                            "id": "c2",
                            "type": "function",
                            "function": {"name": "custom_tool", "arguments": '{"x": "ok"}'},
                        },
                    ],
                }
            }
        ]
    }
    llm = FakeLLM([multi_call_response, _text_response("Entrambi eseguiti.")])
    agent = Agent(llm, registry, max_steps=5, verbose=False)

    result = agent.run("Esegui entrambi")

    assert result == "Entrambi eseguiti."
    sent_schema_names = [s["function"]["name"] for s in llm.calls[0]["tools"]]
    assert sent_schema_names == ["custom_tool", "list_directory"]
    tool_msgs = [m for m in llm.calls[1]["messages"] if m.get("role") == "tool"]
    assert [m["tool_call_id"] for m in tool_msgs] == ["c1", "c2"]
