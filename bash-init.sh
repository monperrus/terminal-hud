# Sourced as the --rcfile for bash running inside the tmux pane.
# Sources the user's normal bashrc first, then adds the status-bar hook.

[ -f ~/.bashrc ] && source ~/.bashrc

_TAB_START=$SECONDS

_terminal_hud_age() {
    local s=$(( SECONDS - _TAB_START ))
    if   (( s < 60 ));    then echo "${s}s"
    elif (( s < 3600 ));  then echo "$(( s / 60 ))m"
    elif (( s < 86400 )); then echo "$(( s / 3600 ))h"
    else                       echo "$(( s / 86400 ))d"
    fi
}

_terminal_hud_update_status() {
    [ -z "$TMUX" ] && return
    local jobs_count
    jobs_count=$(jobs 2>/dev/null | wc -l)
    local dir="${PWD##*/}"
    tmux rename-window -t "$TMUX_PANE" \
        " $(hostname -s) | ${dir:-/} | ${jobs_count} job$( [ "$jobs_count" -ne 1 ] && echo s ) " 2>/dev/null
    tmux set-option -w -t "$TMUX_PANE" @tab_age " $(_terminal_hud_age) " \; \
        set-option -wu -t "$TMUX_PANE" @hud_bg 2>/dev/null
}

# Called last in PROMPT_COMMAND so that VTE hooks and other PROMPT_COMMAND
# entries don't get picked up by the DEBUG trap as "the user's command".
_terminal_hud_arm() {
    _TERMINAL_HUD_NEXT_CMD=1
}

_terminal_hud_debug() {
    # _TERMINAL_HUD_NEXT_CMD is set by _terminal_hud_arm (last in PROMPT_COMMAND);
    # the very first DEBUG fire after the prompt is the user's command.
    [ "$_TERMINAL_HUD_NEXT_CMD" != "1" ] && return
    _TERMINAL_HUD_NEXT_CMD=0
    [ -z "$TMUX" ] && return
    local dir="${PWD##*/}"
    # Show only the binary name, not the full argument list.
    local bin="${BASH_COMMAND%% *}"
    bin="${bin##*/}"
    local host pane
    host="$(hostname -s)"
    pane="$TMUX_PANE"
    tmux rename-window -t "$pane" " $host | ${dir:-/} | $bin " 2>/dev/null
}

trap '_terminal_hud_debug' DEBUG
# Prepend status update; append the arm so VTE/other hooks don't get caught.
PROMPT_COMMAND="_terminal_hud_update_status${PROMPT_COMMAND:+; $PROMPT_COMMAND}; _terminal_hud_arm"

# Extract the remote hostname from ssh argument list.
# Skips option flags and their values; returns the [user@]host stripped of user@.
_terminal_hud_ssh_hostname() {
    local skip_next=0
    local arg
    for arg; do
        if (( skip_next )); then
            skip_next=0
            continue
        fi
        case "$arg" in
            # Options that consume the next token as their value
            -[bcDEeFIiJLlmOopQRSwW]) skip_next=1 ;;
            # Options with value concatenated (e.g. -p22): skip, no next token
            -[bcDEeFIiJLlmOopQRSwW]*) ;;
            # Other flags: skip
            -*) ;;
            # First non-flag argument is [user@]host
            *) echo "${arg##*@}"; return ;;
        esac
    done
}

# Show the remote hostname in the status bar (PROMPT_COMMAND restores
# auto-status when the connection returns).
# The tmux colour of a host's bar: its line in
# ${XDG_CONFIG_HOME:-~/.config}/terminal-hud/host-colors ("host colour" per
# line, e.g. "pellow colour33"; agent-fleet's node-tmux.py writes it from
# fleet.json host_colors, the colours the fleet nodes' own tmux bars use), else
# one picked from the host name in a palette without green, which stays the
# local host's.
_terminal_hud_host_color() {
    local host="${1%%.*}" file="${XDG_CONFIG_HOME:-$HOME/.config}/terminal-hud/host-colors" colour sum
    if [ -r "$file" ]; then
        colour=$(awk -v h="$host" '$1 == h && $1 !~ /^#/ { print $2; exit }' "$file")
        [ -n "$colour" ] && { echo "$colour"; return; }
    fi
    local palette=(colour208 colour33 colour135 colour167 colour44 colour178 colour170 colour75)
    sum=$(printf %s "$host" | cksum)
    echo "${palette[${sum%% *} % ${#palette[@]}]}"
}

_terminal_hud_show_remote() {
    local remote_host="$1" dir jobs_count
    [ -n "$remote_host" ] && [ -n "$TMUX" ] || return
    dir="${PWD##*/}"
    jobs_count=$(jobs 2>/dev/null | wc -l)
    tmux rename-window -t "$TMUX_PANE" \
        " $remote_host | ${dir:-/} | ${jobs_count} job$( [ "$jobs_count" -ne 1 ] && echo s ) " 2>/dev/null
    tmux set-option -w -t "$TMUX_PANE" @hud_bg "$(_terminal_hud_host_color "$remote_host")" 2>/dev/null
}

# Extract the remote hostname from autossh arguments: strip autossh's own
# options (-M port, -f, -V), the rest is an ssh argument list.
_terminal_hud_autossh_hostname() {
    while (( $# )); do
        case "$1" in
            -M) shift 2 ;;
            -M*|-f|-V) shift ;;
            *) break ;;
        esac
    done
    _terminal_hud_ssh_hostname "$@"
}

# Extract the remote hostname from mosh arguments: [options] [--] [user@]host.
_terminal_hud_mosh_hostname() {
    local skip_next=0
    local arg
    for arg; do
        if (( skip_next )); then
            skip_next=0
            continue
        fi
        case "$arg" in
            --) skip_next=0 ;;
            # Options that consume the next token as their value
            -p|--port|--ssh|--server|--client|--predict|--family|--bind-server|--experimental-remote-ip|--local-addr) skip_next=1 ;;
            -*) ;;
            *) echo "${arg##*@}"; return ;;
        esac
    done
}

# Wrap ssh-like clients to show the remote hostname for the duration of
# the connection.
ssh() {
    _terminal_hud_show_remote "$(_terminal_hud_ssh_hostname "$@")"
    command ssh "$@"
}

autossh() {
    _terminal_hud_show_remote "$(_terminal_hud_autossh_hostname "$@")"
    command autossh "$@"
}

mosh() {
    _terminal_hud_show_remote "$(_terminal_hud_mosh_hostname "$@")"
    command mosh "$@"
}

# Disconnect every tab currently showing this window when its shell exits.
# A tab can navigate to a different window, and an old window's original
# grouped session may have been removed.  The window's @grouped_session tag
# therefore does not identify the clients that need to be closed.
_terminal_hud_exit() {
    local window session_name session_group session_window
    window=$(tmux display-message -p -t "$TMUX_PANE" '#{window_id}' 2>/dev/null) || return
    while IFS=$'\t' read -r session_name session_group session_window; do
        [ "$session_group" = "terminal-hud" ] || continue
        [ "$session_name" = "terminal-hud" ] && continue
        [ "$session_window" = "$window" ] || continue
        # Disconnect the client before tmux removes the exiting pane.  If
        # tmux switches a surviving client to another window, the terminal
        # tab stays open and can appear to reopen a remote session.
        tmux kill-session -t "$session_name" 2>/dev/null
    done < <(tmux list-sessions -F '#{session_name}	#{session_group}	#{window_id}' 2>/dev/null)
}
trap '_terminal_hud_exit' EXIT
