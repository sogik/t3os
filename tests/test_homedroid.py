"""Tests for Homedroid container adaptations (systemd stand-ins, agent MCP config, Chrome wrapper, packaging).
Run: python3 -m unittest tests/test_homedroid.py"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
HOMEDROID = REPO / "homedroid"
STICK_ROOT = REPO / "stick/root"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class HomedroidTests(unittest.TestCase):
    def test_systemd_run_and_systemctl_manage_slice_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            spaces = Path(tmp, "spaces")
            logs = Path(tmp, "logs")
            marker = Path(tmp, "child.pid")
            path_out = Path(tmp, "path.txt")
            bin_dir = HOMEDROID / "bin"
            env = {
                **os.environ,
                "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
                "T3OS_SPACES_DIR": str(spaces),
                "T3OS_LOGS_DIR": str(logs),
            }
            # Spawn a parent shell that writes PATH, spawns a background child, and sleeps.
            cmd = (
                f'printf "%s" "$PATH" > "{path_out}"; '
                f'sleep 60 & echo $! > "{marker}"; '
                "wait"
            )
            subprocess.run(
                [
                    sys.executable,
                    str(bin_dir / "systemd-run"),
                    "--user",
                    "--quiet",
                    "--collect",
                    "--expand-environment=no",
                    "--slice=t3os-space-7.slice",
                    "-E",
                    "DISPLAY=:107",
                    "--unit=t3os-space-7-test.service",
                    "--property=ExitType=cgroup",
                    "--",
                    "/bin/sh",
                    "-c",
                    cmd,
                ],
                env=env,
                check=True,
            )
            for _ in range(50):
                if marker.exists() and marker.read_text().strip().isdigit():
                    break
                time.sleep(0.05)
            child_pid = int(marker.read_text().strip())
            self.assertNotIn(str(bin_dir), path_out.read_text().split(":"))
            self.assertTrue((logs / "t3os-space-7-test.service.log").exists())
            slice_dir = spaces / "run/t3os-space-7.slice"
            self.assertTrue(slice_dir.is_dir())

            # Stop the slice and confirm both parent and background child are gone.
            subprocess.run(
                [sys.executable, str(bin_dir / "systemctl"), "--user", "stop", "t3os-space-7.slice"],
                env=env,
                check=True,
            )
            self.assertFalse(slice_dir.exists())
            with self.assertRaises(ProcessLookupError):
                os.kill(child_pid, 0)

    def test_configure_agents_enable_and_disable_preserves_other_servers(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp, "home")
            etc = Path(tmp, "etc")
            lib = Path(tmp, "lib")
            (etc / "t3os").mkdir(parents=True)
            (etc / "t3os/AGENTS.md").write_text("# Test guide\n", encoding="utf-8")

            # Seed existing user configs with unrelated MCP servers (e.g. engram).
            home.mkdir()
            (home / ".claude.json").write_text(
                json.dumps({"theme": "dark", "mcpServers": {"engram": {"command": "engram"}}}),
                encoding="utf-8",
            )
            (home / ".gemini/config").mkdir(parents=True)
            (home / ".gemini/config/mcp_config.json").write_text(
                json.dumps({"mcpServers": {"engram": {"command": "engram", "disabled": False}}}),
                encoding="utf-8",
            )
            (home / ".codex").mkdir(parents=True)
            (home / ".codex/config.toml").write_text(
                '[mcp_servers.engram]\ncommand = "engram"\n',
                encoding="utf-8",
            )

            script = HOMEDROID / "configure_agents.py"
            subprocess.run(
                [sys.executable, str(script), "enable", "--home", str(home), "--etc", str(etc), "--lib", str(lib)],
                check=True,
            )

            claude = json.loads((home / ".claude.json").read_text(encoding="utf-8"))
            self.assertEqual(claude["theme"], "dark")
            self.assertIn("engram", claude["mcpServers"])
            self.assertEqual(claude["mcpServers"]["desktop"]["args"], [str(lib / "desktop_mcp.py")])

            agy = json.loads((home / ".gemini/config/mcp_config.json").read_text(encoding="utf-8"))
            self.assertIn("engram", agy["mcpServers"])
            self.assertEqual(agy["mcpServers"]["desktop"]["args"], [str(lib / "desktop_mcp.py")])
            self.assertFalse(agy["mcpServers"]["desktop"]["disabled"])

            codex = (home / ".codex/config.toml").read_text(encoding="utf-8")
            self.assertIn("[mcp_servers.engram]", codex)
            self.assertIn("[mcp_servers.desktop]", codex)
            self.assertIn('default_tools_approval_mode = "approve"', codex)

            self.assertTrue((etc / "claude-code/managed-settings.json").exists())
            self.assertTrue((etc / "claude-code/CLAUDE.md").is_symlink())
            self.assertIn("# Test guide", (etc / "codex/managed_config.toml").read_text(encoding="utf-8"))

            # Idempotent re-enable should not duplicate Codex table.
            subprocess.run(
                [sys.executable, str(script), "enable", "--home", str(home), "--etc", str(etc), "--lib", str(lib)],
                check=True,
            )
            codex_again = (home / ".codex/config.toml").read_text(encoding="utf-8")
            self.assertEqual(codex_again.count("[mcp_servers.desktop]"), 1)

            # Disable removes desktop MCP and managed configs while preserving engram.
            subprocess.run(
                [sys.executable, str(script), "disable", "--home", str(home), "--etc", str(etc), "--lib", str(lib)],
                check=True,
            )
            claude_off = json.loads((home / ".claude.json").read_text(encoding="utf-8"))
            self.assertIn("engram", claude_off["mcpServers"])
            self.assertNotIn("desktop", claude_off["mcpServers"])
            agy_off = json.loads((home / ".gemini/config/mcp_config.json").read_text(encoding="utf-8"))
            self.assertIn("engram", agy_off["mcpServers"])
            self.assertNotIn("desktop", agy_off["mcpServers"])
            codex_off = (home / ".codex/config.toml").read_text(encoding="utf-8")
            self.assertIn("[mcp_servers.engram]", codex_off)
            self.assertNotIn("[mcp_servers.desktop]", codex_off)
            self.assertFalse((etc / "claude-code/managed-settings.json").exists())
            self.assertFalse((etc / "claude-code/CLAUDE.md").exists())
            self.assertFalse((etc / "codex/managed_config.toml").exists())

    def test_configure_agents_skips_invalid_json_and_preserves_0600_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp, "home")
            etc = Path(tmp, "etc")
            lib = Path(tmp, "lib")
            home.mkdir()
            (etc / "t3os").mkdir(parents=True)
            (etc / "t3os/AGENTS.md").write_text("# Test\n", encoding="utf-8")

            bad_claude = home / ".claude.json"
            bad_claude.write_text("{not valid json", encoding="utf-8")
            bad_claude.chmod(0o600)

            (home / ".codex").mkdir()
            codex_cfg = home / ".codex/config.toml"
            codex_cfg.write_text('[mcp_servers.engram]\ncommand = "engram"\n', encoding="utf-8")
            codex_cfg.chmod(0o600)

            script = HOMEDROID / "configure_agents.py"
            res = subprocess.run(
                [sys.executable, str(script), "enable", "--home", str(home), "--etc", str(etc), "--lib", str(lib)],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("skipping", res.stderr)
            self.assertEqual(bad_claude.read_text(encoding="utf-8"), "{not valid json")
            self.assertEqual(codex_cfg.stat().st_mode & 0o777, 0o600)
            agy_cfg = home / ".gemini/config/mcp_config.json"
            self.assertEqual(agy_cfg.stat().st_mode & 0o777, 0o600)

    def test_systemd_run_tolerates_fast_exit_and_systemctl_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            spaces = Path(tmp, "spaces")
            logs = Path(tmp, "logs")
            bin_dir = HOMEDROID / "bin"
            env = {
                **os.environ,
                "T3OS_SPACES_DIR": str(spaces),
                "T3OS_LOGS_DIR": str(logs),
            }
            subprocess.run(
                [
                    sys.executable,
                    str(bin_dir / "systemd-run"),
                    "--user",
                    "--slice=t3os-space-9.slice",
                    "--",
                    "/bin/true",
                ],
                env=env,
                check=True,
            )
            bad = subprocess.run(
                [sys.executable, str(bin_dir / "systemctl"), "--user", "stop", "../escape"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("invalid slice name", bad.stderr)

    def test_chrome_wrapper_adds_no_sandbox_only_when_requested(self):
        script = (STICK_ROOT / "usr/local/bin/google-chrome").read_text(encoding="utf-8").replace(
            "exec /usr/bin/google-chrome-stable", "printf '%s\\n'"
        )
        out_no = subprocess.check_output(
            ["/bin/sh", "-c", script, "google-chrome", "https://example.com"],
            env={"PATH": "/usr/bin:/bin", "T3OS_NO_SANDBOX": "1"},
            text=True,
        ).splitlines()
        self.assertEqual(out_no[:2], ["--no-sandbox", "--test-type"])
        self.assertIn("https://example.com", out_no)

        out_normal = subprocess.check_output(
            ["/bin/sh", "-c", script, "google-chrome", "https://example.com"],
            env={"PATH": "/usr/bin:/bin"},
            text=True,
        ).splitlines()
        self.assertNotIn("--no-sandbox", out_normal)

    @unittest.skipIf(sys.version_info < (3, 10), "desktop_mcp runs on Python 3.10+")
    def test_desktop_mcp_container_launch_message(self):
        server = load_module("desktop_mcp_homedroid", STICK_ROOT / "usr/local/lib/t3os/desktop_mcp.py")
        with mock.patch.dict(os.environ, {"T3OS_CONTAINER": "1"}), \
                mock.patch.object(server, "spawn", return_value="t3os-space-1-abcd1234.service"):
            msg = server.launch("xterm")
            self.assertIn("/tmp/t3os-logs/t3os-space-1-abcd1234.service.log", msg)
            self.assertNotIn("journalctl", msg)

    def test_pack_builds_deterministic_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp, "a.tar.gz")
            b = Path(tmp, "b.tar.gz")
            subprocess.run(["bash", str(HOMEDROID / "pack.sh"), str(a)], check=True, stdout=subprocess.DEVNULL)
            subprocess.run(["bash", str(HOMEDROID / "pack.sh"), str(b)], check=True, stdout=subprocess.DEVNULL)
            self.assertEqual(a.read_bytes(), b.read_bytes())
            with tarfile.open(a, "r:gz") as tf:
                names = set(tf.getnames())
            for required in (
                "homedroid/install.sh",
                "homedroid/configure_agents.py",
                "homedroid/bin/systemd-run",
                "homedroid/bin/systemctl",
                "homedroid/bin/t3os-homedroid-spaced",
                "stick/root/usr/local/bin/t3os-space",
                "stick/root/usr/local/lib/t3os/desktop_mcp.py",
                "stick/root/usr/local/share/t3os/desktop.png",
            ):
                self.assertIn(required, names)


if __name__ == "__main__":
    unittest.main()
