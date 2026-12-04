"""
src/blender_mcp/server.py — Production-Grade Blender MCP Server

Features:
1. FastMCP Server (when `mcp` SDK is installed) + built-in zero-dependency Python stdlib
   JSON-RPC 2.0 `stdio` transport for instant `<50ms` `.mcpb` startup without pip packages.
2. Automatic daemon discovery & headless daemon spawning via DaemonManager (lazy on tool call).
3. Resilient socket auto-recovery (< 3s) via BlenderSocketClient.
4. Clean stdio JSON-RPC transport for AI client connectivity (Antigravity, Cursor, Claude Desktop).
"""

from __future__ import annotations

import argparse
import atexit
import inspect
import io
import json
import logging
import os
import sys
import threading
import types
from collections.abc import Callable, Mapping
from typing import Any, BinaryIO, Dict, Optional, Union, get_args, get_origin, get_type_hints

try:
    from mcp.server.fastmcp import FastMCP
except ImportError:  # pragma: no cover - stdlib-only .mcpb runtime
    FastMCP = None  # type: ignore[assignment,misc]

from blender_mcp import __version__
from blender_mcp.daemon_manager import DaemonManager
from blender_mcp.error_boundary import CallToolResult, ImageContent, TextContent
from blender_mcp.socket_client import BlenderSocketClient
from blender_mcp.tools import ALL_TOOL_FUNCTIONS, register_all_tools, set_client

logger = logging.getLogger("blender_mcp.server")


def _clean_env(raw: str | None, default: str) -> str:
    val = (raw or "").strip()
    if not val or (val.startswith("${") and val.endswith("}")):
        return default
    return val


def _parse_port(raw: str | None, default: int = 9876) -> int:
    cleaned = _clean_env(raw, str(default))
    try:
        return int(cleaned)
    except ValueError:
        return default


# Environment and default configurations
DEFAULT_HOST: str = _clean_env(os.environ.get("BLENDER_HOST"), "127.0.0.1")
DEFAULT_PORT: int = _parse_port(os.environ.get("BLENDER_PORT"), 9876)

SERVER_INSTRUCTIONS = (
    "Comprehensive 3D MCP Server for Blender 4.1+ enabling automated modeling, "
    "PBR materials, rigging, lighting, and rendering."
)

# Shared lifecycle singletons
_daemon_manager: Optional[DaemonManager] = None
_socket_client: Optional[BlenderSocketClient] = None
_server_lock = threading.Lock()


def get_active_daemon_manager(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
) -> DaemonManager:
    """Get or create singleton DaemonManager."""
    global _daemon_manager
    with _server_lock:
        if _daemon_manager is None:
            _daemon_manager = DaemonManager(host=host, port=port)
        return _daemon_manager


def get_active_client(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
) -> BlenderSocketClient:
    """
    Get or create singleton BlenderSocketClient.
    Ensures Blender daemon is running (auto-attaches or spawns headless).
    """
    global _socket_client
    with _server_lock:
        if _socket_client is None:
            dm = get_active_daemon_manager(host=host, port=port)
            dm.ensure_daemon_running()

            client = BlenderSocketClient(
                host=host,
                port=port,
                daemon_manager=dm,
            )
            client.connect()
            _socket_client = client
            set_client(client)
            logger.info("BlenderSocketClient initialized and connected to %s:%s", host, port)
        else:
            if not _socket_client.is_connected:
                _socket_client.connect()

        return _socket_client


def shutdown_server() -> None:
    """Graceful cleanup hook on server termination."""
    global _socket_client, _daemon_manager
    with _server_lock:
        if _socket_client is not None:
            try:
                _socket_client.disconnect()
            except Exception:
                pass
            _socket_client = None

        if _daemon_manager is not None:
            try:
                _daemon_manager.shutdown()
            except Exception:
                pass
            _daemon_manager = None


atexit.register(shutdown_server)

if FastMCP is not None:
    mcp: Any = FastMCP(
        name="Blender MCP Server",
        instructions=SERVER_INSTRUCTIONS,
    )
    register_all_tools(mcp)
else:  # pragma: no cover
    mcp = None


SUPPORTED_PROTOCOL_VERSIONS: tuple[str, ...] = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL_VERSION = "2024-11-05"
JSONRPC_PARSE_ERROR = -32700
JSONRPC_INVALID_REQUEST = -32600
JSONRPC_METHOD_NOT_FOUND = -32601
JSONRPC_INVALID_PARAMS = -32602
_MAX_MESSAGE_BYTES = 8 * 1024 * 1024


def _annotation_to_schema(tp: Any) -> dict[str, Any]:
    origin = get_origin(tp)
    args = get_args(tp)
    if origin in (Union, types.UnionType):
        non_none = [a for a in args if a is not type(None)]
        if len(non_none) == 1:
            return _annotation_to_schema(non_none[0])
    if tp is str:
        return {"type": "string"}
    if tp is bool:
        return {"type": "boolean"}
    if tp is int:
        return {"type": "integer"}
    if tp is float:
        return {"type": "number"}
    if origin in (list, tuple):
        item_schema = _annotation_to_schema(args[0]) if args else {}
        return {"type": "array", "items": item_schema} if item_schema else {"type": "array"}
    if origin in (dict, Mapping):
        return {"type": "object"}
    return {"type": "string"}


def _build_tool_schema(fn: Callable[..., Any]) -> dict[str, Any]:
    target = inspect.unwrap(fn)
    sig = inspect.signature(target)
    try:
        hints = get_type_hints(target)
    except Exception:
        hints = {}
    props: dict[str, Any] = {}
    required: list[str] = []
    for pname, param in sig.parameters.items():
        ann = hints.get(pname, param.annotation)
        p_schema = _annotation_to_schema(ann) if ann is not inspect.Parameter.empty else {"type": "string"}
        if param.default is inspect.Parameter.empty:
            required.append(pname)
        elif param.default is not None:
            p_schema["default"] = param.default
        props[pname] = p_schema
    doc = inspect.getdoc(target) or fn.__name__
    summary = doc.splitlines()[0].strip()
    is_read_only = fn.__name__ in ("blender_get_scene_info", "blender_get_object_info", "blender_get_viewport_screenshot")
    schema_obj: dict[str, Any] = {
        "type": "object",
        "properties": props,
        "additionalProperties": False,
    }
    if required:
        schema_obj["required"] = required
    return {
        "name": fn.__name__,
        "description": doc,
        "inputSchema": schema_obj,
        "annotations": {
            "title": summary[:120],
            "readOnlyHint": is_read_only,
            "destructiveHint": fn.__name__ == "blender_execute_code",
            "idempotentHint": is_read_only,
            "openWorldHint": False,
        },
    }


_STDLIB_TOOLS_CACHE: list[dict[str, Any]] | None = None
_STDLIB_DISPATCH_MAP: dict[str, Callable[..., Any]] = {fn.__name__: fn for fn in ALL_TOOL_FUNCTIONS}


def get_stdlib_tool_definitions() -> list[dict[str, Any]]:
    global _STDLIB_TOOLS_CACHE
    if _STDLIB_TOOLS_CACHE is None:
        _STDLIB_TOOLS_CACHE = [_build_tool_schema(fn) for fn in ALL_TOOL_FUNCTIONS]
    return list(_STDLIB_TOOLS_CACHE)


def _serialize_call_result(res: Any) -> dict[str, Any]:
    if isinstance(res, CallToolResult):
        items: list[dict[str, Any]] = []
        for c in res.content:
            if isinstance(c, ImageContent) or getattr(c, "type", None) == "image":
                items.append(
                    {
                        "type": "image",
                        "data": getattr(c, "data", ""),
                        "mimeType": getattr(c, "mimeType", "image/png"),
                    }
                )
            elif isinstance(c, TextContent) or hasattr(c, "text"):
                items.append({"type": "text", "text": str(getattr(c, "text", ""))})
            else:
                items.append({"type": "text", "text": json.dumps(c, ensure_ascii=False, default=str)})
        return {"content": items, "isError": bool(getattr(res, "isError", False))}
    return {
        "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, default=str)}],
        "isError": bool(isinstance(res, dict) and res.get("isError") is True),
    }


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


class BlenderStdioServer:
    """Zero-dependency JSON-RPC 2.0 MCP stdio dispatcher for Blender MCP Suite."""

    def __init__(self) -> None:
        self.negotiated_version = DEFAULT_PROTOCOL_VERSION

    def handle_message(self, payload: Any) -> dict[str, Any] | None:
        if not isinstance(payload, Mapping):
            return _jsonrpc_error(None, JSONRPC_INVALID_REQUEST, "JSON-RPC payload must be an object.")
        has_id = "id" in payload
        req_id = payload.get("id")
        if payload.get("jsonrpc") != "2.0":
            return _jsonrpc_error(req_id if has_id else None, JSONRPC_INVALID_REQUEST, "'jsonrpc' must be '2.0'.")
        method = payload.get("method")
        if not isinstance(method, str) or not method.strip():
            return _jsonrpc_error(req_id if has_id else None, JSONRPC_INVALID_REQUEST, "'method' must be a string.")
        if not has_id:
            return None

        params = payload.get("params")
        if params is not None and not isinstance(params, Mapping):
            return _jsonrpc_error(req_id, JSONRPC_INVALID_PARAMS, "'params' must be an object.")
        params_map: Mapping[str, Any] = params or {}

        if method == "initialize":
            requested = str(params_map.get("protocolVersion") or "").strip()
            self.negotiated_version = (
                requested if requested in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
            )
            return _jsonrpc_result(
                req_id,
                {
                    "protocolVersion": self.negotiated_version,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                        "prompts": {"listChanged": False},
                    },
                    "serverInfo": {"name": "blender-mcp-suite", "version": __version__},
                    "instructions": SERVER_INSTRUCTIONS,
                },
            )
        if method == "ping":
            return _jsonrpc_result(req_id, {})
        if method == "tools/list":
            return _jsonrpc_result(req_id, {"tools": get_stdlib_tool_definitions()})
        if method == "resources/list":
            return _jsonrpc_result(req_id, {"resources": []})
        if method == "resources/templates/list":
            return _jsonrpc_result(req_id, {"resourceTemplates": []})
        if method == "prompts/list":
            return _jsonrpc_result(req_id, {"prompts": []})
        if method == "tools/call":
            tool_name = params_map.get("name")
            raw_args = params_map.get("arguments")
            if raw_args is None:
                raw_args = {}
            if not isinstance(tool_name, str) or tool_name not in _STDLIB_DISPATCH_MAP:
                return _jsonrpc_error(req_id, JSONRPC_INVALID_PARAMS, f"Unknown tool: {tool_name!r}")
            if not isinstance(raw_args, Mapping):
                return _jsonrpc_error(req_id, JSONRPC_INVALID_PARAMS, "'arguments' must be an object.")
            fn = _STDLIB_DISPATCH_MAP[tool_name]
            res = fn(**dict(raw_args))
            return _jsonrpc_result(req_id, _serialize_call_result(res))
        return _jsonrpc_error(req_id, JSONRPC_METHOD_NOT_FOUND, f"Method not found: {method}")


def _read_frame(stream: BinaryIO) -> tuple[bytes | None, bool]:
    while True:
        first_line = stream.readline(_MAX_MESSAGE_BYTES + 1)
        if not first_line:
            return None, False
        stripped = first_line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith(b"content-length:"):
            parts = stripped.split(b":", 1)
            length = int(parts[1].strip())
            if length < 0 or length > _MAX_MESSAGE_BYTES:
                raise ValueError(f"Invalid Content-Length: {length}")
            while True:
                hdr = stream.readline(4096)
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = stream.read(length)
            return (body, True) if body else (None, True)
        return stripped, False


def _write_frame(stream: BinaryIO, payload: Mapping[str, Any], *, content_length: bool) -> None:
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if content_length:
        stream.write(f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii"))
        stream.write(encoded)
    else:
        stream.write(encoded + b"\n")
    stream.flush()


def run_stdio_server(stdin: BinaryIO | None = None, stdout: BinaryIO | None = None) -> int:
    """Run the zero-dependency JSON-RPC 2.0 stdio loop until EOF."""
    in_stream = (
        stdin
        if stdin is not None
        else (sys.stdin.buffer if hasattr(sys.stdin, "buffer") else io.BytesIO(sys.stdin.read().encode("utf-8")))
    )
    out_stream = stdout if stdout is not None else sys.stdout.buffer
    dispatcher = BlenderStdioServer()
    while True:
        try:
            raw, use_cl = _read_frame(in_stream)
        except ValueError as exc:
            _write_frame(out_stream, _jsonrpc_error(None, JSONRPC_INVALID_REQUEST, str(exc)), content_length=False)
            continue
        if raw is None:
            break
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            _write_frame(
                out_stream,
                _jsonrpc_error(None, JSONRPC_PARSE_ERROR, f"Parse error: {exc}"),
                content_length=use_cl,
            )
            continue
        resp = dispatcher.handle_message(parsed)
        if resp is not None:
            _write_frame(out_stream, resp, content_length=use_cl)
    return 0


def main() -> None:
    """CLI entry point for running the Blender MCP Server."""
    parser = argparse.ArgumentParser(description="Blender Model Context Protocol (MCP) Server")
    parser.add_argument("--host", default=DEFAULT_HOST, help="Blender daemon host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Blender daemon port (default: 9876)")
    parser.add_argument("--transport", default="stdio", choices=["stdio", "sse"], help="MCP transport (default: stdio)")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")

    args = parser.parse_args()

    log_level = logging.DEBUG if args.debug else logging.WARNING
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stderr,
    )

    if args.transport == "sse":
        if mcp is None:
            raise RuntimeError("SSE transport requires the 'mcp' package to be installed.")
        mcp.run(transport="sse")
        return

    raise SystemExit(run_stdio_server())


if __name__ == "__main__":
    main()
