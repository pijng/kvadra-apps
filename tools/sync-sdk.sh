#!/bin/sh
# Refresh the vendored SDK in sdk/ from a firmware checkout.
#
#   tools/sync-sdk.sh [FIRMWARE]        (default: ../waveshare)
#
# sdk/ is a copy, not a submodule: CI builds the apps with nothing but zig, python and this repo.
# Re-run this after the firmware's API changes and commit the result. It also counts the system
# natives (NAT("name") in firmware/components/wasm/wasm_apps.c) against the allowlist hardcoded
# in tools/build_apps.py, so a stale list is visible right here.
set -eu

HERE=$(cd "$(dirname "$0")/.." && pwd)
FW=${1:-../waveshare}
cd "$HERE"

if [ ! -f "$FW/firmware/components/wasm/wasm_apps.c" ]; then
    echo "not a firmware checkout: $FW (pass the waveshare repository path)" >&2
    exit 1
fi

copied=0
copy() {
    if [ ! -f "$1" ]; then
        echo "missing in the firmware: $1" >&2
        exit 1
    fi
    cp "$1" "$2"
    echo "  $2"
    copied=$((copied + 1))
}

echo "sdk/ <- $FW"
mkdir -p sdk/include
for src in "$FW"/sdk/include/*.h; do
    copy "$src" "sdk/include/$(basename "$src")"
done
for src in os.h os_assets.h os_system.h; do
    copy "$FW/firmware/components/os/include/$src" "sdk/include/$src"
done
copy "$FW/firmware/components/apps/ui_kit.h" "sdk/include/ui_kit.h"
copy "$FW/sdk/kvadra_app.c" "sdk/kvadra_app.c"

natives=$(grep -o 'NAT("[a-z_0-9]*"' "$FW/firmware/components/wasm/wasm_apps.c" | wc -l | tr -d ' ')
echo "copied $copied file(s)"
echo "native calls in the firmware: $natives"
if [ -f tools/build_apps.py ]; then
    listed=$(grep -c '^    "[a-z_0-9]*",$' tools/build_apps.py || true)
    echo "NAT_ALLOWLIST in tools/build_apps.py: $listed"
    if [ "$natives" != "$listed" ]; then
        echo "update NAT_ALLOWLIST in tools/build_apps.py (or rely on --firmware PATH)" >&2
    fi
fi
