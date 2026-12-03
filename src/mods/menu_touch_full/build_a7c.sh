#!/bin/bash
# Build MenuTouchFull as an SMOD v2 (relocatable) mod for Sony ILCE-7C FW 2.00.
# Usage: bash src/mods/menu_touch_full/build_a7c.sh [OUT_DIR]
set -euo pipefail

D="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$D/../../.." && pwd)"
OUT="${1:-$ROOT/.lab/builds/mtf-a7c}"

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

HOOK_REL=0x0631da88
HOOK_PRS=0x0631db94
LAYOUT="$D/reference_layout_ilce7c.txt"
LD_SCRIPT="$ROOT/src/mlv2/mod_v2.ld"

"$CC" "${common[@]}" -DTARGET_ILCE7C=1 -DMT_SMOD_V2 -DMT_MAX_TABS=7u \
    -c "$D/menu_touch_full.c" -o "$OUT/mtf.o"
"$CC" "${common[@]}" -DTARGET_ILCE7C=1 \
    -c "$D/menu_touch_full_trampoline.S" -o "$OUT/mtf_tramp.o"

for o in "$OUT/mtf.o" "$OUT/mtf_tramp.o"; do
    if "$READELF" -rW "$o" | grep -E "R_ARM_(ABS32|GOT|TARGET1|PLT32|JUMP_SLOT|GLOB_DAT)"; then
        echo "$o has absolute or GOT relocations; it would not be position-independent" >&2
        exit 1
    fi
done

"$LD" --build-id=none -T "$LD_SCRIPT" "$OUT/mtf.o" "$OUT/mtf_tramp.o" -o "$OUT/mtf.elf"
if "$OBJDUMP" -d "$OUT/mtf.elf" | grep -qE "<(memcpy|memset|__aeabi_[a-z]*)>"; then
    echo "Unexpected runtime helper in mtf.elf" >&2
    exit 1
fi

"$OBJDUMP" -d "$OUT/mtf.elf" > "$OUT/mtf.dis"
arm-linux-gnueabi-nm -n "$OUT/mtf.elf" > "$OUT/mtf.sym"

python3 "$ROOT/src/mlv2/pack_smod.py" \
    --elf "$OUT/mtf.elf" \
    --name "Menu Touch Full" \
    --on mt_life \
    --off mt_life \
    --bss 640 \
    --hook "${HOOK_REL}:2de9f04788b04ff014080122:mt_full_release" \
    --hook "${HOOK_PRS}:2de9f04788b04ff014090122:mt_full_press" \
    --reloc-layout "$LAYOUT" \
    --no-reloc 0x15010042 \
    --no-reloc 0x15010052 \
    --no-reloc 0x15010062 \
    --no-reloc 0x15010072 \
    --no-reloc 0x15010082 \
    --no-reloc 0x15010092 \
    --no-reloc 0x150100a2 \
    --no-reloc 0x150100f2 \
    --no-reloc 0x17a2a545 \
    --out "$OUT/MenuTouchFull.mod" | tee "$OUT/pack.json"
