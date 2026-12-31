#!/bin/bash
# No screen: windows of their own size, moved by a hand on the mouse. floating.py judges the pictures.
# floating.sh DIR_WITH_CAGE_AND_WLROOTS PICTURES_DIR
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); D=$(realpath "$1"); W=$(mktemp -d); mkdir -p "$2"; PICTURES=$(realpath "$2")
"$HERE/build-hand.sh" "$W"
export XDG_RUNTIME_DIR=$W WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 LD_LIBRARY_PATH=$D LC_ALL=C.UTF-8
export ORDAX_AREA_APP_ID=red,green ORDAX_AREA_FLOATING=green ORDAX_AREA_FILE=$W/area ORDAX_AREA_KEYS=$W/keys
mkfifo "$W/keys"; : >"$W/told"
(exec 3<>"$W/keys"; while read -r line <&3; do echo "$line" >>"$W/told"; done) & READER=$!
cat >"$W/clients" <<'C'
#!/bin/sh
# foot draws its own title, 26 high, with minimize, maximize and close in the last 78 pixels.
window() { # app-id colour size
    foot -a "$1" -w "$3" -o colors-dark.background="$2" -o csd.preferred="$4" -o csd.size=26 -o csd.button-width=26 \
        -o csd.color=ffffffff -o csd.border-width=5 -o pad=0x0 -o resize-by-cells=no sleep 600
}
window desktop 0000ff 700x500 none &
sleep 2; window green 00ff00 600x400 client &
wait
C
chmod +x "$W/clients"
"$D/cage" -- "$W/clients" 2>"$W/log" & PID=$!
trap 'kill $PID $READER 2>/dev/null || true; tail -40 "$W/log"; cat "$W/told"' EXIT
export WAYLAND_DISPLAY=wayland-0
hand() { "$W/hand" "$@"; }
see() { sleep 1; grim "$PICTURES/$1.png"; }
printf '0 0 1280 680 green\n' >"$W/area"
sleep 6; see opened                                                   # 600x400 in the middle: 340,140
hand "to 500 153" down "wait 300" "to 510 160" "to 300 60" "to 290 53" up; see moved       # 130,40
hand "to 500 53" down "wait 300" "to 500 300" "to 500 719" up; see bottom        # it stops at the area: 130,280
hand "to 500 293" down "wait 300" "to 500 200" "to 500 53" up; see back          # 130,40
hand "to 691 53" down up; see maximized                               # the button before the last
wtype -k F11; see restored
wtype -k F11; see by-key
wtype -k F11; sleep 1
hand "to 665 53" down up; see minimize-asked
[ "$(cat "$W/told")" = minimize ] || { echo "told: $(cat "$W/told")"; exit 1; }
rm "$W/area"; see hidden
printf '0 0 1280 680 green\n' >"$W/area.new"; mv "$W/area.new" "$W/area"; see shown
foot -a green -w 300x200 -o colors-dark.background=00ffff -o csd.preferred=client -o csd.size=26 -o csd.color=ffffffff sleep 600 &
SECOND=$!; sleep 2; see dialog                                        # 300x200 in the middle: 490,240, over the first
hand "to 200 300" down up; see first-in-front
hand "to 720 400" down up; kill $SECOND; see dialog-closed
"$W/early" & SECOND=$!; see early                                    # the whole screen, asked for before its first picture
kill $SECOND; see early-closed
"$W/early" large & SECOND=$!; see stubborn                           # larger than the area whatever it is asked: it fills it
kill $SECOND; sleep 1
foot -a green -w 1600x900 -o colors-dark.background=00ffff -o csd.preferred=client -o csd.size=26 -o csd.button-width=26 \
    -o csd.color=ffffffff -o csd.border-width=5 -o pad=0x0 -o resize-by-cells=no sleep 600 &
SECOND=$!; sleep 2; see large                                         # larger too, but it listens: 1152x612 at 64,34
hand "to 1177 47" down up; see large-maximized                        # so its own button has something to do
wtype -k F11; see large-restored
kill $SECOND; sleep 1
# By its edges, 5 wide in this program; the other side stays.
hand "to 727 240" down "wait 300" "to 780 240" "to 827 240" up; see wider           # 700 wide
hand "to 133 240" down "wait 300" "to 180 240" "to 233 240" up; see narrower        # 230,40 and 600 wide
hand "to 827 437" down "wait 300" "to 827 300" "to 727 237" up; see smaller         # 500x200
kill -0 $PID
