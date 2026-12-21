"""Desktop controls for the optional local MCP process."""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("agent.py")


def status(base):
    pref = base / "allow-mcp-mac"
    active = pref.is_file() and not pref.is_symlink()
    usable = SCRIPT.is_file() and os.access(sys.executable, os.X_OK)
    message = ""
    if not usable:
        message = "AppHarvest needs a complete installation. Reinstall the app to repair the local connector."
    elif active:
        message = "Restart your AI app after setup. If you move AppHarvest, copy the setup again."
    return {"enabled": active, "available": usable, "message": message}


def toggle(base, active):
    if type(active) is not bool:
        return "Invalid access setting."
    pref = base / "allow-mcp-mac"
    try:
        if active:
            if not status(base)["available"] or pref.is_symlink():
                return "MCP could not be enabled. Check the installation."
            pref.touch(mode=0o600)
            return "MCP enabled. Choose a setup option below."
        pref.unlink(missing_ok=True)
        return "MCP access is off. Future requests will be blocked."
    except OSError:
        return "Setting unchanged. Check Application Support permissions."


def setup_text(kind):
    # Preserve the venv interpreter path. Resolving its symlink loses the packages.
    command = sys.executable
    args = ["-I", "-B", "-u", str(SCRIPT)]
    if kind == "codex":
        return shlex.join(["codex", "mcp", "add", "appharvest", "--", command, *args])
    if kind == "json":
        return json.dumps(
            {"mcpServers": {"appharvest": {"command": command, "args": args}}}, indent=2
        )
    raise ValueError("Unknown configuration")


def copy_setup(base, kind):
    current = status(base)
    if not current["available"] or not current["enabled"]:
        return "Enable local AI tools first."
    if kind not in ("json", "codex"):
        return "Unknown setup format."
    try:
        subprocess.run(
            ["/usr/bin/pbcopy"],
            input=setup_text(kind).encode(),
            check=True,
            timeout=5,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return "Could not use the clipboard. Try again."
    return "Codex command copied." if kind == "codex" else "MCP configuration copied."
