# Terminator plugin: dump the live tab order for terminal-hud's
# terminator-to-kitty, in the actual left-to-right order tabs are shown in.
#
# tmux has no concept of this order: window index reflects creation slot
# reuse, not visual position, and Terminator's "insert new tab after the
# current one" plus manual drag-reordering both change the visual order
# without tmux ever finding out. Terminator's live GtkNotebook page order
# is the only place the true order exists.
#
# Not a menu/URL capability plugin — this only needs to run once at import
# time to install a signal handler. On SIGUSR1 it writes each open window's
# tabs, in Notebook page order, as one terminal PID per line (blank line
# between windows). terminal-shell execs `tmux attach`, so a terminal's pid
# is exactly the tmux client pid, letting the caller map pid -> window via
# `tmux list-clients`.
#
# Install: symlink into ~/.config/terminator/plugins/, then add "TabOrder"
# to enabled_plugins in ~/.config/terminator/config and restart Terminator.

import os
import signal

from gi.repository import GLib
from terminatorlib.factory import Factory
from terminatorlib.plugin import Plugin
from terminatorlib.terminator import Terminator
from terminatorlib.util import enumerate_descendants

AVAILABLE = ['TabOrder']

DUMP_FILE = os.path.expanduser('~/.cache/terminal-hud/tab-order')


class TabOrder(Plugin):
    capabilities = []

    def __init__(self):
        Plugin.__init__(self)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, self.dump)

    def _tab_pid(self, maker, tab_child):
        """First terminal's pid beneath a notebook page (splits included)."""
        if maker.isinstance(tab_child, 'Terminal'):
            terminals = [tab_child]
        else:
            _containers, terminals = enumerate_descendants(tab_child)
        return terminals[0].pid if terminals else None

    def dump(self):
        maker = Factory()
        os.makedirs(os.path.dirname(DUMP_FILE), exist_ok=True)
        tmp_file = DUMP_FILE + '.tmp'
        with open(tmp_file, 'w') as f:
            for window in Terminator().get_windows():
                root = window.get_children()[0]
                if window.is_child_notebook():
                    tabs = root.get_children()
                else:
                    tabs = [root]
                for tab_child in tabs:
                    pid = self._tab_pid(maker, tab_child)
                    if pid is not None:
                        f.write('%d\n' % pid)
                f.write('\n')
        os.replace(tmp_file, DUMP_FILE)
        return True  # keep the signal handler installed for next time
