"""Tests for run_agent.py --plan and --verify modes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from run_agent import execute_agent, has_test_files, parse_args
from ultron.agent import Agent
from ultron.registry import ToolRegistry


class FakeLLM:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        self.calls.append(
            {
                "messages": [dict(m) for m in messages],
                "tools": tools,
            }
        )
        return self._responses.pop(0)


def _text(content: str) -> dict[str, Any]:
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


def test_plan_mode_calls_no_tools_in_first_phase_and_passes_plan_as_context(capsys) -> None:
    registry = ToolRegistry()
    tool_calls: list[str] = []

    def list_dir(path: str = ".") -> dict[str, Any]:
        tool_calls.append(path)
        return {"ok": True, "entries": ["README.md"]}

    registry.register("list_directory", list_dir, description="Elenca directory")

    llm = FakeLLM(
        [
            _text("1. Elenca i file nella workspace.\n2. Riassumi il contenuto."),
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "c1",
                                    "type": "function",
                                    "function": {
                                        "name": "list_directory",
                                        "arguments": '{"path": "."}',
                                    },
                                }
                            ],
                        }
                    }
                ]
            },
            _text("Fatto: presente README.md."),
        ]
    )

    agent = Agent(llm, registry, max_steps=5, verbose=False)
    args = parse_args(["--plan", "Controlla i file"])
    assert args.plan is True

    outcome = execute_agent(agent, "Controlla i file", plan_mode=args.plan)

    assert outcome["plan"] == "1. Elenca i file nella workspace.\n2. Riassumi il contenuto."
    assert outcome["result"] == "Fatto: presente README.md."
    assert tool_calls == ["."]
    assert llm.calls[0]["tools"] is None
    assert llm.calls[1]["tools"] is not None
    assert "Piano previsto:" in llm.calls[1]["messages"][1]["content"]
    assert "1. Elenca i file nella workspace." in llm.calls[1]["messages"][1]["content"]

    captured = capsys.readouterr()
    assert "--- Piano previsto ---" in captured.out
    assert "1. Elenca i file nella workspace." in captured.out


def test_verify_skips_when_no_test_files_exist(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    assert has_test_files(tmp_path) is False

    llm = FakeLLM([_text("Completato.")])
    agent = Agent(llm, ToolRegistry(), max_steps=3, verbose=False)
    called_runner = False

    def runner(_ws: Path) -> tuple[int, str]:
        nonlocal called_runner
        called_runner = True
        return 0, ""

    outcome = execute_agent(
        agent,
        "Aggiorna app.py",
        verify_mode=True,
        workspace=tmp_path,
        test_runner=runner,
    )

    assert called_runner is False
    assert outcome["verification"]["ran"] is False
    assert outcome["verification"]["passed"] is True
    assert "nessun file di test" in outcome["verification"]["summary"]


def test_verify_sends_pytest_failure_as_user_message_and_recovers(tmp_path: Path) -> None:
    (tmp_path / "test_sample.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
    assert has_test_files(tmp_path) is True

    llm = FakeLLM(
        [
            _text("Ho creato la funzione."),
            _text("Ho corretto il bug."),
        ]
    )
    agent = Agent(llm, ToolRegistry(), max_steps=3, verbose=False)

    results = [(1, "1 failed: AssertionError"), (0, "1 passed")]

    def runner(_ws: Path) -> tuple[int, str]:
        return results.pop(0)

    args = parse_args(["--verify", "Implementa funzione"])
    assert args.verify is True

    outcome = execute_agent(
        agent,
        "Implementa funzione",
        verify_mode=args.verify,
        workspace=tmp_path,
        test_runner=runner,
    )

    assert outcome["result"] == "Ho corretto il bug."
    assert outcome["verification"]["passed"] is True
    assert outcome["verification"]["cycles"] == 1
    assert len(llm.calls) == 2
    second_call_last_msg = llm.calls[1]["messages"][-1]
    assert second_call_last_msg["role"] == "user"
    assert "AssertionError" in second_call_last_msg["content"]


def test_verify_stops_after_max_two_cycles(tmp_path: Path) -> None:
    (tmp_path / "test_fail.py").write_text("def test_bad(): assert False\n", encoding="utf-8")

    llm = FakeLLM(
        [
            _text("Prima implementazione."),
            _text("Tentativo 1."),
            _text("Tentativo 2."),
        ]
    )
    agent = Agent(llm, ToolRegistry(), max_steps=3, verbose=False)
    runner_calls = 0

    def always_fail(_ws: Path) -> tuple[int, str]:
        nonlocal runner_calls
        runner_calls += 1
        return 1, f"FAILED run {runner_calls}"

    outcome = execute_agent(
        agent,
        "Sistema test",
        verify_mode=True,
        workspace=tmp_path,
        test_runner=always_fail,
    )

    assert runner_calls == 3  # initial check + 2 fix cycles
    assert outcome["verification"]["passed"] is False
    assert outcome["verification"]["cycles"] == 2
    assert "fallita dopo 2 cicli" in outcome["verification"]["summary"]
