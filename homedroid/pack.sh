#!/usr/bin/env bash
# Packs the T3OS Agent Screens files needed by Homedroid into a deterministic tarball.
#   homedroid/pack.sh [output-path]
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
VER=$(cat "$ROOT/VERSION")
OUT=${1:-"$ROOT/t3os-homedroid-screens-${VER}-homedroid.1.tar.gz"}

FILES=(
  VERSION
  LICENSE
  homedroid/README.md
  homedroid/install.sh
  homedroid/configure_agents.py
  homedroid/bin/systemd-run
  homedroid/bin/systemctl
  homedroid/bin/t3os-homedroid-spaced
  homedroid/etc/t3os/AGENTS.md
  homedroid/etc/claude-code/managed-settings.json
  stick/root/usr/local/bin/t3os-space
  stick/root/usr/local/bin/google-chrome
  stick/root/usr/local/lib/t3os/panel
  stick/root/usr/local/lib/t3os/desktop_mcp.py
  stick/root/usr/local/lib/t3os/wait_button.py
  stick/root/usr/local/lib/t3os/agent-shell.sh
  stick/root/etc/xdg/t3os/tint2rc
  stick/root/etc/xdg/t3os/Xresources
  stick/root/etc/xdg/t3os/openbox-menu.xml
  stick/root/etc/gtk-3.0/settings.ini
  stick/root/etc/gtk-4.0/settings.ini
  stick/root/usr/share/glib-2.0/schemas/90_t3os.gschema.override
  stick/root/usr/local/share/t3os/desktop.png
  stick/root/usr/local/share/fonts/t3os
  stick/root/usr/local/share/themes/t3os/openbox-3
  stick/root/usr/local/share/applications
)

# Deterministic archive: sorted entries, fixed mtime, root owner, gzip -n.
tar -C "$ROOT" --sort=name --mtime='UTC 2026-01-01' --owner=0 --group=0 --numeric-owner \
  -cf - "${FILES[@]}" | gzip -n >"$OUT"

sha256sum "$OUT"
