"""Backward-compatible wrapper forwarding to src/blender_mcp/daemon/mock_bpy.py."""

import importlib.util
from pathlib import Path

_TARGET = Path(__file__).resolve().parents[1] / "src" / "blender_mcp" / "daemon" / "mock_bpy.py"
_spec = importlib.util.spec_from_file_location("_blender_mcp_mock_bpy_impl", _TARGET)
if _spec is None or _spec.loader is None:
    raise ImportError(f"Unable to load mock_bpy implementation from {_TARGET}")
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
for _k, _v in vars(_mod).items():
    if not _k.startswith("__") or _k == "__doc__":
        globals()[_k] = _v
