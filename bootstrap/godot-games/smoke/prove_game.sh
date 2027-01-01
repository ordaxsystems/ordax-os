#!/bin/bash
# No screen and no card, root: what the computer downloads, and a small game of
# our own played with it, through owner_games.py and godot_launch.py.
# smoke/prove_game.sh PICTURES_DIR
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); SYSTEM=$(realpath "$HERE/../../../system/surface/runtime")
mkdir -p "$1"; PICTURES=$(realpath "$1"); W=$(mktemp -d); chmod 755 "$W"
mkdir -p "$W"/{run/audio/pulse,state,files}; chmod 700 "$W/run" "$W/files"
# The image of the Windows programs and the player, as they are fetched on the computer.
python3 -I - "$SYSTEM" "$W" <<'PYTHON'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from owner_games import Player, read_pin
from owner_windows import Engine, read_pin as read_engine
state = Path(sys.argv[2], "state")
engine, player = Engine(read_engine(), state), Player(read_pin(), state)
engine.fetch_engine()
player.bring()
assert engine.has_engine() and player.is_here()
(state / "engine").symlink_to(engine.engine)
(state / "player").symlink_to(player.folder)
PYTHON
ls -l "$W/state/player/"
export XDG_RUNTIME_DIR=$W/run WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 ORDAX_FORGE_HOST_ROOT=/
pulseaudio -n --daemonize=no --exit-idle-time=-1 --load="module-null-sink" \
    --load="module-native-protocol-unix auth-anonymous=1 socket=$W/run/audio/pulse/native" >"$W/sound.log" 2>&1 & SOUND=$!
cage -- foot -o colors.background=0000ff sleep 900 >"$W/cage.log" 2>&1 & CAGE=$!
trap 'kill $CAGE $SOUND 2>/dev/null || true' EXIT
for _ in $(seq 20); do [ -S "$W/run/wayland-0" ] && [ -S "$W/run/audio/pulse/native" ] && break; sleep 0.5; done
play() { # NAME CARD RENDERER HOME EXPECTED [opengl]
    local name=$1 code=0
    python3 "$HERE/make_pack.py" "$W/files/$name.pck" "$3"; chmod 600 "$W/files/$name.pck"
    ORDAX_GAMES_CARD=$2 timeout 180 python3 -I "$SYSTEM/godot_launch.py" "$(realpath "$W/state/engine")" "$(realpath "$W/state/player")" \
        "$W/state/$4" "$W/run" /usr/share/fonts "$W/files/$name.pck" "${@:6}" >"$W/$name.log" 2>&1 & APP=$!
    for _ in $(seq 120); do grep -q PROVA "$W/$name.log" && break; kill -0 $APP 2>/dev/null || break; sleep 0.5; done
    WAYLAND_DISPLAY=wayland-0 grim "$PICTURES/$name.png"
    wait $APP || code=$?
    echo "$name: $(grep -m1 PROVA "$W/$name.log" || true)"
    [ $code = 0 ] && grep -qF "$5" "$W/$name.log" || { echo "$name ended with $code" >&2; tail -60 "$W/$name.log" >&2; exit 1; }
    grep -q "^Project FPS: " "$W/$name.log"
    python3 - "$PICTURES/$name.png" <<'PYTHON'
import sys
from PIL import Image
picture = Image.open(sys.argv[1]).convert("RGB")
green = sum(count for count, color in picture.getcolors(1 << 24) if color == (0, 255, 0))
sys.exit(None if green > 2000 else f"the game is not on the screen ({green})")
PYTHON
}
window=$(WAYLAND_DISPLAY=wayland-0 grim -t ppm - | head -2 | tail -1 | tr ' ' '\n' | paste -sd, | sed 's/,/, /')
play leve "" gl_compatibility home "method=gl_compatibility display=Wayland sound=PulseAudio window=($window) starts=1 editor=false writable=false choice=none"
# The processor let pass for a card: Vulkan, as with a real one.
play completo any forward_plus home "method=forward_plus display=Wayland sound=PulseAudio window=($window) starts=2"
# Without a card for Vulkan, or after a failure with it, the same game opens on OpenGL.
play semplaca "" forward_plus home "method=gl_compatibility"
play falhou any forward_plus home "method=gl_compatibility" opengl
# The owner's choices, in a file with the name of the game.
printf '[prova]\nescolha="minha"\n[rendering]\nrenderer/rendering_method="gl_compatibility"\n[application]\nconfig/name="outro"\n' >"$W/files/escolhas.cfg"
play escolhas any forward_plus other "method=gl_compatibility display=Wayland sound=PulseAudio window=($window) starts=1 editor=false writable=false choice=minha"
# Asked to stop, nothing of it is left.
ORDAX_GAMES_CARD="" python3 -I "$SYSTEM/godot_launch.py" "$(realpath "$W/state/engine")" "$(realpath "$W/state/player")" \
    "$W/state/home" "$W/run" /usr/share/fonts "$W/files/leve.pck" >"$W/stopped.log" 2>&1 & APP=$!
for _ in $(seq 60); do grep -q PROVA "$W/stopped.log" && break; sleep 0.5; done
kill $APP; code=0; wait $APP || code=$?; echo "stopped with $code"
if pgrep -af /app/godot; then echo "the game is still running" >&2; exit 1; fi
