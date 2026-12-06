"""Tests for the local HTTP server's authentication behavior."""

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from ultron.config import Settings
from ultron.daemon import create_server


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        settings = Settings(
            host="127.0.0.1",
            port=0,
            token="a" * 32,
            workspace=Path(self.tmpdir.name),
        )
        self.server = create_server(settings)
        porta = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{porta}"
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            daemon=True,
        )
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmpdir.cleanup()

    def _get(self, path, token=None):
        request = urllib.request.Request(self.base_url + path)
        if token is not None:
            request.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(request, timeout=3) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def test_health_without_token_returns_200(self):
        status, _body = self._get("/health")
        self.assertEqual(status, 200)

    def test_tools_without_token_returns_401(self):
        status, _body = self._get("/tools")
        self.assertEqual(status, 401)

    def test_tools_with_wrong_token_returns_401(self):
        status, _body = self._get("/tools", token="wrong-token")
        self.assertEqual(status, 401)

    def test_tools_with_correct_token_returns_tools(self):
        status, body = self._get("/tools", token="a" * 32)
        self.assertEqual(status, 200)
        self.assertIn("tools", json.loads(body.decode("utf-8")))

    def test_run_without_token_returns_401(self):
        request = urllib.request.Request(
            self.base_url + "/run",
            data=b"{}",
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=3) as response:
                status = response.status
        except urllib.error.HTTPError as error:
            status = error.code
            error.read()
        self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main()
