#!/bin/sh
# Galaksija 2.0 host tests (R13). Run from the repo root: ./tests/run.sh
#
# Builds the real machine core (emu.c/z80.c/ay.c) for the host and checks that
# old software still runs plus the 2.0 colour/sound interfaces. It also writes
# the Z80 conformance programs as .gtp files you can copy to the GALAKSIJA2
# drive and run on real hardware.
set -e
cd "$(dirname "$0")/.."
out="${TMPDIR:-/tmp}/galaksija2-tests"
mkdir -p "$out"
cc -std=c99 -Wall -Wextra -O2 -I firmware/src \
    tests/host_test.c firmware/src/emu.c firmware/src/z80.c firmware/src/ay.c \
    -o "$out/host_test"
cc -std=c99 -Wall -Wextra -O2 -I firmware/src \
    tests/z80_flag_test.c -o "$out/z80_flag_test"
"$out/z80_flag_test"
"$out/host_test" --emit "$out"
"$out/host_test" --parse assets/software/*
"$out/host_test"
if command -v node >/dev/null 2>&1; then
    node tools/web_audio_test.js
fi
