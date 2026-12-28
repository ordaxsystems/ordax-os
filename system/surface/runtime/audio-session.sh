#!/bin/sh
set -u

audio_session_dir=/run/ordax-surface/audio
if [ "$#" -ge 2 ] && [ "$1" = "--runtime-dir" ]; then
    audio_session_dir=$2
    case "$audio_session_dir" in
        /run/ordax-surface/audio|/run/ordax-media-probe) ;;
        *)
            echo "ordax-audio-session: unsupported runtime directory" >&2
            exit 64
            ;;
    esac
    shift 2
fi

if [ "$#" -lt 2 ] || [ "$1" != "--" ]; then
    echo "ordax-audio-session: expected -- followed by the graphical session command" >&2
    exit 64
fi
shift

run_graphical_without_audio() {
    unset PULSE_SERVER PULSE_RUNTIME_PATH PIPEWIRE_RUNTIME_DIR
    exec "$@"
}

if [ "${ORDAX_MEDIA_SESSION_BUS:-}" != "ready" ]; then
    # Do not bind a host Pulse/D-Bus service into the replaceable chroot.
    unset DBUS_SESSION_BUS_ADDRESS PULSE_SERVER PULSE_RUNTIME_PATH PIPEWIRE_RUNTIME_DIR
fi

# Older verified runtimes remain bootable while they are refreshed. Until the
# one session bus and all PipeWire owners are available, keep native playback's
# normal GStreamer/ALSA fallback and do not block the graphical session.
if [ "${ORDAX_MEDIA_SESSION_BUS:-}" != "ready" ] \
   && [ -x /usr/bin/dbus-run-session ] \
   && [ -x /usr/bin/pipewire ] \
   && [ -x /usr/bin/wireplumber ] \
   && [ -x /usr/bin/pipewire-pulse ] \
   && /usr/bin/dbus-run-session -- /bin/busybox true >/dev/null 2>&1; then
    export ORDAX_MEDIA_SESSION_BUS=ready
    exec /usr/bin/dbus-run-session -- /bin/busybox sh "$0" --runtime-dir "$audio_session_dir" -- "$@"
fi

if [ "${ORDAX_MEDIA_SESSION_BUS:-}" != "ready" ] \
   || [ ! -x /usr/bin/pipewire ] \
   || [ ! -x /usr/bin/wireplumber ] \
   || [ ! -x /usr/bin/pipewire-pulse ]; then
    run_graphical_without_audio "$@"
fi

umask 077
XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/ordax-surface}
export XDG_RUNTIME_DIR
mkdir -p "$XDG_RUNTIME_DIR" || run_graphical_without_audio "$@"
export PIPEWIRE_RUNTIME_DIR=$audio_session_dir
mkdir -p "$PIPEWIRE_RUNTIME_DIR" || run_graphical_without_audio "$@"
chmod 700 "$PIPEWIRE_RUNTIME_DIR" || run_graphical_without_audio "$@"
export PULSE_RUNTIME_PATH=$PIPEWIRE_RUNTIME_DIR/pulse
export PULSE_SERVER=unix:$PULSE_RUNTIME_PATH/native
mkdir -p "$PULSE_RUNTIME_PATH" || run_graphical_without_audio "$@"
chmod 700 "$PULSE_RUNTIME_PATH" || run_graphical_without_audio "$@"
audio_log=$PIPEWIRE_RUNTIME_DIR/audio-session.log
# The launcher exports HOME=/root inside the read-only runtime chroot, so
# WirePlumber state (default sink, per-device volume/mute) and PipeWire
# config under ~/.local/state + ~/.config never persist across boots.
# Point only the audio daemons at the bound persistent user home; the
# graphical session keeps its own environment. Failure degrades to the
# previous ephemeral behaviour instead of blocking sound.
audio_state_home=/var/lib/ordax-user/audio-state
if mkdir -p "$audio_state_home/state" "$audio_state_home/config" 2>/dev/null \
   && chmod 700 "$audio_state_home" "$audio_state_home/state" "$audio_state_home/config" 2>/dev/null; then
    audio_daemon_env="XDG_STATE_HOME=$audio_state_home/state XDG_CONFIG_HOME=$audio_state_home/config"
    # One remembered volume for every video is wrong here: WebKit reads it back
    # as the page's own volume, the page stores it, and each new video starts
    # lower until it is silent (-40 dB on the LOG-A143). The output's volume,
    # the one the taskbar controls, is still remembered.
    { mkdir -p "$audio_state_home/config/wireplumber/wireplumber.conf.d" &&
      printf 'wireplumber.settings = {\n  node.stream.restore-props = false\n}\n' \
          >"$audio_state_home/config/wireplumber/wireplumber.conf.d/50-ordax-streams.conf"; } 2>/dev/null ||
        echo "ordax-audio-session: per-video volume memory could not be disabled" >>"$audio_log"
else
    audio_daemon_env=
    echo "ordax-audio-session: persistent audio state unavailable; volume/default will not survive reboot" >>"$audio_log"
fi
# PipeWire creates pipewire-0 under PIPEWIRE_RUNTIME_DIR (not the Wayland
# XDG_RUNTIME_DIR). Remove stale sockets from a crashed previous session in
# this owned 0700 directory so readiness cannot pass on a dead daemon.
rm -f "$PIPEWIRE_RUNTIME_DIR/pipewire-0" "$PIPEWIRE_RUNTIME_DIR/pipewire-0.lock" \
      "$PULSE_RUNTIME_PATH/native"

pipewire_pid=
wireplumber_pid=
pulse_pid=
surface_pid=

stop_owned_process() {
    pid=${1:-}
    case "$pid" in
        ''|*[!0-9]*) return 0 ;;
    esac
    [ "$pid" -gt 1 ] 2>/dev/null || return 0
    kill -TERM "$pid" >/dev/null 2>&1 || true
    remaining=2
    while kill -0 "$pid" >/dev/null 2>&1 && [ "$remaining" -gt 0 ]; do
        /bin/busybox sleep 1
        remaining=$((remaining - 1))
    done
    if kill -0 "$pid" >/dev/null 2>&1; then
        kill -KILL "$pid" >/dev/null 2>&1 || true
    fi
    wait "$pid" 2>/dev/null || true
}

cleanup_audio_session() {
    stop_owned_process "$surface_pid"
    stop_owned_process "$pulse_pid"
    stop_owned_process "$wireplumber_pid"
    stop_owned_process "$pipewire_pid"
}

trap cleanup_audio_session EXIT
trap 'exit 143' HUP INT TERM

# Daemons are launched through these helpers so initial start and bounded
# in-session restart share exactly one environment and log destination.
# $audio_daemon_env is intentionally unquoted: it is either empty or two
# fixed KEY=value words built above from a constant path.
start_pipewire() {
    rm -f "$PIPEWIRE_RUNTIME_DIR/pipewire-0" "$PIPEWIRE_RUNTIME_DIR/pipewire-0.lock"
    # shellcheck disable=SC2086
    env $audio_daemon_env /usr/bin/pipewire >>"$audio_log" 2>&1 &
    pipewire_pid=$!
}
start_wireplumber() {
    # shellcheck disable=SC2086
    env $audio_daemon_env /usr/bin/wireplumber >>"$audio_log" 2>&1 &
    wireplumber_pid=$!
}
start_pulse() {
    rm -f "$PULSE_RUNTIME_PATH/native"
    # shellcheck disable=SC2086
    env $audio_daemon_env /usr/bin/pipewire-pulse >>"$audio_log" 2>&1 &
    pulse_pid=$!
}
pipewire_restarts=0
wireplumber_restarts=0
pulse_restarts=0
audio_restart_limit=5

start_pipewire
pipewire_ready=0
attempt=0
# The desktop waits here: tenths, not whole seconds, up to the same 5 s.
while [ "$attempt" -lt 50 ]; do
    [ -S "$PIPEWIRE_RUNTIME_DIR/pipewire-0" ] && { pipewire_ready=1; break; }
    kill -0 "$pipewire_pid" >/dev/null 2>&1 || break
    /bin/busybox sleep 0.1
    attempt=$((attempt + 1))
done
if [ "$pipewire_ready" -ne 1 ]; then
    echo "ordax-audio-session: PipeWire did not become ready; continuing without session routing" >>"$audio_log"
    cleanup_audio_session
    trap - EXIT HUP INT TERM
    unset PULSE_SERVER PULSE_RUNTIME_PATH PIPEWIRE_RUNTIME_DIR
    exec "$@"
fi

start_wireplumber
start_pulse

pulse_ready=0
attempt=0
while [ "$attempt" -lt 8 ]; do
    # Until the socket exists there is nobody to ask: look every tenth, up to
    # one second, before spending an attempt.
    tenth=0
    while [ ! -S "$PULSE_RUNTIME_PATH/native" ] && [ "$tenth" -lt 10 ]; do
        /bin/busybox sleep 0.1
        tenth=$((tenth + 1))
    done
    # The daemon's own socket is the proof when this runtime cannot ask it:
    # the lean image had no pactl, and its BusyBox has no timeout applet, which
    # failed every attempt and silenced the desktop once pactl arrived.
    if [ -x /usr/bin/pactl ] && /bin/busybox timeout 1 /bin/busybox true >/dev/null 2>&1; then
        /bin/busybox timeout -k 1 1 /usr/bin/pactl info >/dev/null 2>&1
    else
        [ -S "$PULSE_RUNTIME_PATH/native" ]
    fi
    if [ "$?" -eq 0 ]; then
        pulse_ready=1
        break
    fi
    kill -0 "$wireplumber_pid" >/dev/null 2>&1 || break
    kill -0 "$pulse_pid" >/dev/null 2>&1 || break
    [ "$tenth" -ge 10 ] || /bin/busybox sleep 1
    attempt=$((attempt + 1))
done
if [ "$pulse_ready" -ne 1 ]; then
    echo "ordax-audio-session: Pulse-compatible control socket did not become ready; continuing without session routing" >>"$audio_log"
    cleanup_audio_session
    trap - EXIT HUP INT TERM
    unset PULSE_SERVER PULSE_RUNTIME_PATH PIPEWIRE_RUNTIME_DIR
    exec "$@"
fi

"$@" &
surface_pid=$!
# Supervise the audio daemons for the whole graphical session. Before this
# loop the script waited only on the Surface: a PipeWire/WirePlumber/
# pipewire-pulse crash left PULSE_SERVER pointing at a dead socket and
# sound stayed unavailable until reboot. Restart is bounded per daemon
# (crash-looping hardware must not spin) and never kills the Surface.
while kill -0 "$surface_pid" >/dev/null 2>&1; do
    if ! kill -0 "$pipewire_pid" >/dev/null 2>&1; then
        wait "$pipewire_pid" 2>/dev/null || true
        if [ "$pipewire_restarts" -lt "$audio_restart_limit" ]; then
            pipewire_restarts=$((pipewire_restarts + 1))
            echo "ordax-audio-session: PipeWire exited; restarting ($pipewire_restarts/$audio_restart_limit) with its dependents" >>"$audio_log"
            # WirePlumber and pipewire-pulse lose their core with PipeWire;
            # restart the trio in dependency order on the same sockets so
            # the already-exported PULSE_SERVER becomes valid again.
            stop_owned_process "$pulse_pid"
            stop_owned_process "$wireplumber_pid"
            start_pipewire
            /bin/busybox sleep 1
            start_wireplumber
            start_pulse
        else
            echo "ordax-audio-session: PipeWire restart limit reached; continuing without session routing" >>"$audio_log"
            pipewire_pid=0
        fi
    elif ! kill -0 "$wireplumber_pid" >/dev/null 2>&1; then
        wait "$wireplumber_pid" 2>/dev/null || true
        if [ "$wireplumber_restarts" -lt "$audio_restart_limit" ]; then
            wireplumber_restarts=$((wireplumber_restarts + 1))
            echo "ordax-audio-session: WirePlumber exited; restarting ($wireplumber_restarts/$audio_restart_limit)" >>"$audio_log"
            start_wireplumber
        else
            echo "ordax-audio-session: WirePlumber restart limit reached; routing stays unmanaged" >>"$audio_log"
            wireplumber_pid=0
        fi
    elif ! kill -0 "$pulse_pid" >/dev/null 2>&1; then
        wait "$pulse_pid" 2>/dev/null || true
        if [ "$pulse_restarts" -lt "$audio_restart_limit" ]; then
            pulse_restarts=$((pulse_restarts + 1))
            echo "ordax-audio-session: pipewire-pulse exited; restarting ($pulse_restarts/$audio_restart_limit)" >>"$audio_log"
            start_pulse
        else
            echo "ordax-audio-session: pipewire-pulse restart limit reached; Pulse control unavailable" >>"$audio_log"
            pulse_pid=0
        fi
    fi
    /bin/busybox sleep 1
done
session_status=0
wait "$surface_pid" || session_status=$?
surface_pid=
exit "$session_status"
