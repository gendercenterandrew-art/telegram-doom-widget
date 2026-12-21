#!/bin/sh
# Build REAL Doom for the browser: doomgeneric (open-source Doom engine,
# GPL, lineage of id Software's released source) compiled to WebAssembly
# with Emscripten + Freedoom (free IWAD, BSD) — no id Software assets.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
WORK=${DOOM_BUILD_DIR:-"$ROOT/.build-doom"}
mkdir -p "$WORK" "$ROOT/doom"
cd "$WORK"
[ -d emsdk ] || git clone --depth 1 https://github.com/emscripten-core/emsdk.git
cd emsdk && ./emsdk install latest && ./emsdk activate latest
. ./emsdk_env.sh
cd "$WORK"
[ -f freedoom.zip ] || curl -L -o freedoom.zip \
  https://github.com/freedoom/freedoom/releases/download/v0.13.0/freedoom-0.13.0.zip
python3 - <<'PY'
import zipfile
z = zipfile.ZipFile('freedoom.zip')
open('doom1.wad', 'wb').write(z.read('freedoom-0.13.0/freedoom1.wad'))
PY
[ -d doomgeneric ] || git clone --depth 1 https://github.com/ozkl/doomgeneric.git
cp doom1.wad doomgeneric/doomgeneric/doom1.wad
cd doomgeneric/doomgeneric
make -f Makefile.emscripten -j4 \
  SDL_CFLAGS="-sUSE_SDL=2 -sUSE_SDL_MIXER=2" \
  SDL_LIBS="-sUSE_SDL=2 -sUSE_SDL_MIXER=2"
cp doomgeneric.js doomgeneric.wasm doomgeneric.data "$ROOT/doom/"
echo "OK: $ROOT/doom/ (engine wasm + Freedoom data)"
