#!/bin/bash
# No screen, root: a real .exe, 64 and 32 bits, through windows_launch.py as on
# the computer. smoke/prove_program.sh IMAGE PICTURES_DIR
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); IMAGE=$(realpath "$1"); mkdir -p "$2"; PICTURES=$(realpath "$2"); W=$(mktemp -d)
LAUNCH=$HERE/../../../system/surface/runtime/windows_launch.py
chmod 755 "$W"; mkdir -p "$W"/{run,state,files/Downloads,files/Documentos}; chmod 700 "$W/run"
x86_64-w64-mingw32-gcc -O2 -mwindows -o "$W/files/Downloads/prova64.exe" "$HERE/program.c" -lshell32 -lgdi32
i686-w64-mingw32-gcc -O2 -mwindows -o "$W/files/Downloads/prova32.exe" "$HERE/program.c" -lshell32 -lgdi32
chmod 600 "$W"/files/Downloads/*; chmod 700 "$W/files" "$W/files/Downloads"
export XDG_RUNTIME_DIR=$W/run WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 ORDAX_FORGE_HOST_ROOT=/
shared="$W/files/Documentos/Programas do Windows"
cage -- foot -o colors.background=0000ff sleep 900 >"$W/cage.log" 2>&1 & CAGE=$!
trap 'kill $CAGE 2>/dev/null || true' EXIT
for _ in $(seq 20); do [ -S "$W/run/wayland-0" ] && break; sleep 0.5; done
for bits in 64 32; do
    rm -f "$shared/prova.txt"; start=$(date +%s%N)
    python3 -I "$LAUNCH" "$IMAGE" "$W/state/home" "$shared" "$W/run" /usr/share/fonts "$W/files/Downloads/prova$bits.exe" \
        >"$W/wine$bits.log" 2>&1 & APP=$!
    for _ in $(seq 180); do [ -s "$shared/prova.txt" ] && break; kill -0 $APP 2>/dev/null || break; sleep 0.5; done
    echo "prova$bits: file after $((($(date +%s%N) - start) / 1000000)) ms"
    sleep 5; WAYLAND_DISPLAY=wayland-0 grim "$PICTURES/prova$bits.png"
    code=0; wait $APP || code=$?
    cat "$shared/prova.txt" || true
    [ $code = 0 ] || { echo "prova$bits ended with $code" >&2; tail -40 "$W/wine$bits.log" "$W/cage.log" >&2; exit 1; }
    grep -qx "bits=$bits windows=x86_64 own-file-writable=0" <(tr -d '\r' <"$shared/prova.txt")
    python3 "$HERE/green.py" "$PICTURES/prova$bits.png"
done
# Asked to stop, it takes everything of Wine with it.
python3 -I "$LAUNCH" "$IMAGE" "$W/state/home" "$shared" "$W/run" /usr/share/fonts "$W/files/Downloads/prova64.exe" \
    >"$W/stopped.log" 2>&1 & APP=$!
sleep 6; pgrep -f wineserver >/dev/null || { echo "Wine did not start" >&2; cat "$W/stopped.log" >&2; exit 1; }
start=$(date +%s%N); kill $APP; code=0; wait $APP || code=$?
echo "stopped with $code after $((($(date +%s%N) - start) / 1000000)) ms"
if pgrep -af 'wineserver|prova64|winedevice|explorer.exe'; then echo "something of Wine is still running" >&2; exit 1; fi
grep -v fixme "$W/wine32.log" | cut -c1-200 | head -20 || true
du -sh "$W/state/home"
