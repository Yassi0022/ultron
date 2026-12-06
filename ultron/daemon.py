"""Demone HTTP locale di Ultron, senza framework esterni."""
from __future__ import annotations

import hmac
import json
import logging
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

from .config import Settings
from .log import log_action
from .registry import ToolRegistry
from .tools.filesystem import list_directory, read_file, tree
from .tools.scripts import ScriptTool

MAX_REQUEST_BODY_BYTES = 64 * 1024


def build_registry(settings: Settings) -> ToolRegistry:
    """Costruisce il registro usando solo gli strumenti presenti nel progetto."""
    registry = ToolRegistry()

    def list_directory_tool(path: str = ".") -> dict[str, Any]:
        return list_directory(path, root=settings.workspace)

    def read_file_tool(path: str) -> dict[str, Any]:
        return read_file(path, root=settings.workspace, max_bytes=settings.max_read_bytes)

    def tree_tool(path: str = ".", depth: int = 2) -> dict[str, Any]:
        return tree(path, root=settings.workspace, depth=depth)

    scripts = ScriptTool(
        settings.scripts_dir,
        settings.allowed_scripts,
        timeout=settings.script_timeout,
    )
    registry.register("list_directory", list_directory_tool, description="Elenca una directory nella workspace.")
    registry.register("read_file", read_file_tool, description="Legge un file UTF-8 nella workspace.")
    registry.register("tree", tree_tool, description="Mostra l'albero della workspace.")
    registry.register(
        "run_script",
        scripts.run,
        description="Esegue uno script Python autorizzato; richiede conferma esplicita.",
        requires_confirmation=True,
    )
    return registry


def create_server(settings: Settings) -> ThreadingHTTPServer:
    """Crea il server locale con /health pubblico e API protette da Bearer token."""
    registry = build_registry(settings)

    class UltronHandler(BaseHTTPRequestHandler):
        server_version = "Ultron"
        sys_version = ""

        def _send_json(self, status: int, payload: Any) -> None:
            encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(encoded)

        def _authorize(self) -> bool:
            expected = settings.token
            authorization = self.headers.get("Authorization", "")
            parts = authorization.split(None, 1)
            if (
                not expected
                or len(parts) != 2
                or parts[0].casefold() != "bearer"
                or not hmac.compare_digest(parts[1], expected)
            ):
                self.send_header if False else None
                body = json.dumps({"error": "unauthorized"}, separators=(",", ":")).encode("utf-8")
                self.send_response(401)
                self.send_header("WWW-Authenticate", "Bearer")
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return False
            return True

        def _method_not_allowed(self, allowed: str) -> None:
            body = json.dumps({"error": "method_not_allowed"}, separators=(",", ":")).encode("utf-8")
            self.send_response(405)
            self.send_header("Allow", allowed)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            if path == "/health":
                self._send_json(200, {"status": "ok"})
                return
            if path == "/tools":
                if not self._authorize():
                    return
                self._send_json(200, {"tools": registry.list_tools()})
                return
            if path == "/run":
                self._method_not_allowed("POST")
                return
            self._send_json(404, {"error": "not_found"})

        def do_POST(self) -> None:
            path = urlsplit(self.path).path
            if path in ("/health", "/tools"):
                self._method_not_allowed("GET")
                return
            if path != "/run":
                self._send_json(404, {"error": "not_found"})
                return
            if not self._authorize():
                return

            raw_length = self.headers.get("Content-Length", "0")
            try:
                length = int(raw_length)
            except (TypeError, ValueError):
                self._send_json(400, {"error": "invalid_content_length"})
                return
            if length < 0:
                self._send_json(400, {"error": "invalid_content_length"})
                return
            if length > MAX_REQUEST_BODY_BYTES:
                self._send_json(413, {"error": "request_too_large"})
                return
            raw_body = self.rfile.read(length)
            if len(raw_body) != length:
                self._send_json(400, {"error": "incomplete_request_body"})
                return
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(400, {"error": "invalid_json"})
                return
            if not isinstance(payload, dict):
                self._send_json(400, {"error": "invalid_request"})
                return

            tool_name = payload.get("tool")
            arguments = payload.get("arguments", {})
            confirmed = payload.get("confirmed", False)
            if not isinstance(tool_name, str) or not tool_name.strip():
                self._send_json(400, {"error": "invalid_tool"})
                return
            if not isinstance(arguments, dict) or "confirmed" in arguments or not isinstance(confirmed, bool):
                self._send_json(400, {"error": "invalid_arguments"})
                return

            tool_name = tool_name.strip()
            started = time.perf_counter()
            result: Any = None
            status = 200
            response: dict[str, Any]
            try:
                result = registry.call(tool_name, arguments, confirmed=confirmed)
                if isinstance(result, dict) and result.get("status") == "confirmation_required":
                    status = 403
                    response = {"error": "confirmation_required", "tool": result.get("tool", tool_name)}
                else:
                    response = {"result": result}
            except KeyError:
                status = 404
                result = {"error": "tool_not_found"}
                response = result
            except PermissionError:
                status = 403
                result = {"error": "forbidden"}
                response = result
            except FileNotFoundError:
                status = 404
                result = {"error": "not_found"}
                response = result
            except NotADirectoryError:
                status = 404
                result = {"error": "not_a_directory"}
                response = result
            except IsADirectoryError:
                status = 400
                result = {"error": "is_a_directory"}
                response = result
            except TimeoutError:
                status = 504
                result = {"error": "timeout"}
                response = result
            except (TypeError, ValueError):
                status = 400
                result = {"error": "invalid_arguments"}
                response = result
            except Exception:
                logging.exception("Errore imprevisto durante l'esecuzione del tool %s", tool_name)
                status = 500
                result = {"error": "internal_error"}
                response = result
            finally:
                client_ip = self.client_address[0] if self.client_address else "unknown"
                log_action(
                    tool=tool_name,
                    parameters=arguments,
                    result=result,
                    duration_ms=(time.perf_counter() - started) * 1000,
                    ip=client_ip,
                    log_dir=settings.log_dir,
                )
            self._send_json(status, response)

        def do_PUT(self) -> None:
            self._method_not_allowed("GET, POST")

        def do_DELETE(self) -> None:
            self._method_not_allowed("GET, POST")

        def log_message(self, fmt: str, *args: Any) -> None:
            logging.info("HTTP %s - %s", self.address_string(), fmt % args)

    return ThreadingHTTPServer((settings.host, settings.port), UltronHandler)
