"""A new tab must not reclaim a detached session whose window is already
shown by another, live client — that's a stale duplicate, not a crashed tab
waiting to be recovered, and must be killed instead of handed out again.
"""

from __future__ import annotations

import os
import pty
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_new_tab_skips_and_kills_stale_duplicate_of_live_window(tmp_path: Path) -> None:
    env = {k: v for k, v in os.environ.items() if k != "TMUX"}
    env["TMUX_TMPDIR"] = str(tmp_path)
    env["HOME"] = str(tmp_path)

    def tmux(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["tmux", *args], check=check, capture_output=True, text=True, env=env
        )

    tmux("-f", "/dev/null", "new-session", "-d", "-s", "terminal-hud", "sleep 300")
    master_fd = None
    live_client: subprocess.Popen[bytes] | None = None
    try:
        # A window that is genuinely live: a real second tmux client attached
        # to it (a real pty is needed for tmux to accept the attach).
        live_session = tmux(
            "new-session", "-d", "-t", "terminal-hud", "-P", "-F", "#{session_name}"
        ).stdout.strip()
        pane = tmux(
            "new-window", "-P", "-F", "#{pane_id}", "-t", live_session, "sleep 300"
        ).stdout.strip()
        window = tmux("display-message", "-p", "-t", pane, "#{window_id}").stdout.strip()

        master_fd, slave_fd = pty.openpty()
        live_client = subprocess.Popen(
            ["tmux", "attach", "-t", live_session],
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            env=env,
            start_new_session=True,
        )
        os.close(slave_fd)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if (
                tmux(
                    "display-message", "-p", "-t", live_session, "#{session_attached}"
                ).stdout.strip()
                == "1"
            ):
                break
            time.sleep(0.05)
        assert (
            tmux(
                "display-message", "-p", "-t", live_session, "#{session_attached}"
            ).stdout.strip()
            == "1"
        )

        # A stale duplicate: a DETACHED session still pointing at that same
        # window, as terminal-attach or a crashed terminal would leave behind.
        stale_session = tmux(
            "new-session", "-d", "-t", "terminal-hud", "-P", "-F", "#{session_name}"
        ).stdout.strip()
        tmux("select-window", "-t", f"{stale_session}:{window}")
        assert (
            tmux("display-message", "-p", "-t", stale_session, "#{window_id}").stdout.strip()
            == window
        )

        before = set(
            tmux("list-windows", "-t", "terminal-hud", "-F", "#{window_id}").stdout.split()
        )

        subprocess.run(
            [str(ROOT / "terminal-shell")],
            check=False,
            env=env,
            stdin=subprocess.DEVNULL,
            cwd=tmp_path,
        )

        # The stale duplicate must be gone, not left around to be offered to
        # the next new tab too.
        assert tmux("has-session", "-t", stale_session, check=False).returncode != 0

        # A genuinely new window must have been created instead of reclaiming
        # the already-live one.
        after = set(
            tmux("list-windows", "-t", "terminal-hud", "-F", "#{window_id}").stdout.split()
        )
        assert len(after - before) == 1
    finally:
        if live_client is not None:
            live_client.terminate()
            live_client.wait(timeout=5)
        if master_fd is not None:
            os.close(master_fd)
        tmux("kill-server", check=False)
