#!/bin/bash
# No screen: the guest window follows the area, hides without one and the
# desktop keeps the rest. smoke/area.sh DIR_WITH_CAGE_AND_WLROOTS
set -euo pipefail
D=$(realpath "$1"); W=$(mktemp -d); HERE=$(cd "$(dirname "$0")" && pwd)
export XDG_RUNTIME_DIR=$W WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 LD_LIBRARY_PATH=$D
export ORDAX_AREA_APP_ID=guest ORDAX_AREA_FILE=$W/area LC_ALL=C.UTF-8
cat >"$W/clients" <<'C'
#!/bin/sh
foot -a desktop -o colors-dark.background=0000ff -o csd.preferred=none sleep 600 &
sleep 2
exec foot -a guest -o colors-dark.background=00ff00 -o csd.preferred=none sleep 600
C
chmod +x "$W/clients"
"$D/cage" -- "$W/clients" 2>"$W/log" & PID=$!
trap 'kill $PID 2>/dev/null || true; tail -40 "$W/log"' EXIT
put() { printf '%s\n' "$1" >"$W/area.new"; mv "$W/area.new" "$W/area"; }
see() { sleep 1; WAYLAND_DISPLAY=wayland-0 grim "$W/$1.png"; }
sleep 5; see hidden
put "100 0 900 600"; see shown
put "0 50 1280 500"; see moved
put "nonsense"; see refused
put "100 0 900 600"; rm "$W/area"; see gone
kill -0 $PID
python3 "$HERE/area.py" "$W"
