#!/usr/bin/env python3
"""Generate zvc_looks_data.h from the MIT-licensed 18 look packets in vendor/zvc_all_sel1.elf."""
from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SRC_ELF = ROOT / "refs" / "a7c-look-picker" / "vendor" / "zvc_all_sel1.elf"
OUT_HDR = Path(__file__).resolve().parent / "zvc_looks_data.h"
EXPECTED_SHA256 = "44cf951401996c313be43f75b3a5bf2eab92df3d52857ad8b0bcbfe3bb09ca74"

LOOK_NAMES = [
    "ZV Standard (ST)",
    "ZV Portrait (PT)",
    "ZV Neutral (NT)",
    "ZV Film (FL)",
    "Sony FL2",
    "Sony FL3",
    "ZV Instant (IN)",
    "ZV Soft Highkey (SH)",
    "Classic Chrome",
    "Classic Neg",
    "Nostalgic Neg",
    "Astia",
    "Velvia",
    "Pro Neg Hi",
    "Pro Neg Std",
    "Provia",
    "GR Positive",
    "GR Negative",
]


def main() -> int:
    raw = SRC_ELF.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != EXPECTED_SHA256:
        raise SystemExit(f"zvc_all_sel1.elf sha256 mismatch: {sha} != {EXPECTED_SHA256}")
    if len(raw) != 40960:
        raise SystemExit(f"unexpected zvc_all_sel1.elf size: {len(raw)}")

    lines = [
        "/* Auto-generated from MIT vendor/zvc_all_sel1.elf (SHA-256 verified). */",
        "#ifndef ZVC_LOOKS_DATA_H",
        "#define ZVC_LOOKS_DATA_H",
        "",
        "#include <stdint.h>",
        "",
        "#define ZVC_LOOK_COUNT 18u",
        "#define ZVC_NAME_STRIDE 24u",
        "#define ZVC_PKT_BYTES  2048u",
        "",
        "static const char zvc_look_names[ZVC_LOOK_COUNT][ZVC_NAME_STRIDE] = {",
    ]
    for name in LOOK_NAMES:
        if len(name) >= 24:
            raise SystemExit(f"name too long: {name}")
        lines.append(f'    "{name}",')
    lines.append("};")
    lines.append("")
    lines.append("static const uint8_t zvc_look_packets[ZVC_LOOK_COUNT][ZVC_PKT_BYTES] = {")
    for idx in range(18):
        pkt = raw[0x1000 + idx * 2048 : 0x1000 + (idx + 1) * 2048]
        lines.append(f"    {{ /* slot {idx + 1}: {LOOK_NAMES[idx]} */")
        for off in range(0, 2048, 16):
            chunk = ", ".join(f"0x{b:02x}" for b in pkt[off : off + 16])
            lines.append(f"        {chunk},")
        lines.append("    },")
    lines.append("};")
    lines.append("")
    lines.append("#endif /* ZVC_LOOKS_DATA_H */")
    OUT_HDR.write_text("\n".join(lines) + "\n", encoding="ascii")
    print(f"wrote {OUT_HDR} ({OUT_HDR.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
