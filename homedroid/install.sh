#!/usr/bin/env bash
# Installs, enables, or disables T3OS Agent Screens inside Homedroid's Debian 12
# T3 Code container (arm64 and amd64, without systemd).
#
#   homedroid/install.sh enable            install packages/files and register MCP for agents
#   homedroid/install.sh disable           stop spaces and remove MCP/managed agent config
#   homedroid/install.sh configure-agents  refresh Claude Code, Codex, and Antigravity MCP config
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
SRC=$(cd "$HERE/.." && pwd)
ACTION=${1:-enable}
STAMP=/usr/local/lib/t3os/.homedroid-packages
PKG_REV=1

screen_packages=(
  tigervnc-standalone-server tigervnc-tools openbox tint2 feh xdotool
  x11-utils x11-xserver-utils xauth xterm dbus-x11 at-spi2-core
  python3-pyatspi python3-pil imagemagick libglib2.0-bin ca-certificates
  fonts-noto-core fonts-noto-color-emoji fonts-liberation
)

install_files() {
  mkdir -p /etc/xdg/t3os /etc/t3os /etc/gtk-3.0 /etc/gtk-4.0 \
    /usr/local/bin /usr/local/lib/t3os/homedroid-bin \
    /usr/local/share/t3os /usr/local/share/fonts/t3os \
    /usr/local/share/themes/t3os/openbox-3 /usr/local/share/applications \
    /usr/share/glib-2.0/schemas

  # Upstream T3OS screen runtime and desktop look.
  install -m 755 "$SRC/stick/root/usr/local/bin/t3os-space" /usr/local/bin/t3os-space
  install -m 755 "$SRC/stick/root/usr/local/bin/google-chrome" /usr/local/bin/google-chrome
  install -m 755 "$SRC/stick/root/usr/local/lib/t3os/panel" /usr/local/lib/t3os/panel
  install -m 644 "$SRC/stick/root/usr/local/lib/t3os/desktop_mcp.py" /usr/local/lib/t3os/desktop_mcp.py
  install -m 644 "$SRC/stick/root/usr/local/lib/t3os/wait_button.py" /usr/local/lib/t3os/wait_button.py
  install -m 644 "$SRC/stick/root/usr/local/lib/t3os/agent-shell.sh" /usr/local/lib/t3os/agent-shell.sh
  install -m 644 "$SRC/stick/root/etc/xdg/t3os/tint2rc" /etc/xdg/t3os/tint2rc
  install -m 644 "$SRC/stick/root/etc/xdg/t3os/Xresources" /etc/xdg/t3os/Xresources
  install -m 644 "$SRC/stick/root/etc/xdg/t3os/openbox-menu.xml" /etc/xdg/t3os/openbox-menu.xml
  install -m 644 "$SRC/stick/root/etc/gtk-3.0/settings.ini" /etc/gtk-3.0/settings.ini
  install -m 644 "$SRC/stick/root/etc/gtk-4.0/settings.ini" /etc/gtk-4.0/settings.ini
  install -m 644 "$SRC/stick/root/usr/share/glib-2.0/schemas/90_t3os.gschema.override" \
    /usr/share/glib-2.0/schemas/90_t3os.gschema.override
  install -m 644 "$SRC/stick/root/usr/local/share/t3os/desktop.png" /usr/local/share/t3os/desktop.png
  cp -f "$SRC/stick/root/usr/local/share/fonts/t3os/"* /usr/local/share/fonts/t3os/
  cp -f "$SRC/stick/root/usr/local/share/themes/t3os/openbox-3/"* /usr/local/share/themes/t3os/openbox-3/
  cp -f "$SRC/stick/root/usr/local/share/applications/"* /usr/local/share/applications/

  # Homedroid container adaptations (systemd stand-ins, daemon wrapper, agent guide).
  install -m 755 "$HERE/bin/systemd-run" /usr/local/lib/t3os/homedroid-bin/systemd-run
  install -m 755 "$HERE/bin/systemctl" /usr/local/lib/t3os/homedroid-bin/systemctl
  install -m 755 "$HERE/bin/t3os-homedroid-spaced" /usr/local/lib/t3os/homedroid-bin/t3os-homedroid-spaced
  install -m 755 "$HERE/configure_agents.py" /usr/local/lib/t3os/configure_agents.py
  install -m 644 "$HERE/etc/t3os/AGENTS.md" /etc/t3os/AGENTS.md
  printf '%s\n' "homedroid" >/etc/t3os/homedroid
}

install_packages() {
  if [[ $(cat "$STAMP" 2>/dev/null || true) == "$PKG_REV" ]] &&
    command -v Xvnc >/dev/null && command -v google-chrome-stable >/dev/null; then
    return 0
  fi

  local arch
  arch=$(dpkg --print-architecture)
  case "$arch" in
    arm64 | amd64) ;;
    *)
      echo "t3os-homedroid: unsupported Debian architecture: $arch" >&2
      exit 1
      ;;
  esac

  export DEBIAN_FRONTEND=noninteractive
  local apt=(apt-get -y -o DPkg::Lock::Timeout=600 -o Dpkg::Options::=--force-confdef
    -o Dpkg::Options::=--force-confold)

  echo "Installing T3OS agent screen packages ($arch)..."
  apt-get update
  "${apt[@]}" install --no-install-recommends "${screen_packages[@]}"

  if ! command -v google-chrome-stable >/dev/null; then
    local deb
    deb=$(mktemp /tmp/google-chrome-XXXXXX.deb)
    trap 'rm -f "${deb:-}"' RETURN
    echo "Downloading Google Chrome ($arch)..."
    curl -fsSL --retry 3 -o "$deb" \
      "https://dl.google.com/linux/direct/google-chrome-stable_current_${arch}.deb"
    "${apt[@]}" install "$deb"
    rm -f "$deb"
    trap - RETURN
  fi

  apt-get clean
  rm -rf /var/lib/apt/lists/*
  printf '%s\n' "$PKG_REV" >"$STAMP"
}

configure_desktop() {
  if [[ -f /etc/xdg/openbox/rc.xml ]]; then
    sed -e 's|<name>Clearlooks</name>|<name>t3os</name>|' \
      -e 's|<titleLayout>.*</titleLayout>|<titleLayout>LIMC</titleLayout>|' \
      -e 's|<name>sans</name>|<name>IBM Plex Sans Condensed Medium</name>|' \
      -e 's|<size>[89]</size>|<size>11</size>|' \
      -e 's|<weight>bold</weight>|<weight>normal</weight>|' \
      -e 's|<animateIconify>yes|<animateIconify>no|' \
      -e 's|<number>4</number>|<number>1</number>|' \
      -e 's|<file>menu.xml</file>|<file>/etc/xdg/t3os/openbox-menu.xml</file>|' \
      -e 's|</keyboard>|<keybind key="W-a"><action name="ShowMenu"><menu>root-menu</menu><position><x>0</x><y>-28</y></position></action></keybind></keyboard>|' \
      -e 's|</applications>|<application name="*t3code*" title="T3 Code*"><maximized>yes</maximized></application></applications>|' \
      /etc/xdg/openbox/rc.xml >/etc/xdg/t3os/openbox-rc.xml
  fi

  local compiler
  compiler=$(command -v glib-compile-schemas || ls /usr/lib/*/glib-2.0/glib-compile-schemas 2>/dev/null | head -1 || true)
  if [[ -n $compiler && -d /usr/share/glib-2.0/schemas ]]; then
    "$compiler" /usr/share/glib-2.0/schemas >/dev/null 2>&1 || true
  fi
  if command -v fc-cache >/dev/null; then
    fc-cache -f /usr/local/share/fonts/t3os >/dev/null 2>&1 || true
  fi
}

case "$ACTION" in
  enable)
    install_files
    install_packages
    configure_desktop
    /usr/bin/python3 /usr/local/lib/t3os/configure_agents.py enable
    ;;
  configure-agents)
    /usr/bin/python3 "$HERE/configure_agents.py" enable
    ;;
  disable)
    if [[ -x /usr/local/lib/t3os/homedroid-bin/systemctl ]]; then
      /usr/local/lib/t3os/homedroid-bin/systemctl --user stop 't3os-space-*.slice' >/dev/null 2>&1 || true
    fi
    rm -f /tmp/t3os-spaces/ctl.sock
    /usr/bin/python3 "$HERE/configure_agents.py" disable
    ;;
  *)
    echo "usage: $0 {enable|disable|configure-agents}" >&2
    exit 2
    ;;
esac
