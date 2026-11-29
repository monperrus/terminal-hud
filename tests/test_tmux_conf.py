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


def test_window_rename_leaves_the_tab_out_of_any_mode(tmp_path: Path) -> None:
    # The shell renames its window at every prompt; a hook command that fails
    # makes tmux show "'...' returned 1" over the pane (view-mode).
    import pty

    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    env["TMUX_TMPDIR"] = str(tmp_path)

    def tmux(*args: str) -> str:
        return subprocess.run(
            ["tmux", *args], check=True, capture_output=True, text=True, env=env
        ).stdout.strip()

    tmux("-f", str(ROOT / "tmux.conf"), "new-session", "-d", "-s", "terminal-hud", "sleep 60")
    tmux("new-session", "-d", "-t", "terminal-hud", "-s", "tab")
    pid, fd = pty.fork()
    if pid == 0:  # view-mode only opens for an attached client
        os.execvpe("tmux", ["tmux", "attach", "-t", "tab"], env)
    try:
        for _ in range(50):
            if tmux("list-clients", "-F", "#{client_session}") == "tab":
                break
            time.sleep(0.1)
        tmux("rename-window", "-t", "tab", "renamed")
        time.sleep(1)
        assert tmux("display", "-p", "-t", "tab", "#{pane_mode}") == ""
    finally:
        subprocess.run(["tmux", "kill-server"], env=env, check=False)
        os.close(fd)
        os.waitpid(pid, 0)
