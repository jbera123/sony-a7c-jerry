#!/bin/bash
# Build LookPicker.mod (SMOD v2 + ACTION + RLC1) and zvc_ctl.elf for Sony ILCE-7C FW 2.00.
# Usage: bash src/mods/look_picker/build_a7c.sh [OUT_DIR]
set -euo pipefail

D="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$D/../../.." && pwd)"
OUT="${1:-$ROOT/.lab/builds/look-a7c}"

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

# Regenerate header deterministically from MIT vendor/zvc_all_sel1.elf
python3 "$D/gen_looks_header.py"

# 1. Build LookPicker.mod (SMOD v2 action mod)
HOOK_EVENT_PUSH=0x0659a0bc
ORIG_EVENT_PUSH=2de9f04184b0044602af0846
LAYOUT="$D/reference_layout_ilce7c.txt"
LD_SCRIPT="$ROOT/src/mlv2/mod_v2.ld"

"$CC" "${common[@]}" -c "$D/look_picker.c" -o "$OUT/lp.o"
"$CC" "${common[@]}" -c "$D/look_picker_trampoline.S" -o "$OUT/lp_tramp.o"

for o in "$OUT/lp.o" "$OUT/lp_tramp.o"; do
    if "$READELF" -rW "$o" | grep -E "R_ARM_(ABS32|GOT|TARGET1|PLT32|JUMP_SLOT|GLOB_DAT)"; then
        echo "$o has absolute or GOT relocations; not position-independent" >&2
        exit 1
    fi
done

"$LD" --build-id=none -T "$LD_SCRIPT" "$OUT/lp.o" "$OUT/lp_tramp.o" -o "$OUT/lp.elf"
if "$OBJDUMP" -d "$OUT/lp.elf" | grep -qE "<(memcpy|memset|__aeabi_[a-z]*)>"; then
    echo "Unexpected runtime helper in lp.elf" >&2
    exit 1
fi

"$OBJDUMP" -d "$OUT/lp.elf" > "$OUT/lp.dis"
arm-linux-gnueabi-nm -n "$OUT/lp.elf" > "$OUT/lp.sym"

python3 "$ROOT/src/mlv2/pack_smod.py" \
    --elf "$OUT/lp.elf" \
    --name "Look Picker" \
    --on lp_life \
    --action \
    --bss 49152 \
    --data-symbol zvc_look_packets \
    --hook "${HOOK_EVENT_PUSH}:${ORIG_EVENT_PUSH}:lp_event_push_trampoline" \
    --reloc-layout "$LAYOUT" \
    --out "$OUT/LookPicker.mod" | tee "$OUT/pack.json"

# 2. Build standalone ABI-clean zvc_ctl.elf (split R E / RW PT_LOADs, zero RWX)
"$CC" -marm "${abi[@]}" -Os -ffreestanding -fno-builtin -nostdlib -nostartfiles \
    -fno-stack-protector -Wall -Wextra -Werror \
    -Wl,-z,max-page-size=0x1000,--build-id=none -static \
    "$D/zvc_ctl.c" -o "$OUT/zvc_ctl.elf"

echo "Built $OUT/LookPicker.mod and $OUT/zvc_ctl.elf"
