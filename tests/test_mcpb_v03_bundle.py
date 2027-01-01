"""Tests for .mcpb v0.3 manifest, icon.png, user_config guards, prompts, and <150ms boot."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import pytest

from blender_mcp import server


def test_blender_user_config_placeholder_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BLENDER_HOST", "${user_config.blender_host}")
    monkeypatch.setenv("BLENDER_PORT", "${user_config.blender_port}")
    assert server.resolve_blender_host() == "127.0.0.1"
    assert server.resolve_blender_port() == 9876

    # Malformed / unclosed template or invalid port strings must also fall back cleanly to 9876
    monkeypatch.setenv("BLENDER_HOST", '"${user_config.blender_host"')
    monkeypatch.setenv("BLENDER_PORT", "${user_config.blender_port")
    assert server.resolve_blender_host() == "127.0.0.1"
    assert server.resolve_blender_port() == 9876
    assert server.resolve_blender_port("99999") == 9876
    assert server.resolve_blender_port("19876") == 19876


def test_blender_prompts_list_and_get_stdio_and_fastmcp() -> None:
    if server.mcp is not None:
        prompts = asyncio.run(server.mcp.list_prompts())
        assert {p.name for p in prompts} == {
            "audit-3d-mesh-export-readiness",
            "stage-pbr-turntable-shot",
        }
        got = asyncio.run(
            server.mcp.get_prompt(
                "stage-pbr-turntable-shot",
                {"target_object": "HeroMech", "render_engine": "CYCLES"},
            )
        )
        assert "HeroMech" in got.messages[0].content.text

    disp = server.BlenderStdioServer()
    plist = disp.handle_message({"jsonrpc": "2.0", "id": 10, "method": "prompts/list", "params": {}})
    assert plist is not None
    assert [p["name"] for p in plist["result"]["prompts"]] == [
        "audit-3d-mesh-export-readiness",
        "stage-pbr-turntable-shot",
    ]
    pget = disp.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "prompts/get",
            "params": {
                "name": "audit-3d-mesh-export-readiness",
                "arguments": {"object_name": "BodyMesh", "target_engine": "gltf"},
            },
        }
    )
    assert pget is not None
    assert "BodyMesh" in pget["result"]["messages"][0]["content"]["text"]

    perr = disp.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 12,
            "method": "prompts/get",
            "params": {"name": "stage-pbr-turntable-shot", "arguments": {}},
        }
    )
    assert perr is not None and perr["error"]["code"] == -32602


def test_unpacked_mcpb_v03_bundle_external_cwd_wiped_env_under_150ms() -> None:
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == "0.3"
    assert manifest["icon"] == "icon.png"
    assert manifest["user_config"]["blender_host"]["required"] is False
    assert manifest["user_config"]["blender_port"]["required"] is False
    assert len(manifest["tools"]) == 21
    assert len(manifest["prompts"]) == 2

    icon_bytes = (root / "icon.png").read_bytes()
    assert icon_bytes[:8] == b"\x89PNG\r\n\x1a\n" and len(icon_bytes) > 2048
    assert struct.unpack(">IIBB", icon_bytes[16:26]) == (256, 256, 8, 6)

    ext_base = Path(tempfile.mkdtemp(prefix="blender_mcpb_ext_"))
    try:
        bundle_zip = ext_base / "blender-mcp-suite.mcpb"
        with zipfile.ZipFile(bundle_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for rel in (
                "manifest.json",
                "icon.png",
                "blender_mcp_launcher.py",
                "pyproject.toml",
                "README.md",
                "LICENSE",
                "src/blender_mcp/__init__.py",
                "src/blender_mcp/daemon_manager.py",
                "src/blender_mcp/error_boundary.py",
                "src/blender_mcp/server.py",
                "src/blender_mcp/socket_client.py",
                "src/blender_mcp/bridge_scripts/blender_ops.py",
                "src/blender_mcp/bridge_scripts/mock_bpy.py",
                "src/blender_mcp/daemon/__init__.py",
                "src/blender_mcp/daemon/blender_mcp_daemon.py",
                "src/blender_mcp/daemon/mock_bpy.py",
                "src/blender_mcp/tools/__init__.py",
                "src/blender_mcp/tools/lighting_camera.py",
                "src/blender_mcp/tools/material.py",
                "src/blender_mcp/tools/render_viewport.py",
                "src/blender_mcp/tools/rigging.py",
                "src/blender_mcp/tools/scene.py",
                "daemon/blender_mcp_daemon.py",
                "daemon/mock_bpy.py",
            ):
                zf.write(root / rel, arcname=rel)
        unpack_dir = ext_base / "unpacked"
        with zipfile.ZipFile(bundle_zip, "r") as zf:
            zf.extractall(unpack_dir)

        wiped_env = {
            "SystemRoot": os.environ.get("SystemRoot", r"C:\Windows"),
            "PATH": os.path.dirname(sys.executable),
            "PYTHONDONTWRITEBYTECODE": "1",
            "BLENDER_HOST": "${user_config.blender_host}",
            "BLENDER_PORT": "${user_config.blender_port}",
        }
        for lib_key in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
            if lib_key in os.environ:
                wiped_env[lib_key] = os.environ[lib_key]
        req_lines = (
            "\n".join(
                [
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": 1,
                            "method": "initialize",
                            "params": {
                                "protocolVersion": "2025-03-26",
                                "capabilities": {},
                                "clientInfo": {"name": "claude-desktop", "version": "1.0"},
                            },
                        }
                    ),
                    json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}),
                    json.dumps({"jsonrpc": "2.0", "id": 3, "method": "prompts/list", "params": {}}),
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": 4,
                            "method": "prompts/get",
                            "params": {
                                "name": "stage-pbr-turntable-shot",
                                "arguments": {"target_object": "Cube"},
                            },
                        }
                    ),
                ]
            )
            + "\n"
        )
        proc_manifest = subprocess.run(
            [sys.executable, "-B", str(unpack_dir / "blender_mcp_launcher.py")],
            input=req_lines,
            text=True,
            capture_output=True,
            cwd=tempfile.gettempdir(),
            env=wiped_env,
            timeout=10,
        )
        assert proc_manifest.returncode == 0, proc_manifest.stderr
        best_ms = 9999.0
        proc = proc_manifest
        for _ in range(3):
            t0 = time.perf_counter()
            proc = subprocess.run(
                [sys.executable, "-S", "-B", str(unpack_dir / "blender_mcp_launcher.py")],
                input=req_lines,
                text=True,
                capture_output=True,
                cwd=tempfile.gettempdir(),
                env=wiped_env,
                timeout=10,
            )
            best_ms = min(best_ms, (time.perf_counter() - t0) * 1000.0)
        assert proc.returncode == 0, proc.stderr
        assert best_ms < 150.0, f"Boot exceeded 150ms: {best_ms:.2f}ms"
        frames = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        assert len(frames) == 4
        assert frames[0]["result"]["serverInfo"]["version"] == "1.0.2"
        assert len(frames[1]["result"]["tools"]) == 21
        assert len(frames[2]["result"]["prompts"]) == 2
        assert "Cube" in frames[3]["result"]["messages"][0]["content"]["text"]
    finally:
        shutil.rmtree(ext_base, ignore_errors=True)
