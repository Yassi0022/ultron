"""Tests for tool registration and confirmation behavior."""

import unittest

from ultron.registry import ToolRegistry


class ToolRegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry = ToolRegistry()

    def test_get_unknown_tool_raises_key_error(self):
        with self.assertRaises(KeyError):
            self.registry.get("unknown")

    def test_call_unknown_tool_raises_key_error(self):
        with self.assertRaises(KeyError):
            self.registry.call("unknown")

    def test_confirmation_required_tool_is_not_executed_without_confirmation(self):
        calls = []

        def counting_tool(**kwargs):
            calls.append(kwargs)
            return "executed"

        self.registry.register(
            "sensitive",
            counting_tool,
            requires_confirmation=True,
        )

        result = self.registry.call("sensitive")

        self.assertEqual(result, {"status": "confirmation_required", "tool": "sensitive"})
        self.assertEqual(calls, [])

    def test_confirmation_required_tool_executes_with_confirmation(self):
        calls = []

        def counting_tool(**kwargs):
            calls.append(kwargs)
            return "executed"

        self.registry.register(
            "sensitive",
            counting_tool,
            requires_confirmation=True,
        )

        result = self.registry.call("sensitive", confirmed=True)

        self.assertEqual(result, "executed")
        self.assertEqual(calls, [{"confirmed": True}])

    def test_list_tools_includes_registered_name_and_description(self):
        self.registry.register("greet", lambda: "hello", description="Say hello")

        tools = self.registry.list_tools()

        self.assertIn(
            {"name": "greet", "description": "Say hello", "requires_confirmation": False},
            tools,
        )

    def test_regular_tool_executes_without_confirmation(self):
        calls = []

        def regular_tool():
            calls.append(True)
            return "done"

        self.registry.register("regular", regular_tool)

        result = self.registry.call("regular")

        self.assertEqual(result, "done")
        self.assertEqual(calls, [True])


if __name__ == "__main__":
    unittest.main()
