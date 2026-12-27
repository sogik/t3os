# T3OS Agent Screens for Homedroid (ARM64 / AMD64)

Runs T3OS's per-session agent screens (`t3os-space`, `desktop_mcp.py`, Xvnc, Openbox, tint2, and Google Chrome) inside Homedroid's Debian 12 PRoot container without systemd.

## What is adapted

- **No systemd:** `homedroid/bin/systemd-run` and `homedroid/bin/systemctl` stand in for `t3os-space`'s two user-systemd calls, grouping each screen's processes by session ID and logging to `/tmp/t3os-logs/`.
- **ARM64 and AMD64:** Installs Debian 12 screen packages and Google Chrome for `dpkg --print-architecture` (`arm64` or `amd64`).
- **No user namespaces:** `/usr/local/bin/google-chrome` passes `--no-sandbox --test-type` when `/etc/t3os/homedroid` or `T3OS_NO_SANDBOX=1` is present.
- **Claude Code, Codex, and Antigravity:** `homedroid/configure_agents.py` registers and cleanly removes the `desktop` MCP server for all three agents while preserving existing MCP servers.
