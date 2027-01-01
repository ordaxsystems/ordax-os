#!/bin/bash
# No screen, root: a real .exe, 64 and 32 bits, and what an installer and a .msi
# leave in C:, through windows_launch.py as on the computer. smoke/prove_program.sh IMAGE PICTURES_DIR
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); IMAGE=$(realpath "$1"); mkdir -p "$2"; PICTURES=$(realpath "$2"); W=$(mktemp -d)
LAUNCH=$HERE/../../../system/surface/runtime/windows_launch.py
chmod 755 "$W"; mkdir -p "$W"/{run,state,files/Downloads,files/Documentos}; chmod 700 "$W/run"
x86_64-w64-mingw32-gcc -O2 -mwindows -o "$W/files/Downloads/prova64.exe" "$HERE/program.c" -lshell32 -lgdi32 -lole32 -luuid
i686-w64-mingw32-gcc -O2 -mwindows -o "$W/files/Downloads/prova32.exe" "$HERE/program.c" -lshell32 -lgdi32 -lole32 -luuid
cp "$W/files/Downloads/prova64.exe" "$W/files/Downloads/instalar.exe"
for name in jogo nove; do
    x86_64-w64-mingw32-gcc -O2 -Wall -mwindows -o "$W/files/Downloads/${name}64.exe" "$HERE/direct3d.c" -lshell32 -lole32 -ld3d9 -ld3d11 -ldxgi
    i686-w64-mingw32-gcc -O2 -Wall -mwindows -o "$W/files/Downloads/${name}32.exe" "$HERE/direct3d.c" -lshell32 -lole32 -ld3d9 -ld3d11 -ldxgi
done
x86_64-w64-mingw32-gcc -O2 -Wall -mwindows -o "$W/files/Downloads/desenho.exe" "$HERE/opengl.c" -lshell32 -lopengl32 -lgdi32
cp "$HERE/installer.wxs" "$W/files/Downloads/"
(cd "$W/files/Downloads"; wixl -a x64 -o "Um pacote.msi" installer.wxs; rm installer.wxs)
chmod 600 "$W"/files/Downloads/*; chmod 700 "$W/files" "$W/files/Downloads"
# The clock of the image is its release number; a C: of another one is brought up to date by it.
RELEASE=$(sed -n 's/.*windows-engine-\([0-9]*\)\/.*/\1/p' "$(dirname "$LAUNCH")/windows-engine.json")
mkdir "$W/image"; mount -t erofs -o ro,loop "$IMAGE" "$W/image"
clock=$(stat -c %Y "$W/image/opt/wine/share/wine/wine.inf"); umount "$W/image"
[ "$clock" = "$RELEASE" ] || { echo "the clock of the image is $clock, not its release $RELEASE" >&2; exit 1; }
# What a program plants in its own folders leads the next start nowhere else.
python3 -I "$HERE/prove_room.py"
export XDG_RUNTIME_DIR=$W/run WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 ORDAX_FORGE_HOST_ROOT=/
shared="$W/files/Documentos/Programas do Windows"
cage -- foot -o colors.background=0000ff sleep 900 >"$W/cage.log" 2>&1 & CAGE=$!
trap 'kill $CAGE 2>/dev/null || true' EXIT
for _ in $(seq 20); do [ -S "$W/run/wayland-0" ] && break; sleep 0.5; done
# C: is made unseen, once: no window of Wine's for anyone to wait at.
prepare() { python3 -I "$LAUNCH" "$IMAGE" "$W/state/home" "$shared" "$W/run" /usr/share/fonts "" >"$W/$1.log" 2>&1; }
picture() { WAYLAND_DISPLAY=wayland-0 grim -t ppm - | sha256sum; }
sleep 3; before=$(picture); (while sleep 0.3; do picture; done) >"$W/screens" & WATCH=$!
start=$(date +%s%N); prepare first || { tail -40 "$W/first.log" >&2; exit 1; }
echo "C: ready after $((($(date +%s%N) - start) / 1000000)) ms"
kill $WATCH; [ "$(sort -u "$W/screens")" = "$before" ] || { echo "something showed up while C: was made" >&2; exit 1; }
start=$(date +%s%N); prepare again; again=$((($(date +%s%N) - start) / 1000000)); echo "again: $again ms"
[ "$again" -lt 5000 ] && [ "$(cat "$W/state/home/windows/.ordax-ready")" = "$RELEASE" ]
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
# The C: of an engine before this one: the first program below finds the title of OrdaX again.
prefix=$W/state/home/windows
made_by() { tr -d '\r\n' <"$prefix/.update-timestamp"; }
[ "$(made_by)" = "$RELEASE" ]
grep -qa '"ActiveTitle"="233 238 237"' "$prefix/user.reg"
sed -i 's/"233 238 237"/"50 150 250"/' "$prefix/user.reg"; echo 0 >"$prefix/.update-timestamp"
# A small game with each Direct3D, on this computer's processor: without a card
# it is Wine's own on OpenGL, and DXVK when the processor is let pass for one.
# The same C: goes from one to the other, as when the card changes.
for card in none any none; do
    for game in jogo64 jogo32 nove64 nove32; do
        rm -f "$shared/prova.txt"
        ORDAX_WINDOWS_CARD=$card python3 -I "$LAUNCH" "$IMAGE" "$W/state/home" "$shared" "$W/run" /usr/share/fonts "$W/files/Downloads/$game.exe" \
            >"$W/$game-$card.log" 2>&1 & APP=$!
        for _ in $(seq 180); do [ -s "$shared/prova.txt" ] && break; kill -0 $APP 2>/dev/null || break; sleep 0.5; done
        sleep 4; WAYLAND_DISPLAY=wayland-0 grim "$PICTURES/$game-$card.png"
        code=0; wait $APP || code=$?
        cat "$shared/prova.txt" || true
        [ $code = 0 ] || { echo "$game ($card) ended with $code" >&2; tail -40 "$W/$game-$card.log" >&2; exit 1; }
        on=opengl; [ $card = none ] || on=vulkan
        grep -q "bits=${game: -2} on=$on " "$shared/prova.txt" || { tail -40 "$W/$game-$card.log" >&2; exit 1; }
        python3 "$HERE/green.py" "$PICTURES/$game-$card.png"
    done
done
[ -z "$(find "$W/files" "$W/state/home" -name '*_d3d*.log' -o -name '*_dxgi.log')" ]
[ "$(made_by)" = "$RELEASE" ] || { echo "the C: of another engine was not brought up to date" >&2; exit 1; }
launch() { # LOG PROGRAM [ARGUMENT...]
    local log=$W/$1.log code=0; shift
    timeout 180 python3 -I "$LAUNCH" "$IMAGE" "$W/state/home" "$shared" "$W/run" /usr/share/fonts "$@" </dev/null >"$log" 2>&1 || code=$?
    [ $code = 0 ] || { echo "$1 ended with $code" >&2; tail -40 "$log" >&2; exit 1; }
}
# Old and new OpenGL words in one shader.
rm -f "$shared/prova.txt"; launch desenho "$W/files/Downloads/desenho.exe"; cat "$shared/prova.txt"
grep -q "taken=2" "$shared/prova.txt"
# An installer and a .msi: their shortcuts are found without Wine, and open the program from C:.
launch installer "$W/files/Downloads/instalar.exe"
launch msi "$W/files/Downloads/Um pacote.msi"
listed() { # NAME: its path in C: and its arguments
    python3 -I - "$(dirname "$LAUNCH")" "$W/state/home" "$shared" "$1" <<'PYTHON'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from windows_programs import installed
programs = {program.name: program for program in installed(Path(sys.argv[2]), Path(sys.argv[3]))}
print("installed:", *programs, sep="\n  ", file=sys.stderr)
print(programs[sys.argv[4]].target, *programs[sys.argv[4]].arguments, sep="\n")
PYTHON
}
while IFS='|' read -r name folder line; do
    found=$(listed "$name"); mapfile -t program <<<"$found"
    rm "$shared/prova.txt"; launch installed "${program[@]}"
    cat "$shared/prova.txt"
    grep -qxF 'folder=C:\Program Files\'"$folder line=$line" <(tr -d '\r' <"$shared/prova.txt")
done <<'NAMES'
Prova|Prova|--menu "um dois"
Prova na mesa|Prova|--mesa
Prova MSI|Prova MSI|--msi
NAMES
# A file of the owner's for an installed program: seen alone, and only to be read.
echo 1 >"$W/files/Downloads/Uma peca.stl"; chmod 600 "$W/files/Downloads/Uma peca.stl"
found=$(listed Prova); mapfile -t program <<<"$found"
rm "$shared/prova.txt"; launch document "${program[0]}" "--document=$W/files/Downloads/Uma peca.stl" "%1"
cat "$shared/prova.txt"
grep -qF 'line="Z:\app\Uma peca.stl"' "$shared/prova.txt"
# A web address it opens comes out of the room, as it was written.
mkfifo "$W/links"; exec 9<>"$W/links"
ORDAX_WINDOWS_LINKS=$W/links launch link "${program[0]}" --link
read -r -t 10 address <&9 || { echo "the address did not come out" >&2; cat "$W/link.log" >&2; exit 1; }
exec 9>&-; echo "address: $address"; [ "$address" = "https://example.com/ajuda?p=1&q=um%20dois" ]
# Asked to stop, it takes everything of Wine with it.
python3 -I "$LAUNCH" "$IMAGE" "$W/state/home" "$shared" "$W/run" /usr/share/fonts "$W/files/Downloads/prova64.exe" \
    >"$W/stopped.log" 2>&1 & APP=$!
sleep 6; pgrep -f wineserver >/dev/null || { echo "Wine did not start" >&2; cat "$W/stopped.log" >&2; exit 1; }
start=$(date +%s%N); kill $APP; code=0; wait $APP || code=$?
echo "stopped with $code after $((($(date +%s%N) - start) / 1000000)) ms"
if pgrep -af 'wineserver|prova64|winedevice|explorer.exe'; then echo "something of Wine is still running" >&2; exit 1; fi
grep -v fixme "$W/wine32.log" | cut -c1-200 | head -20 || true
du -sh "$W/state/home"
