"""Tests for run_agent.py --plan mode (and later --verify)."""

from __future__ import annotations

from typing import Any

from run_agent import execute_agent, parse_args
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


def test_plan_mode_calls_no_tools_in_first_phase_and_passes_plan_as_context(capsys) -> None:
    registry = ToolRegistry()
    tool_calls: list[str] = []

    def list_dir(path: str = ".") -> dict[str, Any]:
        tool_calls.append(path)
        return {"ok": True, "entries": ["README.md"]}

    registry.register("list_directory", list_dir, description="Elenca directory")

    llm = FakeLLM(
        [
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "1. Elenca i file nella workspace.\n2. Riassumi il contenuto.",
                        }
                    }
                ]
            },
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
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Fatto: presente README.md.",
                        }
                    }
                ]
            },
        ]
    )

    agent = Agent(llm, registry, max_steps=5, verbose=False)
    args = parse_args(["--plan", "Controlla i file"])
    assert args.plan is True

    result, plan_text = execute_agent(agent, "Controlla i file", plan_mode=args.plan)

    assert plan_text == "1. Elenca i file nella workspace.\n2. Riassumi il contenuto."
    assert result == "Fatto: presente README.md."
    assert tool_calls == ["."]
    # Phase 1 (planning) MUST receive tools=None so no tool can be called
    assert llm.calls[0]["tools"] is None
    # Phase 2 (execution) MUST receive tool schemas and the generated plan in user context
    assert llm.calls[1]["tools"] is not None
    assert "Piano previsto:" in llm.calls[1]["messages"][1]["content"]
    assert "1. Elenca i file nella workspace." in llm.calls[1]["messages"][1]["content"]

    captured = capsys.readouterr()
    assert "--- Piano previsto ---" in captured.out
    assert "1. Elenca i file nella workspace." in captured.out
