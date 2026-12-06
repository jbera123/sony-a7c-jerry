#!/bin/bash
# Build Cine10b.mod (SMOD v2 + SUBMENU) for Sony ILCE-7C FW 2.00.
# Usage: bash src/mods/cine10b/build_a7c.sh [OUT_DIR]
set -euo pipefail
D="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$D/../../.." && pwd)"
OUT="${1:-$ROOT/.lab/builds/cine10b-a7c}"
rm -rf "$OUT"; mkdir -p "$OUT"
CC=arm-linux-gnueabi-gcc; LD=arm-linux-gnueabi-ld; READELF=arm-linux-gnueabi-readelf; OBJDUMP=arm-linux-gnueabi-objdump
abi=(-mcpu=cortex-a5 -mfpu=vfpv3-d16 -mfloat-abi=softfp)
common=(-mthumb "${abi[@]}" -Os -ffreestanding -fno-builtin -nostdlib -nostartfiles
        -fno-stack-protector -fomit-frame-pointer -Wall -Wextra -Werror -fpie -fvisibility=hidden)
LD_SCRIPT="$ROOT/src/mlv2/mod_v2.ld"
"$CC" "${common[@]}" -c "$D/cine10b.c" -o "$OUT/c.o"
if "$READELF" -rW "$OUT/c.o" | grep -E "R_ARM_(ABS32|GOT|TARGET1|PLT32|JUMP_SLOT|GLOB_DAT)"; then
    echo "c.o has absolute or GOT relocations; not position-independent" >&2; exit 1
fi
"$LD" --build-id=none -T "$LD_SCRIPT" "$OUT/c.o" -o "$OUT/c.elf"
if "$OBJDUMP" -d "$OUT/c.elf" | grep -qE "<(memcpy|memset|__aeabi_[a-z]*)>"; then
    echo "Unexpected runtime helper in c.elf" >&2; exit 1
fi
"$OBJDUMP" -d "$OUT/c.elf" > "$OUT/c.dis"
arm-linux-gnueabi-nm -n "$OUT/c.elf" > "$OUT/c.sym"
# Option labels must match the Stage values in cine10b.c: 0 Check, 1 Rows, 2 Rows+Path, 3 Full.
python3 "$ROOT/src/mlv2/pack_smod.py" \
    --elf "$OUT/c.elf" --name "Cine10b" --on c10_life --off c10_life --bss 64 \
    --submenu-item "Stage:0:Check only|Rows|Rows+Path|Full" \
    --submenu-bss-off 0 --submenu-cfg c10_cfg \
    --out "$OUT/Cine10b.mod" | tee "$OUT/pack.json"
