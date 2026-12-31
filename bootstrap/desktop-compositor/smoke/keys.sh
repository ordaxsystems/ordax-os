#!/bin/bash
# No screen: the system's keys leave the program in front, and the X shows up.
# keys.sh DIR_WITH_CAGE_AND_WLROOTS PICTURES_DIR
set -euo pipefail
D=$(realpath "$1"); W=$(mktemp -d); mkdir -p "$2"; PICTURES=$(realpath "$2")
export XDG_RUNTIME_DIR=$W WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 LD_LIBRARY_PATH=$D
export ORDAX_AREA_APP_ID=green ORDAX_AREA_FILE=$W/area ORDAX_AREA_KEYS=$W/keys LC_ALL=C.UTF-8
mkfifo "$W/keys"; : >"$W/told"; : >"$W/typed"
(exec 3<>"$W/keys"; while read -r line <&3; do echo "$line" >>"$W/told"; done) & READER=$!
cat >"$W/clients" <<'C'
#!/bin/sh
foot -a desktop -o colors-dark.background=0000ff -o csd.preferred=none sleep 600 &
sleep 2
foot -a green -o colors-dark.background=00ff00 -o csd.preferred=none sh -c "stty -echo raw; cat >>'$TYPED'" &
wait
C
export TYPED=$W/typed; chmod +x "$W/clients"
"$D/cage" -- "$W/clients" 2>"$W/log" & PID=$!
trap 'kill $PID $READER 2>/dev/null || true; tail -40 "$W/log"; cat "$W/told"' EXIT
export WAYLAND_DISPLAY=wayland-0
see() { sleep 1; grim "$PICTURES/$1.png"; }
told() { sleep 0.5; [ "$(paste -sd' ' "$W/told")" = "$1" ] || { echo "expected '$1', told: $(paste -sd' ' "$W/told")"; exit 1; }; : >"$W/told"; }
printf '100 0 900 600\n' >"$W/area"; sleep 6
wtype -k F11; told "f11"
wtype -M alt -k Tab -k Tab -m alt; told "alt-tab alt-tab alt-up"
wtype -M alt -k F4 -m alt; told "alt-f4"
wtype -k Super_L; told "super"
wtype -P Super_L -k d -p Super_L; told "super-d"
wtype -k XF86AudioRaiseVolume -k Print; told "AudioVolumeUp PrintScreen"
wtype abc; sleep 0.5; [ "$(cat "$W/typed")" = abc ] || { echo "the program got: $(od -c "$W/typed")"; exit 1; }
told ""
# The X only over a program with the whole screen, only after touching the top.
wlrctl pointer move -4000 -4000; wlrctl pointer move 640 0; see no-exit
printf '0 0 1280 720\n' >"$W/area.new"; mv "$W/area.new" "$W/area"
sleep 1; wlrctl pointer move 0 300; see whole
wlrctl pointer move 0 -4000; wlrctl pointer move 0 38; see exit
wlrctl pointer click left; told "f11"
wlrctl pointer move 0 400; see exit-away
kill -0 $PID
