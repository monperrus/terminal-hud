# terminal-hud

A custom shell command for any terminal emulator that adds a persistent status bar (green on the local host, the remote host's colour while you are ssh'd in) and syncs every terminal tab to a tmux window.

```
┌─────────────────────────────────────────────────────┐
│  $ vim src/main.py                                  │
│  ~                                                  │
│                                                     │
├─────────────────────────────────────────────────────┤
│  hostname | src | vim src/main.py                   │  ← green status bar
└─────────────────────────────────────────────────────┘
```

## Features

- **Status bar** — always-visible bar at the bottom showing hostname, current directory, number of background jobs, and the currently running command while it executes
- **Tab age** — right side of the bar shows how long the tab has been open (e.g. `5m`, `2h`)
- **Tab sync** — each terminal tab maps 1-to-1 to a tmux window; opening a tab creates or restores a window, and `Ctrl-D` intentionally closes it
- **Crash/close recovery** — if the terminal emulator is closed, the tmux-backed tabs remain available and are reclaimed as tabs are reopened
- **Mouse scrolling** — scroll wheel enters tmux copy mode for buffer browsing; full-screen apps (vim, less) keep their own scroll handling
- **Clipboard integration** — mouse selections are automatically copied to the X11 clipboard so Ctrl-V / middle-click paste works outside tmux
- **SSH hostname tracking** — when you `ssh`, `autossh` or `mosh` into a remote server the status bar automatically switches to the remote hostname for the duration of the connection, then reverts on return
- **One colour per host** — green is the local host; while `ssh`/`autossh`/`mosh` runs, the bar takes the remote host's colour: its line in `~/.config/terminal-hud/host-colors` (`pellow colour33`, one `host colour` per line, any tmux colour), else a colour derived from the host name, never green. Give each server's own tmux bar the same colour (`set -g status-style 'bg=colour33 fg=black bold'`) and the colour tells where you are, nested tmux or not
- **One bar with a remote tmux** — when the remote host's tmux titles the terminal `tmux@<host> …` (`set -g set-titles on`, `set -g set-titles-string 'tmux@#h #W'`, as every agent-fleet node does), the tab hides its own bar while that tmux runs, so its bar is the only one; the HUD bar comes back at the next local prompt (detaching the remote tmux without leaving ssh/mosh keeps it hidden until then)
- **OSC 8 hyperlinks** — clickable links from tools like `ls --hyperlink`, `git log`, `grep --hyperlink`, etc. work end-to-end through tmux

## Requirements

- Any terminal emulator that supports a custom shell command (Terminator, GNOME Terminal, Kitty, Alacritty, Konsole, iTerm2, …)
- [tmux](https://github.com/tmux/tmux) ≥ 3.0

## Setup

1. Clone this repo somewhere permanent:

   ```sh
   git clone https://github.com/monperrus/terminal-hud ~/.config/terminal-hud
   ```

2. Configure your terminal emulator to run `terminal-shell` instead of your shell:

   | Terminal | Where to set it |
   |---|---|
   | **Terminator** | Preferences → Profiles → Command → "Run a custom command instead of my shell" |
   | **GNOME Terminal** | Preferences → Profiles → Command → "Run a custom command instead of my shell" |
   | **Kitty** | `shell` in `kitty.conf` — see [Using kitty](#using-kitty) |
   | **Alacritty** | `shell.program` in `alacritty.toml` |
   | **Konsole** | Profile → General → Command |

   Set the command to:
   ```
   /home/<you>/.config/terminal-hud/terminal-shell
   ```

3. Reopen a terminal tab.

## Using kitty

kitty is configured through `~/.config/kitty/kitty.conf` (create it if missing):

```
shell /home/<you>/.config/terminal-hud/terminal-shell
```

Reload kitty config in a running window with `ctrl+shift+f5` (or restart kitty).
Each kitty OS window/tab now gets its own tmux window, exactly like the other
terminals above.

Notes specific to kitty:

- **Launching kitty from inside a terminal-hud tab**: kitty inherits `$TMUX`
  from the parent shell. `terminal-shell` detects this (it compares the tty of
  the exported `$TMUX_PANE` with its own tty) and starts a new tmux client
  anyway instead of degrading to plain bash. No `env -u TMUX` needed.
- **Remote hosts**: kitty sets `TERM=xterm-kitty`, so either install kitty's
  terminfo on the remote side (`kitty +kitten ssh myhost` does this
  automatically) or add `term xterm-256color` to `kitty.conf` — tmux sets the
  pane `TERM` itself, so day-to-day panes are unaffected.
- **Clipboard**: tmux.conf pipes mouse selections, and OSC 52 copies from panes
  (a tmux on a remote host, over ssh or mosh), to `xclip`, so it works in
  Terminator too (VTE ignores OSC 52); on Wayland replace it with `wl-copy` in
  `tmux.conf`.

### Reopening all tmux windows in kitty

Every tab lives in tmux, so the whole set can be reopened in a fresh kitty:

```sh
./kitty-restore                  # one kitty tab per tmux window
./kitty-restore --detached-only  # only windows no terminal currently shows
./kitty-restore --dry-run        # print the generated kitty session file
```

It writes a kitty `--session` file whose tabs each run
`terminal-attach <window-id>`. That script attaches a new grouped session to the
existing window. Tabs keep tmux window order, and the most recently active
window gets focus. If a window is shown in two terminals (e.g. Terminator and
kitty), `Ctrl-D` closes both tabs.

### Switching from Terminator to kitty

```sh
./terminator-to-kitty
```

Closes Terminator (SIGTERM — its tabs just detach, per
[How it works](#how-it-works)) and, once they've detached, runs `kitty-restore
--detached-only` so exactly the tabs that were in Terminator reopen in kitty.

**Tab order**: tmux has no idea what order Terminator's tabs appeared in —
window index just reflects creation-slot reuse, and Terminator itself
reorders tabs behind tmux's back (`new_tab_after_current_tab`, drag
reordering). To carry the real order over, install the `TabOrder` plugin:

```sh
ln -s "$(pwd)/terminator-plugins/tab_order.py" ~/.config/terminator/plugins/tab_order.py
```

then add `TabOrder` to `enabled_plugins` under `[global_config]` in
`~/.config/terminator/config` (comma-separated with whatever's already
there) and restart Terminator. `terminator-to-kitty` signals it (`SIGUSR1`)
to dump the live tab order before closing Terminator; without the plugin it
falls back silently to `kitty-restore`'s tmux-window-index order.

## How it works

`terminal-shell` is what the terminal runs instead of bash. It starts (or joins) a tmux session named `terminal-hud`:

- **First tab** creates the session (tmux window 0).
- **Subsequent tabs** first reclaim any detached grouped session left behind by a closed terminal emulator. If no detached tab is available, they call `tmux new-window -P -d` to get a fresh window, then attach directly to it — so each terminal tab is an independent tmux client focused on its own window.
- **Closing a shell with `Ctrl-D`** fires an `EXIT` trap in bash that closes every tab currently showing that window, keeping tmux in sync even if a tab has switched windows.
- **Closing the terminal emulator** only detaches the tmux clients. The pane shells, running commands, and tab sessions stay alive in tmux; reopening terminal tabs attaches to those detached sessions before creating new ones.

Inside each pane, `bash-init.sh` is sourced as the rcfile. It:

1. Sources `~/.bashrc` so your normal environment is preserved.
2. Adds a `PROMPT_COMMAND` hook that renames the tmux window to `hostname | dir | N jobs` after each command.
3. Adds a `DEBUG` trap that fires before each command runs and updates the window name to show the running command, giving live feedback while long-running programs execute.

`tmux.conf` renders `#{window_name}` in the status bar.

The tmux prefix is `F12` (not the default `Ctrl-b`) so that `Ctrl-b` and other readline/vim/less shortcuts pass through untouched to ssh'd remote sessions. All standard tmux keybindings work normally with the new prefix, e.g. `F12 c` for a new window.
