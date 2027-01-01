#!/bin/bash
# No screen: a game in front holds the pointer, and loses it when it is put away.
# hold.sh DIR_WITH_CAGE_AND_WLROOTS
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); D=$(realpath "$1"); W=$(mktemp -d)
P=$(pkg-config --variable=pkgdatadir wayland-protocols)
for pair in stable/xdg-shell/xdg-shell:xdg-shell unstable/pointer-constraints/pointer-constraints-unstable-v1:constraints \
    unstable/relative-pointer/relative-pointer-unstable-v1:relative; do
    wayland-scanner client-header "$P/${pair%:*}.xml" "$W/${pair#*:}.h"; wayland-scanner private-code "$P/${pair%:*}.xml" "$W/${pair#*:}.c"
done
gcc -I"$W" -o "$W/grip" "$HERE/grip.c" "$W"/{xdg-shell,constraints,relative}.c $(pkg-config --cflags --libs wayland-client)
"$HERE/build-hand.sh" "$W"
export XDG_RUNTIME_DIR=$W WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 LD_LIBRARY_PATH=$D LC_ALL=C.UTF-8
export ORDAX_AREA_APP_ID=game ORDAX_AREA_FILE=$W/area SAID=$W/said GRIP=$W/grip
: >"$SAID"
cat >"$W/clients" <<'C'
#!/bin/sh
foot -a desktop -o csd.preferred=none sleep 600 &
sleep 3; "$GRIP" >"$SAID" &
wait
C
chmod +x "$W/clients"; printf '100 0 900 600\n' >"$W/area"
"$D/cage" -- "$W/clients" 2>"$W/log" & PID=$!
trap 'kill $PID $HAND 2>/dev/null || true; tail -40 "$W/log"; cat "$SAID"' EXIT
export WAYLAND_DISPLAY=wayland-0
sleep 1; "$W/hand" "wait 60000" & HAND=$! # a mouse that stays, as on a computer
said() { sleep 0.5; [ "$(paste -sd' ' "$SAID")" = "$1" ] || { echo "expected '$1', said: $(paste -sd' ' "$SAID")"; exit 1; }; : >"$SAID"; }
sleep 6; wlrctl pointer move -4000 -4000; wlrctl pointer move 500 300; : >"$SAID"
# Further than the screen is wide, and the click is still the game's.
wlrctl pointer move 5 0; wlrctl pointer move 3000 0; wlrctl pointer click left
sleep 0.5; grep -qx "moved 3000" "$SAID"; grep -qx pressed "$SAID"; : >"$SAID"
# Put away, it neither holds the pointer nor hears it.
rm "$W/area"; sleep 0.5; wlrctl pointer move 5 0; said free; wlrctl pointer move 7 0; said ""
# Back in front, it holds it again.
printf '100 0 900 600\n' >"$W/area"; sleep 0.5; wlrctl pointer move 5 0; wlrctl pointer move 6 0
sleep 0.5; grep -qx held "$SAID"; kill -0 $PID
