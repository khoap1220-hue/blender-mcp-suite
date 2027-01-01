"""Backward-compatible wrapper forwarding to src/blender_mcp/daemon/blender_mcp_daemon.py."""

import importlib.util
from pathlib import Path
import runpy
import sys

_TARGET = Path(__file__).resolve().parents[1] / "src" / "blender_mcp" / "daemon" / "blender_mcp_daemon.py"
_TARGET_DIR = str(_TARGET.parent)
if _TARGET_DIR not in sys.path:
    sys.path.insert(0, _TARGET_DIR)

if __name__ == "__main__":
    runpy.run_path(str(_TARGET), run_name="__main__")
else:
    _spec = importlib.util.spec_from_file_location("_blender_mcp_daemon_impl", _TARGET)
    if _spec is None or _spec.loader is None:
        raise ImportError(f"Unable to load daemon implementation from {_TARGET}")
    _mod = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)
    for _k, _v in vars(_mod).items():
        if not _k.startswith("__") or _k == "__doc__":
            globals()[_k] = _v
