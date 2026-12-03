"""Package Mod Loader v2 for Sony ILCE-7C (a7C) FW 2.00: shim, core.bin, and mlv2.req."""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from pack_smod import extract_elf_text, fnv1a_32  # noqa: E402

SHIM_CAP = 2048
SHIM_MOVE, VIEW_MOVE = 0x1000, 0x10000
CORE_MAGIC, CORE_VERSION, CORE_MAX = 0x52434C4D, 2, 64 * 1024


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--target", choices=("a7c", "ilce_7c"), default="a7c")
    args = parser.parse_args()
    out = args.out

    SHIM_ADDR = 0x05662800
    shim_addr, shim, ssyms = extract_elf_text((out / "shim.elf").read_bytes(), expected_code_addr=SHIM_ADDR)
    if len(shim) > SHIM_CAP or shim[:4] != b"\0\0\0\0":
        raise SystemExit("shim too large or slot word not zero")
    entries = {k: ssyms[k] for k in ("ml_hook_set_root", "ml_hook_refresh", "ml_hook_open_item")}
    if not all(v & 1 and SHIM_ADDR < v < SHIM_ADDR + len(shim) for v in entries.values()):
        raise SystemExit(f"bad shim entries {entries}")
    (out / "shim.bin").write_bytes(shim)

    _, shim_b, _ = extract_elf_text((out / "shim-reloc.elf").read_bytes(), expected_code_addr=SHIM_ADDR + SHIM_MOVE)
    if len(shim_b) != len(shim):
        raise SystemExit("relocation link changed the shim size")
    relocs = []
    for off in range(0, len(shim), 4):
        a, b = struct.unpack_from("<I", shim, off)[0], struct.unpack_from("<I", shim_b, off)[0]
        if a == b:
            continue
        delta = (b - a) & 0xFFFFFFFF
        if delta == SHIM_MOVE:
            relocs.append(off)
        elif delta == VIEW_MOVE:
            relocs.append(off | (1 << 30))
        else:
            raise SystemExit(f"shim word {off:#x} differs by {delta:#x}; not a relocatable address")

    _core_addr, core, csyms = extract_elf_text((out / "core.elf").read_bytes(), expected_code_addr=0)
    init = csyms.get("core_init", 0)
    if init != 1 or len(core) > CORE_MAX:
        raise SystemExit(f"core_init must be the Thumb entry at offset 0 (got {init:#x}); size {len(core)}")
    core_bin = struct.pack("<5I", CORE_MAGIC, CORE_VERSION, len(core), fnv1a_32(core), init) + core
    (out / "core.bin").write_bytes(core_bin)

    REQ_MAGIC = 0x5132484D
    e = [entries[k] for k in ("ml_hook_set_root", "ml_hook_refresh", "ml_hook_open_item")]
    v1_builds = [(0, 0, 0)]
    request = struct.pack("<9I", REQ_MAGIC, 2, SHIM_ADDR, len(shim), *e, fnv1a_32(shim), len(v1_builds))
    request += b"".join(struct.pack("<3I", *t) for t in v1_builds) + shim
    request += struct.pack(f"<{1 + len(relocs)}I", len(relocs), *relocs)
    (out / "mlv2.req").write_bytes(request)

    info = {
        "target": "a7c",
        "shim": {
            "addr": hex(shim_addr),
            "bytes": len(shim),
            "cap": SHIM_CAP,
            "fnv1a_32": hex(fnv1a_32(shim)),
            "sha256": hashlib.sha256(shim).hexdigest(),
            "entries": {k: hex(v) for k, v in entries.items()},
            "relocs": {
                "testcmd": [hex(r) for r in relocs if not (r >> 30)],
                "view": [hex(r & 0x3FFFFFFF) for r in relocs if (r >> 30)],
            },
        },
        "core": {
            "bytes": len(core),
            "file_bytes": len(core_bin),
            "fnv1a_32": hex(fnv1a_32(core)),
            "sha256": hashlib.sha256(core_bin).hexdigest(),
        },
        "request": {
            "bytes": len(request),
            "sha256": hashlib.sha256(request).hexdigest(),
            "v1_builds": ["none"],
        },
    }
    (out / "build.json").write_text(json.dumps(info, indent=2) + "\n")
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
