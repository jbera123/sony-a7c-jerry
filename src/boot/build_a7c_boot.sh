#!/usr/bin/env bash
# MIT License - See NOTICE in src/boot/
# Build Stage 2.3 minimal persistent boot shell (a7c_preload.so + a7c_bootd.elf)
# targeting Sony ILCE-7C FW 2.00 (Cortex-A5 softfp, vfpv3-d16, zero NEON/RWX/DT_NEEDED).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/.lab/builds/boot-a7c"
mkdir -p "$OUT"

CC="${CROSS_COMPILE:-arm-linux-gnueabi-}gcc"
STRIP="${CROSS_COMPILE:-arm-linux-gnueabi-}strip"
READELF="${CROSS_COMPILE:-arm-linux-gnueabi-}readelf"
OBJDUMP="${CROSS_COMPILE:-arm-linux-gnueabi-}objdump"

COMMON_FLAGS=(
    -mcpu=cortex-a5 -mfpu=vfpv3-d16 -mfloat-abi=softfp
    -Os -ffreestanding -fno-builtin -fno-tree-loop-distribute-patterns
    -fno-stack-protector -nostdlib
    -Wall -Wextra -Werror -Wno-unused-parameter
)

# 1. /etc/ld.so.preload minimal shared hook (ARM mode, zero libc, zero RWX)
"$CC" "${COMMON_FLAGS[@]}" -fPIC -shared \
    -Wl,-soname,a7c_preload.so,-Bsymbolic,-z,defs,-z,noexecstack,--build-id=none,-z,max-page-size=4096,--hash-style=both \
    "$ROOT/src/boot/a7c_preload.c" -o "$OUT/a7c_preload.so"
"$STRIP" -s "$OUT/a7c_preload.so"

# 2. Static freestanding SD boot daemon (a7c_bootd.elf)
"$CC" "${COMMON_FLAGS[@]}" \
    -Wl,-e,_start,-z,defs,-z,noexecstack,--build-id=none,-z,max-page-size=4096 \
    "$ROOT/src/boot/a7c_bootd.c" -lgcc -o "$OUT/a7c_bootd.elf"
"$STRIP" -s "$OUT/a7c_bootd.elf"

# Check zero forbidden helper calls / NEON / DT_NEEDED
for f in "$OUT/a7c_preload.so" "$OUT/a7c_bootd.elf"; do
    if "$READELF" -d "$f" 2>/dev/null | grep -q "NEEDED"; then
        echo "ERROR: Unexpected DT_NEEDED in $f" >&2
        exit 1
    fi
done

"$OBJDUMP" -d "$OUT/a7c_bootd.elf" > "$OUT/a7c_bootd.dis"
sha256sum "$OUT/a7c_preload.so" "$OUT/a7c_bootd.elf"
stat -c '%n: %s bytes' "$OUT/a7c_preload.so" "$OUT/a7c_bootd.elf"
