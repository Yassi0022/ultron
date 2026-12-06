"""Registro dei tool con barriera esplicita per operazioni sensibili."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Callable, Mapping

@dataclass(frozen=True)
class Tool:
    name: str
    function: Callable[..., Any]
    description: str = ""
    requires_confirmation: bool = False

class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, name: str, function: Callable[..., Any], *, description: str = "", requires_confirmation: bool = False) -> None:
        if not name or not callable(function):
            raise ValueError("Un tool richiede un nome e una funzione callable.")
        if name in self._tools:
            raise ValueError(f"Tool già registrato: {name}")
        self._tools[name] = Tool(name, function, description, requires_confirmation)

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError:
            raise KeyError(name) from None

    def call(self, name: str, arguments: Mapping[str, Any] | None = None, confirmed: bool = False) -> Any:
        tool = self.get(name)
        kwargs = dict(arguments or {})
        if "confirmed" in kwargs:
            raise ValueError("La conferma deve essere fornita separatamente dagli argomenti.")
        if tool.requires_confirmation and confirmed is not True:
            return {"status": "confirmation_required", "tool": name}
        if tool.requires_confirmation:
            return tool.function(**kwargs, confirmed=True)
        return tool.function(**kwargs)

    def list_tools(self) -> list[dict[str, Any]]:
        return [{"name": tool.name, "description": tool.description, "requires_confirmation": tool.requires_confirmation} for tool in sorted(self._tools.values(), key=lambda item: item.name)]
