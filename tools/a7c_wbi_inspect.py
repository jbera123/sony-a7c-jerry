#!/usr/bin/env python3
"""100% READ-ONLY Sony ILCE-7C WBI (nflasha5) & warmboot diagnostic tool.

Strictly MIT clean-room Python stdlib.
Contains ZERO write / remount / flash operations. NEVER run ZV-E10 ud_wbi_drop.elf on ILCE-7C!
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path
from typing import Any

WBI_MAGIC = b"WBI1"
WBI_VERSION = 0x20060224
NFLASHA5_BYTES = 60 * 1024 * 1024


def inspect_wbi_header(header: bytes) -> dict[str, Any]:
    if len(header) < 32:
        raise ValueError(f"Expected >= 32 bytes for WBI header inspection, got {len(header)}")
    head = header[:512]
    magic, nsect, flag, resume_vec, ver, ssize, dsize = struct.unpack_from("<4s6I", head, 0)
    is_all_zero = all(b == 0x00 for b in head)
    is_all_ff = all(b == 0xFF for b in head)
    valid = (magic == WBI_MAGIC) and (ver == WBI_VERSION) and (nsect > 0) and (ssize in (512, 2048, 4096))
    status = "WBI_VALID" if valid else ("WBI_INVALID_ERASED" if (is_all_zero or is_all_ff) else "WBI_INVALID")
    return {
        "status": status,
        "wbi_valid": bool(valid),
        "magic": magic.decode("ascii", errors="replace"),
        "nsect": int(nsect),
        "flag": int(flag),
        "compressed": bool(flag & 1),
        "resume_vector": f"0x{resume_vec:08x}",
        "version": f"0x{ver:08x}",
        "sector_size": int(ssize),
        "data_size": int(dsize),
        "header_sha256": hashlib.sha256(head).hexdigest(),
    }


def analyze_warmboot_dmesg(dmesg_text: str) -> dict[str, Any]:
    lines = [
        ln.strip()
        for ln in dmesg_text.splitlines()
        if any(tok in ln.lower() for tok in ("wbi", "warmboot", "liro resume", "udif: resume"))
    ]
    warmboot = any("liro resume" in ln.lower() or "wbi" in ln.lower() or "warmboot" in ln.lower() for ln in lines)
    return {
        "warmboot_detected": bool(warmboot),
        "matched_lines": lines[:20],
    }


def inspect_wbi_file(path: Path, dmesg_path: Path | None = None) -> dict[str, Any]:
    raw = path.read_bytes() if path.stat().st_size <= 4096 else _read_prefix(path, 512)
    res = inspect_wbi_header(raw)
    res["source"] = str(path)
    res["file_bytes"] = int(path.stat().st_size)
    if path.stat().st_size not in (512, NFLASHA5_BYTES):
        res["size_warning"] = f"Expected 512 or {NFLASHA5_BYTES} bytes, got {path.stat().st_size}"
    if dmesg_path is not None and dmesg_path.is_file():
        res["dmesg"] = analyze_warmboot_dmesg(dmesg_path.read_text(encoding="utf-8", errors="replace"))
    if res["wbi_valid"]:
        res["guidance"] = (
            "ILCE-7C nflasha5 holds a valid WBI1 hibernation snapshot. Because a7C has no verified "
            "hardware brick-recovery channel, NEVER flash ZV-E10 ud_wbi_drop.elf onto ILCE-7C. "
            "After installing /etc/ld.so.preload + /setting/a7c_boot/*, perform a true battery-pull cold boot "
            "(>30s battery removed) or trigger Sony cold-boot invalidation (e.g. menu Reset/Initialize or USB boot fallback) "
            "before expecting /etc/ld.so.preload to execute."
        )
    else:
        res["guidance"] = "WBI header is not active (invalid/erased); next battery-pull power-on performs a cold Linux init."
    return res


def _read_prefix(path: Path, n: int) -> bytes:
    with path.open("rb") as f:
        return f.read(n)


def main() -> int:
    ap = argparse.ArgumentParser(description="Read-only Sony ILCE-7C nflasha5 WBI header & dmesg diagnostic")
    ap.add_argument("--file", required=True, type=Path, help="Local nflasha5.raw or 512B header dump")
    ap.add_argument("--dmesg", type=Path, help="Optional saved dmesg output for warmboot/liro-resume check")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args()

    report = inspect_wbi_file(args.file, args.dmesg)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"WBI Status   : {report['status']} (valid={report['wbi_valid']})")
        print(f"File         : {report['source']} ({report['file_bytes']} bytes)")
        print(f"Resume Vec   : {report['resume_vector']} | version={report['version']} | nsect={report['nsect']} | dsize={report['data_size']}")
        if "dmesg" in report:
            print(f"Warmboot Log : detected={report['dmesg']['warmboot_detected']} ({len(report['dmesg']['matched_lines'])} lines)")
        print(f"Guidance     : {report['guidance']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
