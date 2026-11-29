"""The HUD bar takes the colour of the host it names: green is the local host only."""

from __future__ import annotations

import os
import shlex
import subprocess
import time
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]


def _wait(cond: Callable[[], bool], timeout: float = 8) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return True
        time.sleep(0.1)
    return False


def _color(home: Path, host: str) -> str:
    cmd = f"source {shlex.quote(str(ROOT / 'bash-init.sh'))}; _terminal_hud_host_color {shlex.quote(host)}"
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE", "XDG_CONFIG_HOME")}
    env["HOME"] = str(home)
    return subprocess.run(["bash", "--norc", "-c", cmd], env=env, capture_output=True, text=True, check=True).stdout.strip()


def test_mapped_host_takes_its_colour_and_domain_is_ignored(tmp_path: Path) -> None:
    conf = tmp_path / ".config" / "terminal-hud"
    conf.mkdir(parents=True)
    (conf / "host-colors").write_text("# fleet\npellow colour33\nrootmab colour167\n")
    assert _color(tmp_path, "pellow") == "colour33"
    assert _color(tmp_path, "pellow.example.org") == "colour33"
    assert _color(tmp_path, "rootmab") == "colour167"


def test_unmapped_host_gets_a_stable_colour_that_is_never_green(tmp_path: Path) -> None:
    hosts = [f"host{i}" for i in range(40)]
    colours = [_color(tmp_path, h) for h in hosts]
    assert colours == [_color(tmp_path, h) for h in hosts]
    assert all(c.startswith("colour") for c in colours)
    assert not {"green", "colour2", "colour10", "colour46"} & set(colours)
    assert len(set(colours)) > 3


def test_bar_follows_the_ssh_host_and_returns_to_green(tmp_path: Path) -> None:
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE", "XDG_CONFIG_HOME")}
    env["TMUX_TMPDIR"] = str(tmp_path)
    conf = tmp_path / ".config" / "terminal-hud"
    conf.mkdir(parents=True)
    (conf / "host-colors").write_text("pellow colour33\n")
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "ssh").write_text(f"#!/bin/sh\ntouch {tmp_path}/in-ssh; sleep 3\n")
    (fake / "ssh").chmod(0o755)
    marker = tmp_path / "in-ssh"

    def tmux(*args: str) -> str:
        return subprocess.run(["tmux", *args], check=True, capture_output=True, text=True, env=env).stdout.strip()

    # the shell's own steps, in order: prompt, the ssh wrapper, prompt again
    script = (
        f"source {shlex.quote(str(ROOT / 'bash-init.sh'))}; _terminal_hud_update_status; "
        "ssh pellow; _terminal_hud_update_status; sleep 600"
    )
    pane = f"HOME={shlex.quote(str(tmp_path))} PATH={shlex.quote(str(fake))}:$PATH bash -c {shlex.quote(script)}"
    tmux("-f", str(ROOT / "tmux.conf"), "new-session", "-d", "-s", "t", pane)
    try:
        style = lambda: tmux("display", "-p", "-t", "t", "#{E:status-style}")  # noqa: E731
        assert _wait(marker.exists)
        assert "bg=colour33" in style(), style()
        assert _wait(lambda: "bg=green" in style()), "bar not green again after ssh"
    finally:
        subprocess.run(["tmux", "kill-server"], env=env, check=False)
