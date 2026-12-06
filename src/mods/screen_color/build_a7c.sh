#!/bin/bash
# Build ScreenColor.mod (SMOD v2 + SUBMENU + RLC1) for Sony ILCE-7C FW 2.00.
# Usage: bash src/mods/screen_color/build_a7c.sh [OUT_DIR]
set -euo pipefail

D="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$D/../../.." && pwd)"
OUT="${1:-$ROOT/.lab/builds/screen-color-a7c}"

rm -rf "$OUT"
mkdir -p "$OUT"

CC=arm-linux-gnueabi-gcc
LD=arm-linux-gnueabi-ld
READELF=arm-linux-gnueabi-readelf
OBJDUMP=arm-linux-gnueabi-objdump

abi=(-mcpu=cortex-a5 -mfpu=vfpv3-d16 -mfloat-abi=softfp)
common=(-mthumb "${abi[@]}" -Os -ffreestanding -fno-builtin -nostdlib
        -nostartfiles -fno-stack-protector -fomit-frame-pointer -Wall -Wextra -Werror
        -fpie -fvisibility=hidden)

# Same libObj.so reference layout as LookPicker (the dlsym PLT entry is a libObj address).
LAYOUT="$ROOT/src/mods/look_picker/reference_layout_ilce7c.txt"
LD_SCRIPT="$ROOT/src/mlv2/mod_v2.ld"

"$CC" "${common[@]}" -c "$D/screen_color.c" -o "$OUT/sc.o"

if "$READELF" -rW "$OUT/sc.o" | grep -E "R_ARM_(ABS32|GOT|TARGET1|PLT32|JUMP_SLOT|GLOB_DAT)"; then
    echo "sc.o has absolute or GOT relocations; not position-independent" >&2
    exit 1
fi

"$LD" --build-id=none -T "$LD_SCRIPT" "$OUT/sc.o" -o "$OUT/sc.elf"
if "$OBJDUMP" -d "$OUT/sc.elf" | grep -qE "<(memcpy|memset|__aeabi_[a-z]*)>"; then
    echo "Unexpected runtime helper in sc.elf" >&2
    exit 1
fi

"$OBJDUMP" -d "$OUT/sc.elf" > "$OUT/sc.dis"
arm-linux-gnueabi-nm -n "$OUT/sc.elf" > "$OUT/sc.sym"

# Option labels must match sc_steps[] in screen_color.c (0, 3, 6, 9, 12, 15; lower = warmer).
python3 "$ROOT/src/mlv2/pack_smod.py" \
    --elf "$OUT/sc.elf" \
    --name "Screen Color" \
    --on sc_life \
    --off sc_life \
    --bss 512 \
    --submenu-item "Color step:2:0 warmest|3 warmer|6 EVF stock|9 cooler|12 cool|15 coolest" \
    --submenu-bss-off 0 \
    --submenu-cfg sc_cfg \
    --reloc-layout "$LAYOUT" \
    --out "$OUT/ScreenColor.mod" | tee "$OUT/pack.json"
