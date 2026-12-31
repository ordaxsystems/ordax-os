#!/bin/bash
# No screen: two guests take turns in the area. One picture per step; turns.py judges them.
# turns.sh DIR_WITH_CAGE_AND_WLROOTS PICTURES_DIR
set -euo pipefail
D=$(realpath "$1"); W=$(mktemp -d); mkdir -p "$2"; PICTURES=$(realpath "$2")
export XDG_RUNTIME_DIR=$W WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 LD_LIBRARY_PATH=$D
export ORDAX_AREA_APP_ID=green,red ORDAX_AREA_FILE=$W/area LC_ALL=C.UTF-8
cat >"$W/clients" <<'C'
#!/bin/sh
window() { foot -a "$1" -o colors-dark.background="$2" -o csd.preferred=none sleep 600; }
window desktop 0000ff &
sleep 2; window green 00ff00 &
sleep 2; window red ff0000 &
wait
C
chmod +x "$W/clients"
"$D/cage" -- "$W/clients" 2>"$W/log" & PID=$!
trap 'kill $PID 2>/dev/null || true; tail -40 "$W/log"' EXIT
put() { printf '%s\n' "$1" >"$W/area.new"; mv "$W/area.new" "$W/area"; }
see() { sleep 1; WAYLAND_DISPLAY=wayland-0 grim "$PICTURES/$1.png"; }
sleep 7; see nobody
put "100 0 900 600"; see green-by-default
put "100 0 900 600 red"; see red
put "100 0 800 500 red"; see red-smaller
put "100 0 900 600 green"; see green
put "100 0 900 600 other"; see nobody-listed
put "100 0 900 600 red"; rm "$W/area"; see nobody-again
kill -0 $PID
