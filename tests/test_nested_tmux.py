"""A remote tmux nested in a tab replaces the HUD bar instead of stacking on it."""

from __future__ import annotations

import os
import pty
import shlex
import subprocess
import time
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
# What a fleet node's tmux announces (agent-fleet fleet.json tmux_options).
INNER = "tmux -L {inner} -f /dev/null new -s i \; set -g set-titles on \; set -g set-titles-string 'tmux@#h #W'"


def _wait(cond: Callable[[], bool], timeout: float = 8) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return True
        time.sleep(0.1)
    return False


def test_nested_tmux_hides_the_hud_bar_until_the_prompt_returns(tmp_path: Path) -> None:
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    env["TMUX_TMPDIR"] = str(tmp_path)
    inner = f"inner-{os.getpid()}"

    def tmux(*args: str) -> str:
        return subprocess.run(
            ["tmux", *args], check=True, capture_output=True, text=True, env=env
        ).stdout.strip()

    shell = (
        f"HOME={shlex.quote(str(tmp_path))} bash --noprofile "
        f"--rcfile {shlex.quote(str(ROOT / 'bash-init.sh'))} -i"
    )
    tmux("-f", str(ROOT / "tmux.conf"), "new-session", "-d", "-s", "terminal-hud", "sleep 600")
    pid, fd = pty.fork()
    if pid == 0:  # a tab: the status line is only drawn for an attached client
        os.execvpe("tmux", ["tmux", "new-session", "-t", "terminal-hud", "-s", "tab"], env)
    try:
        assert _wait(lambda: "tab" in tmux("list-sessions", "-F", "#{session_name}"))
        pane = tmux("new-window", "-P", "-F", "#{pane_id}", "-t", "tab", shell)
        status = lambda: tmux("display", "-p", "-t", "tab", "#{status}")  # noqa: E731
        assert _wait(lambda: tmux("display", "-p", "-t", pane, "#{window_name}") != "")
        assert status() == "on"

        tmux("send-keys", "-t", pane, INNER.format(inner=inner), "Enter")
        assert _wait(lambda: status() == "off"), "nested tmux left two bars"

        subprocess.run(["tmux", "-L", inner, "kill-server"], env=env, check=False)
        assert _wait(lambda: status() == "on"), "HUD bar not back after the nested tmux"
    finally:
        subprocess.run(["tmux", "-L", inner, "kill-server"], env=env, check=False, capture_output=True)
        subprocess.run(["tmux", "kill-server"], env=env, check=False)
        os.close(fd)
        os.waitpid(pid, 0)


def test_local_full_screen_app_keeps_the_hud_bar(tmp_path: Path) -> None:
    # vim/less use the alternate screen too; only the tmux@ title marks a nested tmux.
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    env["TMUX_TMPDIR"] = str(tmp_path)

    def tmux(*args: str) -> str:
        return subprocess.run(
            ["tmux", *args], check=True, capture_output=True, text=True, env=env
        ).stdout.strip()

    app = "printf '\\033[?1049h\\033]2;vim notes\\a'; sleep 600"
    tmux("-f", str(ROOT / "tmux.conf"), "new-session", "-d", "-s", "terminal-hud", "sleep 600")
    pid, fd = pty.fork()
    if pid == 0:
        os.execvpe("tmux", ["tmux", "new-session", "-t", "terminal-hud", "-s", "tab"], env)
    try:
        assert _wait(lambda: "tab" in tmux("list-sessions", "-F", "#{session_name}"))
        pane = tmux("new-window", "-P", "-F", "#{pane_id}", "-t", "tab", app)
        assert _wait(lambda: tmux("display", "-p", "-t", pane, "#{alternate_on}") == "1")
        time.sleep(4)  # two status-interval ticks
        assert tmux("display", "-p", "-t", "tab", "#{status}") == "on"
    finally:
        subprocess.run(["tmux", "kill-server"], env=env, check=False)
        os.close(fd)
        os.waitpid(pid, 0)
