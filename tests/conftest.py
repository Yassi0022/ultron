"""Pytest configuration for Ultron test suite."""

import logging

# Python 3.14 + pytest-anyio loads asyncio into sys.modules; avoid calling
# asyncio.current_task() inside logging.LogRecord.__init__ in restricted sandboxes.
if hasattr(logging, "logAsyncioTasks"):
    logging.logAsyncioTasks = False
