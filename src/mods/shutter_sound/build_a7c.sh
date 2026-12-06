#!/bin/bash
# Build ShutterSound.mod (SMOD v2 submenu mod) for Sony ILCE-7C FW 2.00.
# Usage: bash src/mods/shutter_sound/build_a7c.sh [OUT_DIR]
set -euo pipefail
D="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$D/../../.." && pwd)"
OUT="${1:-$ROOT/.lab/builds/shutter-sound-a7c}"
rm -rf "$OUT"; mkdir -p "$OUT"

CC=arm-linux-gnueabi-gcc
LD=arm-linux-gnueabi-ld
READELF=arm-linux-gnueabi-readelf
OBJDUMP=arm-linux-gnueabi-objdump
abi=(-mcpu=cortex-a5 -mfpu=vfpv3-d16 -mfloat-abi=softfp)
common=(-mthumb "${abi[@]}" -Os -ffreestanding -fno-builtin -nostdlib -nostartfiles
        -fno-stack-protector -fomit-frame-pointer -fno-tree-loop-distribute-patterns
        -Wall -Wextra -Werror -fpie -fvisibility=hidden)

"$CC" "${common[@]}" -c "$D/shutter_sound.c" -o "$OUT/ss.o"
if "$READELF" -rW "$OUT/ss.o" | grep -E "R_ARM_(ABS32|GOT|TARGET1|PLT32|JUMP_SLOT|GLOB_DAT)"; then
    echo "ss.o has absolute or GOT relocations; not position-independent" >&2; exit 1
fi
"$LD" --build-id=none -T "$ROOT/src/mlv2/mod_v2.ld" "$OUT/ss.o" -o "$OUT/ss.elf"
if "$OBJDUMP" -d "$OUT/ss.elf" | grep -qE "<(memcpy|memset|memcmp|__aeabi_[a-z]*)>"; then
    echo "Unexpected runtime helper in ss.elf" >&2; exit 1
fi
"$OBJDUMP" -d "$OUT/ss.elf" > "$OUT/ss.dis"

# bss: 4 cfg bytes + 47 words + 2 x 32 KiB buffers (struct ss_state)
python3 "$ROOT/src/mlv2/pack_smod.py" \
    --elf "$OUT/ss.elf" \
    --name "Shutter Sound" \
    --on ss_life --off ss_life \
    --bss 65728 \
    --submenu-item "Sound:0:Stock|Sony alt 3|Sony alt 4|Custom 1|Custom 2|Custom 3" \
    --submenu-bss-off 0 \
    --submenu-cfg ss_life \
    --out "$OUT/ShutterSound.mod" | tee "$OUT/pack.json"
echo "Built $OUT/ShutterSound.mod"
