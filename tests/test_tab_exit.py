"""Exercise tab cleanup against an isolated tmux server."""

from __future__ import annotations

import shlex
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_exiting_shell_closes_current_tab_with_stale_window_tag(tmp_path: Path) -> None:
    socket = tmp_path / "tmux.sock"

    def tmux(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["tmux", "-S", str(socket), *args],
            check=check,
            capture_output=True,
            text=True,
        )

    tmux("-f", "/dev/null", "new-session", "-d", "-s", "terminal-hud", "sleep 60")
    try:
        tmux("new-session", "-d", "-t", "terminal-hud", "-s", "terminal-hud-tab")
        command = (
            f"HOME={shlex.quote(str(tmp_path))} bash --noprofile "
            f"--rcfile {shlex.quote(str(ROOT / 'bash-init.sh'))} -i"
        )
        pane = tmux(
            "new-window", "-P", "-F", "#{pane_id}", "-t", "terminal-hud-tab", command
        ).stdout.strip()
        window = tmux("display-message", "-p", "-t", pane, "#{window_id}").stdout.strip()
        tmux("new-session", "-d", "-t", "terminal-hud", "-s", "terminal-hud-other")
        tmux("select-window", "-t", f"terminal-hud-other:{window}")

        # This reproduces an orphaned window whose original tab session was
        # removed while another tab is now displaying the window.
        tmux("set-option", "-w", "-t", pane, "@grouped_session", "terminal-hud-stale")
        tmux("send-keys", "-t", pane, "exit", "Enter")

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if all(
                tmux("has-session", "-t", session, check=False).returncode != 0
                for session in ("terminal-hud-tab", "terminal-hud-other")
            ):
                break
            time.sleep(0.05)

        assert tmux("has-session", "-t", "terminal-hud-tab", check=False).returncode != 0
        assert tmux("has-session", "-t", "terminal-hud-other", check=False).returncode != 0
        assert tmux("has-session", "-t", "terminal-hud").returncode == 0
    finally:
        tmux("kill-server", check=False)
