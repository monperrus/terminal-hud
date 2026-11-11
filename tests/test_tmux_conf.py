"""tmux.conf settings that must hold on a fresh server."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_bell_rings_only_the_tab_showing_the_window(tmp_path: Path) -> None:
    # Grouped sessions share windows: bell-action any would ring every tab.
    env = {k: v for k, v in os.environ.items() if k != "TMUX"}
    env["TMUX_TMPDIR"] = str(tmp_path)

    def tmux(*args: str) -> str:
        return subprocess.run(
            ["tmux", *args], check=True, capture_output=True, text=True, env=env
        ).stdout.strip()

    tmux("-f", str(ROOT / "tmux.conf"), "new-session", "-d", "-s", "t", "sleep 60")
    try:
        assert tmux("show", "-gv", "bell-action") == "current"
    finally:
        tmux("kill-server")
