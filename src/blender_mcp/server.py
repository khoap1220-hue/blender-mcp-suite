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
    if len(val) >= 2 and val[0] == val[-1] and val[0] in {'"', "'"}:
        val = val[1:-1].strip()
    if not val or val.startswith("${user_config.") or (val.startswith("${") and val.endswith("}")):
        return default
    return val


def _parse_port(raw: str | int | None, default: int = 9876) -> int:
    if isinstance(raw, int):
        return raw if 1 <= raw <= 65535 else default
    cleaned = _clean_env(raw, str(default))
    try:
        port = int(cleaned)
    except ValueError:
        return default
    return port if 1 <= port <= 65535 else default


def resolve_blender_host(raw: str | None = None, default: str = "127.0.0.1") -> str:
    """Resolve Blender daemon host, falling back to default on empty or unexpanded ${user_config.*} templates."""
    candidate = raw if raw is not None else os.environ.get("BLENDER_HOST")
    return _clean_env(candidate, default)


def resolve_blender_port(raw: str | int | None = None, default: int = 9876) -> int:
    """Resolve Blender daemon port, guarding int() against literal ${user_config.blender_port} templates."""
    candidate = raw if raw is not None else os.environ.get("BLENDER_PORT")
    return _parse_port(candidate, default)


# Environment and default configurations
DEFAULT_HOST: str = resolve_blender_host()
DEFAULT_PORT: int = resolve_blender_port()

SERVER_INSTRUCTIONS = (
    "Comprehensive 3D MCP Server for Blender 4.1+ enabling automated modeling, "
    "PBR materials, rigging, lighting, and rendering."
)

# Shared lifecycle singletons
_daemon_manager: Optional[DaemonManager] = None
_socket_client: Optional[BlenderSocketClient] = None
_server_lock = threading.Lock()


def get_active_daemon_manager(
    host: str | None = None,
    port: int | str | None = None,
) -> DaemonManager:
    """Get or create singleton DaemonManager."""
    global _daemon_manager
    resolved_host = resolve_blender_host(host)
    resolved_port = resolve_blender_port(port)
    with _server_lock:
        if _daemon_manager is None:
            _daemon_manager = DaemonManager(host=resolved_host, port=resolved_port)
        return _daemon_manager


def get_active_client(
    host: str | None = None,
    port: int | str | None = None,
) -> BlenderSocketClient:
    """
    Get or create singleton BlenderSocketClient.
    Ensures Blender daemon is running (auto-attaches or spawns headless).
    """
    global _socket_client
    resolved_host = resolve_blender_host(host)
    resolved_port = resolve_blender_port(port)
    with _server_lock:
        if _socket_client is None:
            dm = get_active_daemon_manager(host=resolved_host, port=resolved_port)
            dm.ensure_daemon_running()

            client = BlenderSocketClient(
                host=resolved_host,
                port=resolved_port,
                daemon_manager=dm,
            )
            client.connect()
            _socket_client = client
            set_client(client)
            logger.info("BlenderSocketClient initialized and connected to %s:%s", resolved_host, resolved_port)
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

def audit_3d_mesh_export_readiness_prompt(
    object_name: str = "",
    target_engine: str = "gltf",
) -> str:
    """Audit Blender mesh transforms, modifiers, scale, and PBR material slots for export readiness."""
    clean_obj = (object_name or "").strip()
    clean_engine = (target_engine or "gltf").strip() or "gltf"
    scope_desc = f"mesh object `{clean_obj}`" if clean_obj else "all mesh objects in the active scene"
    obj_step = (
        f'2. Call `blender_get_object_info` with `name="{clean_obj}"` to inspect transforms, '
        "bounding box, dimensions, and unapplied modifiers.\n"
        if clean_obj
        else "2. Call `blender_get_object_info` on each primary mesh object to inspect transforms, "
        "bounding box, dimensions, and unapplied modifiers.\n"
    )
    return (
        f"Audit 3D export readiness of {scope_desc} for `{clean_engine}` pipeline delivery:\n"
        "1. Call `blender_get_scene_info` with `detailed=True` to inventory vertex/face counts, "
        "hierarchy parenting, and material slots.\n"
        f"{obj_step}"
        "3. Flag non-uniform or unapplied scale (`scale != [1, 1, 1]`), missing Principled BSDF materials, "
        "cyclic hierarchy issues, or excessive polygon budgets, and recommend exact `blender_transform_object` "
        "(`apply_transform=True`) and PBR fixes."
    )


def stage_pbr_turntable_shot_prompt(
    target_object: str,
    render_engine: str = "CYCLES",
) -> str:
    """Stage a Principled BSDF PBR material, studio 3-point lighting, tracked camera, and render setup."""
    clean_target = (target_object or "").strip()
    if not clean_target:
        raise ValueError("Missing required prompt argument: 'target_object'")
    clean_engine = (render_engine or "CYCLES").strip().upper() or "CYCLES"
    if clean_engine not in {"CYCLES", "BLENDER_EEVEE_NEXT", "BLENDER_WORKBENCH"}:
        clean_engine = "CYCLES"
    return (
        f"Stage a clean PBR studio turntable render for `{clean_target}` using `{clean_engine}`:\n"
        f'1. Call `blender_get_object_info` (`name="{clean_target}"`) to read world bounds and center.\n'
        "2. Configure or verify Principled BSDF shading via `blender_create_material`, "
        "`blender_configure_pbr`, and `blender_assign_material`.\n"
        "3. Set up 3-point studio area lighting (`Key_Light`, `Fill_Light`, `Rim_Light`) with "
        "`blender_setup_light` and ambient fill with `blender_setup_world_hdri`.\n"
        f'4. Frame `{clean_target}` using `blender_setup_camera` (`focal_length=50.0`, `set_active=True`) '
        f'and lock aim with `blender_camera_track_to` (`target_object="{clean_target}"`).\n'
        f'5. Call `blender_configure_render_engine` (`engine="{clean_engine}"`, `film_transparent=True`) '
        "and capture a preview with `blender_get_viewport_screenshot`."
    )


BLENDER_MCP_PROMPTS: tuple[dict[str, Any], ...] = (
    {
        "name": "audit-3d-mesh-export-readiness",
        "description": (
            "Inspect scene hierarchy, mesh transforms, unapplied scale, modifiers, and PBR material "
            "slots before GLB/FBX game-engine export."
        ),
        "arguments": [
            {
                "name": "object_name",
                "description": "Optional target mesh object name (audits entire scene if omitted).",
                "required": False,
            },
            {
                "name": "target_engine",
                "description": "Target export profile ('gltf', 'unity', or 'unreal'; default: 'gltf').",
                "required": False,
            },
        ],
    },
    {
        "name": "stage-pbr-turntable-shot",
        "description": (
            "Configure Principled BSDF PBR shading, 3-point studio lighting, Track-To camera, "
            "and transparent Cycles/Eevee render settings for a target 3D object."
        ),
        "arguments": [
            {
                "name": "target_object",
                "description": "Exact name of the target 3D object in the Blender scene.",
                "required": True,
            },
            {
                "name": "render_engine",
                "description": "Render engine ('CYCLES' or 'BLENDER_EEVEE_NEXT'; default: 'CYCLES').",
                "required": False,
            },
        ],
    },
)


def dispatch_blender_prompt(name: str, arguments: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Render an MCP GetPromptResult payload or raise KeyError / ValueError."""
    args = arguments if isinstance(arguments, Mapping) else {}
    if name == "audit-3d-mesh-export-readiness":
        text = audit_3d_mesh_export_readiness_prompt(
            object_name=str(args.get("object_name", "") or ""),
            target_engine=str(args.get("target_engine", "gltf") or "gltf"),
        )
        return {
            "description": BLENDER_MCP_PROMPTS[0]["description"],
            "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
        }
    if name == "stage-pbr-turntable-shot":
        text = stage_pbr_turntable_shot_prompt(
            target_object=str(args.get("target_object", "")),
            render_engine=str(args.get("render_engine", "CYCLES") or "CYCLES"),
        )
        return {
            "description": BLENDER_MCP_PROMPTS[1]["description"],
            "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
        }
    raise KeyError(name)


if FastMCP is not None:
    mcp: Any = FastMCP(
        name="Blender MCP Server",
        instructions=SERVER_INSTRUCTIONS,
    )
    register_all_tools(mcp)
    mcp.prompt(
        name="audit-3d-mesh-export-readiness",
        description=BLENDER_MCP_PROMPTS[0]["description"],
    )(audit_3d_mesh_export_readiness_prompt)
    mcp.prompt(
        name="stage-pbr-turntable-shot",
        description=BLENDER_MCP_PROMPTS[1]["description"],
    )(stage_pbr_turntable_shot_prompt)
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
            return _jsonrpc_result(req_id, {"prompts": list(BLENDER_MCP_PROMPTS)})
        if method == "prompts/get":
            prompt_name = params_map.get("name")
            raw_pargs = params_map.get("arguments")
            if raw_pargs is None:
                raw_pargs = {}
            if not isinstance(prompt_name, str) or not isinstance(raw_pargs, Mapping):
                return _jsonrpc_error(req_id, JSONRPC_INVALID_PARAMS, "Invalid prompt parameters.")
            try:
                return _jsonrpc_result(req_id, dispatch_blender_prompt(prompt_name, raw_pargs))
            except KeyError:
                return _jsonrpc_error(req_id, JSONRPC_INVALID_PARAMS, f"Unknown prompt: {prompt_name!r}")
            except ValueError as exc:
                return _jsonrpc_error(req_id, JSONRPC_INVALID_PARAMS, str(exc))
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
    parser.add_argument("--host", default=resolve_blender_host(), help="Blender daemon host (default: 127.0.0.1)")
    parser.add_argument(
        "--port",
        type=lambda v: resolve_blender_port(v, 9876),
        default=resolve_blender_port(),
        help="Blender daemon port (default: 9876)",
    )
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
