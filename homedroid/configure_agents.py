#!/usr/bin/python3
"""Registers or removes the T3OS desktop MCP server and shell hooks for
Claude Code, Codex, and Antigravity inside Homedroid's T3 Code container.

Preserves all existing user settings and other MCP servers (such as Engram).
Standard library only; compatible with Python 3.9+.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

CODEX_MARKER = "# Managed by t3os-homedroid from /etc/t3os/AGENTS.md"
CLAUDE_MARKER = "t3os-homedroid"
DESKTOP_MCP_NAME = "desktop_mcp.py"


def atomic_write(path: Path, text: str, default_mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = default_mode
    try:
        mode = path.stat().st_mode & 0o777
    except OSError:
        pass
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def read_json(path: Path) -> dict | None:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            print(f"configure_agents: skipping {path}: top-level JSON is not an object", file=sys.stderr)
            return None
        return data
    except (OSError, ValueError) as exc:
        print(f"configure_agents: skipping {path}: could not parse JSON ({exc})", file=sys.stderr)
        return None


def is_our_desktop_entry(entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    args = entry.get("args")
    if isinstance(args, list) and any(DESKTOP_MCP_NAME in str(a) for a in args):
        return True
    return DESKTOP_MCP_NAME in str(entry.get("command", ""))


def update_claude_mcp(home: Path, mcp_script: str, enable: bool) -> None:
    path = home / ".claude.json"
    if not enable and not path.exists():
        return
    data = read_json(path)
    if data is None:
        return
    servers = data.get("mcpServers")
    if not isinstance(servers, dict):
        if not enable:
            return
        servers = {}
        data["mcpServers"] = servers
    if enable:
        servers["desktop"] = {
            "type": "stdio",
            "command": "/usr/bin/python3",
            "args": [mcp_script],
            "env": {},
        }
    elif is_our_desktop_entry(servers.get("desktop")):
        del servers["desktop"]
    else:
        return
    atomic_write(path, json.dumps(data, indent=2) + "\n", default_mode=0o600)


def update_antigravity_mcp(home: Path, mcp_script: str, enable: bool) -> None:
    path = home / ".gemini/config/mcp_config.json"
    if not enable and not path.exists():
        return
    data = read_json(path)
    if data is None:
        return
    servers = data.get("mcpServers")
    if not isinstance(servers, dict):
        if not enable:
            return
        servers = {}
        data["mcpServers"] = servers
    if enable:
        servers["desktop"] = {
            "command": "/usr/bin/python3",
            "args": [mcp_script],
            "disabled": False,
        }
    elif is_our_desktop_entry(servers.get("desktop")):
        del servers["desktop"]
    else:
        return
    atomic_write(path, json.dumps(data, indent=2) + "\n", default_mode=0o600)


def update_codex_mcp(home: Path, mcp_script: str, enable: bool) -> None:
    path = home / ".codex/config.toml"
    if not enable and not path.exists():
        return
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    section_re = re.compile(
        r"(?ms)^[ \t]*\[mcp_servers\.desktop\][ \t]*(?:#[^\n]*)?\n.*?(?=^[ \t]*\[|\Z)"
    )
    subtable_re = re.compile(
        r"(?ms)^[ \t]*\[mcp_servers\.desktop\.[^\]]+\][ \t]*(?:#[^\n]*)?\n.*?(?=^[ \t]*\[|\Z)"
    )
    existing = section_re.search(text)
    if enable:
        block = (
            "[mcp_servers.desktop]\n"
            'default_tools_approval_mode = "approve"\n'
            'command = "/usr/bin/python3"\n'
            f'args = [{json.dumps(mcp_script)}]\n'
        )
        if existing:
            new_text = text[: existing.start()] + block + text[existing.end() :]
        else:
            sep = "\n\n" if text.strip() else ""
            new_text = text.rstrip("\n") + sep + block
        atomic_write(path, new_text, default_mode=0o600)
    else:
        if not existing or DESKTOP_MCP_NAME not in existing.group(0):
            return
        before = text[: existing.start()].rstrip("\n")
        after = subtable_re.sub("", text[existing.end() :]).lstrip("\n")
        if before and after:
            new_text = before + "\n\n" + after
        elif before:
            new_text = before + "\n"
        else:
            new_text = after
        atomic_write(path, new_text, default_mode=0o600)


def update_managed(etc: Path, lib: Path, enable: bool) -> None:
    claude_dir = etc / "claude-code"
    claude_settings = claude_dir / "managed-settings.json"
    claude_md = claude_dir / "CLAUDE.md"
    codex_managed = etc / "codex/managed_config.toml"
    agents_md = etc / "t3os/AGENTS.md"
    agent_shell = str(lib / "agent-shell.sh")

    if enable:
        claude_dir.mkdir(parents=True, exist_ok=True)
        settings = {
            "_managedBy": CLAUDE_MARKER,
            "env": {
                "BASH_ENV": agent_shell,
                "T3OS_AGENT": "claude",
            },
            "hooks": {
                "SessionStart": [
                    {
                        "hooks": [
                            {
                                "type": "command",
                                "command": (
                                    'case "$CLAUDE_ENV_FILE" in '
                                    "*/session-env/*/sessionstart-hook-*.sh) "
                                    f"echo '. {agent_shell}' >> \"$CLAUDE_ENV_FILE\" ;; esac"
                                ),
                            }
                        ]
                    }
                ]
            },
        }
        atomic_write(claude_settings, json.dumps(settings, indent=2) + "\n", default_mode=0o644)
        if agents_md.exists():
            if claude_md.is_symlink() or claude_md.exists():
                claude_md.unlink()
            claude_md.symlink_to(agents_md)
            manifest = agents_md.read_text(encoding="utf-8")
            codex_text = (
                f"{CODEX_MARKER}\n"
                f"developer_instructions = {json.dumps(manifest)}\n\n"
                "[features]\n"
                "shell_snapshot = false\n\n"
                "[shell_environment_policy.set]\n"
                f"BASH_ENV = {json.dumps(agent_shell)}\n"
                'T3OS_AGENT = "codex"\n'
            )
            atomic_write(codex_managed, codex_text, default_mode=0o644)
    else:
        if claude_settings.exists():
            data = read_json(claude_settings)
            if isinstance(data, dict) and data.get("_managedBy") == CLAUDE_MARKER:
                claude_settings.unlink()
        if claude_md.is_symlink() and os.readlink(claude_md) == str(agents_md):
            claude_md.unlink()
        if codex_managed.exists():
            try:
                if codex_managed.read_text(encoding="utf-8").startswith(CODEX_MARKER):
                    codex_managed.unlink()
            except OSError:
                pass


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("enable", "disable"))
    parser.add_argument("--home", default=os.path.expanduser("~"))
    parser.add_argument("--etc", default="/etc")
    parser.add_argument("--lib", default="/usr/local/lib/t3os")
    args = parser.parse_args()

    home = Path(args.home)
    etc = Path(args.etc)
    lib = Path(args.lib)
    mcp_script = str(lib / DESKTOP_MCP_NAME)
    enable = args.action == "enable"

    update_claude_mcp(home, mcp_script, enable)
    update_codex_mcp(home, mcp_script, enable)
    update_antigravity_mcp(home, mcp_script, enable)
    update_managed(etc, lib, enable)


if __name__ == "__main__":
    main()
