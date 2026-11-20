"""tmux.conf settings that must hold on a fresh server."""

from __future__ import annotations

import os
import subprocess
import time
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


def test_osc52_from_a_pane_reaches_the_x11_clipboard(tmp_path: Path) -> None:
    # Terminator (VTE) drops OSC 52: tmux itself must pipe the pane's copy to xclip.
    env = {k: v for k, v in os.environ.items() if k != "TMUX"}
    env["TMUX_TMPDIR"] = str(tmp_path)
    fake = tmp_path / "bin"
    fake.mkdir()
    sink = tmp_path / "clip.txt"
    xclip = fake / "xclip"
    xclip.write_text(f"#!/bin/sh\ncat > {sink}\n")
    xclip.chmod(0o755)
    env["PATH"] = f"{fake}:{env['PATH']}"

    def tmux(*args: str) -> str:
        return subprocess.run(
            ["tmux", *args], check=True, capture_output=True, text=True, env=env
        ).stdout.strip()

    osc = r"printf '\033]52;c;%s\a' $(printf REMOTECOPY | base64); sleep 5"
    tmux("-f", str(ROOT / "tmux.conf"), "new-session", "-d", "-s", "t", osc)
    try:
        for _ in range(50):
            if sink.exists() and sink.read_text():
                break
            time.sleep(0.1)
        assert sink.read_text() == "REMOTECOPY"
    finally:
        tmux("kill-server")
