"""terminal-attach must kill stale detached sessions it reclaims a window from."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_attach_kills_stale_detached_session_for_same_window(tmp_path: Path) -> None:
    # TMUX_TMPDIR isolates the default socket, so plain `tmux` (as used by
    # terminal-attach) and our own control calls agree on one test server.
    # $TMUX (inherited when this test itself runs inside a tmux pane) takes
    # priority over TMUX_TMPDIR, so it must be unset or every call here
    # would target the real, ambient server instead.
    env = {k: v for k, v in os.environ.items() if k != "TMUX"}
    env["TMUX_TMPDIR"] = str(tmp_path)

    def tmux(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["tmux", *args], check=check, capture_output=True, text=True, env=env
        )

    tmux("-f", "/dev/null", "new-session", "-d", "-s", "terminal-hud", "sleep 60")
    try:
        tmux("new-session", "-d", "-t", "terminal-hud", "-s", "terminal-hud-old")
        pane = tmux(
            "new-window", "-P", "-F", "#{pane_id}", "-t", "terminal-hud-old", "sleep 60"
        ).stdout.strip()
        window = tmux("display-message", "-p", "-t", pane, "#{window_id}").stdout.strip()

        # Created with -d: detached from birth, like a tab whose terminal
        # emulator already closed (client gone, session/shell still alive).
        assert tmux("has-session", "-t", "terminal-hud-old", check=False).returncode == 0

        # terminal-attach reclaims the window into a fresh session. Its final
        # step attaches a client to the controlling terminal, which fails
        # here (no tty) — irrelevant to what this test checks.
        subprocess.run(
            [str(ROOT / "terminal-attach"), window],
            check=False,
            env=env,
            stdin=subprocess.DEVNULL,
        )

        # The stale session must be gone, not left around to be reclaimed
        # by a later plain new tab.
        assert tmux("has-session", "-t", "terminal-hud-old", check=False).returncode != 0
        assert tmux("has-session", "-t", "terminal-hud").returncode == 0
    finally:
        tmux("kill-server", check=False)
