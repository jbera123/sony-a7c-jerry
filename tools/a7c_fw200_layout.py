#!/usr/bin/env python3
"""Authoritative ILCE-7C FW 2.00 (39119_05.2021111501) binary & layout verifier.

Fixes the upstream bionz-x-research `a7c_layout.py` / `mlv2.h` `-0x40` PLT offset
bug on `SET_TEXT` (`0x181c44` buggy -> `0x181c84` actual) and `SET_MODE`
(`0x188b3c` buggy -> `0x188b7c` actual) by decoding the ARM PLT stubs and verifying
their exact GOT destinations in `.rel.plt` / `.dynsym`.
"""
from __future__ import annotations

import hashlib
import struct
from pathlib import Path

from elftools.elf.elffile import ELFFile

VIEWUNIFIED2_SHA256 = "1e524d4e97e6f0a1fc45e45dbbabec2f5d1a84d59d27e2d22e76f5fad73e2abe"
LIBOBJ_SHA256 = "ac07a5dfb140381bf95813a76794d83437726231a740928e590be8d4ea5dfdbd"
IM_ELF_SHA256 = "fca372d437333271f5d21c880768c02a99509bcc2629e3ba00122fb7a9f716af"
TESTCMD_SHA256 = "ebd2afaab57d26a2e3d93637768a8bb2e0fd2467f4ccbcf27707b53a64545ad5"

PLT_STUB_PREFIX = bytes.fromhex("7847c046")

CAVE = {
    "file": "libtestcmd.so",
    "file_size": 10080,
    "rx_filesz": 0x203C,
    "rx_page_end": 0x3000,
    "shim_offset": 0x2800,
    "shim_cap": 2048,
}

HOOKS = {
    "set_root": {
        "offset": 0x7FA2E0,
        "original": bytes.fromhex("044600af51b100f5c23303f52b731960"),
        "replay": bytes.fromhex("044600af51b100f5c23303f52b731960"),
        "signal": bytes.fromhex("044600af51b100f5c23303f52b731960"),
    },
    "refresh": {
        "offset": 0x7FA718,
        "original": bytes.fromhex("2de9f04f9bb006af044607f120004ff0"),
        "replay": bytes.fromhex("2de9f04f9bb006af044607f12000"),
        "signal": bytes.fromhex("2de9f04f9bb006af044607f12000"),
    },
    "open_item": {
        "offset": 0x7FACDC,
        "original": bytes.fromhex("00f5c23303f52c732de9f043"),
        "replay": bytes.fromhex("00f5c23303f52c73"),
        "signal": bytes.fromhex("00f5c23303f52c732de9"),
    },
}

RECT_PREFIX = bytes(
    [
        0x11, 0x00, 0x00, 0x00, 0x5B, 0x00, 0x42, 0x00,
        0x67, 0x00, 0x00, 0x00, 0x5B, 0x00, 0x42, 0x00,
        0xBD, 0x00, 0x00, 0x00, 0x5B, 0x00, 0x42, 0x00,
        0x13, 0x01, 0x00, 0x00, 0x5B, 0x00, 0x42, 0x00,
        0x69, 0x01, 0x00, 0x00, 0x5B, 0x00, 0x42, 0x00,
        0xBF, 0x01, 0x00, 0x00, 0x5B, 0x00, 0x42, 0x00,
    ]
)

RECT_TABLES = {
    "rect_tbl1_slot6": {"offset": 0x9FF308, "prefix_off": 0x9FF2D8},
    "rect_tbl2_slot6": {"offset": 0x9FF388, "prefix_off": 0x9FF358},
}

PLT_CONSTANTS = {
    "SET_TEXT": {
        "thumb_plt": 0x00181C84,
        "arm_plt": 0x00181C88,
        "got": 0x00B83560,
        "upstream_buggy": 0x00181C44,
        "symbol": "_ZN9GEN_Label13setTextDirectEPKc",
    },
    "SET_MODE": {
        "thumb_plt": 0x00188B7C,
        "arm_plt": 0x00188B80,
        "got": 0x00B8561C,
        "upstream_buggy": 0x00188B3C,
        "symbol": "_ZN2ux6wgtsys6Widget7setModeENS1_10WidgetModeE",
    },
}

LIBOBJ_SYMBOLS = {
    "_Znwj": {"kind": "thumb_plt", "offset": 0x001084D0, "got": 0x013CF420},
    "_ZN5EventC1Emhh": {"kind": "dynsym_thumb", "offset": 0x00898B11},
    "_ZN12EventManager4pushEP5Eventb": {"kind": "dynsym_thumb", "offset": 0x0089A0BD},
    "g_pEvtMgr": {"kind": "dynsym_data", "offset": 0x01488EA0},
}


def _ror32(v: int, r: int) -> int:
    return (v if r == 0 else ((v >> r) | (v << (32 - r)))) & 0xFFFFFFFF


def decode_arm_plt_got_target(image: bytes, arm_plt_off: int) -> int:
    """Decode `add ip, pc, #imm1; add ip, ip, #imm2; ldr pc, [ip, #imm3]!` -> GOT VA."""
    if arm_plt_off + 12 > len(image):
        raise ValueError(f"ARM PLT offset 0x{arm_plt_off:x} out of bounds")
    w1, w2, w3 = struct.unpack_from("<3I", image, arm_plt_off)
    if (w1 & 0xFFF0F000) != 0xE280C000 or (w2 & 0xFFF0F000) != 0xE280C000 or (w3 & 0xFFFFF000) != 0xE5BCF000:
        raise ValueError(
            f"Unexpected ARM PLT instructions at 0x{arm_plt_off:x}: "
            f"{w1:08x} {w2:08x} {w3:08x}"
        )
    imm1 = _ror32(w1 & 0xFF, ((w1 >> 8) & 0xF) * 2)
    imm2 = _ror32(w2 & 0xFF, ((w2 >> 8) & 0xF) * 2)
    imm3 = w3 & 0xFFF
    return (arm_plt_off + 8 + imm1 + imm2 + imm3) & 0xFFFFFFFF


def verify_viewunified2(image: bytes, expect_sha256: str | None = VIEWUNIFIED2_SHA256) -> dict:
    """Fail-closed verification of viewUnified2.so hooks, PLT entries, and 7th-tab slots."""
    if expect_sha256 is not None:
        got = hashlib.sha256(image).hexdigest()
        if got != expect_sha256:
            raise ValueError(f"viewUnified2.so SHA-256 {got} != expected {expect_sha256}")

    out: dict = {}
    for name, row in HOOKS.items():
        off = row["offset"]
        orig = row["original"]
        sig = row["signal"]
        at = image[off : off + len(orig)]
        if at != orig:
            raise ValueError(f"{name}: bytes at +0x{off:x} are {at.hex()}, expected {orig.hex()}")
        hits = []
        pos = 0
        while True:
            idx = image.find(sig, pos)
            if idx < 0:
                break
            hits.append(idx)
            pos = idx + 1
        if hits != [off]:
            raise ValueError(f"{name}: signature occurs at {[hex(h) for h in hits]}, expected only 0x{off:x}")
        out[name] = {"offset": off}

    for name, row in PLT_CONSTANTS.items():
        t_off = row["thumb_plt"]
        stub = image[t_off : t_off + 4]
        if stub != PLT_STUB_PREFIX:
            raise ValueError(f"{name}: +0x{t_off:x} is {stub.hex()}, expected Thumb PLT {PLT_STUB_PREFIX.hex()}")
        got_va = decode_arm_plt_got_target(image, t_off + 4)
        if got_va != row["got"]:
            raise ValueError(f"{name}: PLT @ +0x{t_off:x} resolves GOT 0x{got_va:08x}, expected 0x{row['got']:08x}")
        out[name] = {"offset": t_off, "got": got_va, "symbol": row["symbol"]}

    prefix_hits = []
    pos = 0
    while True:
        idx = image.find(RECT_PREFIX, pos)
        if idx < 0:
            break
        prefix_hits.append(idx)
        pos = idx + 1
    want_prefixes = [RECT_TABLES["rect_tbl1_slot6"]["prefix_off"], RECT_TABLES["rect_tbl2_slot6"]["prefix_off"]]
    if prefix_hits != want_prefixes:
        raise ValueError(f"rect_prefix hits {[hex(h) for h in prefix_hits]} != {[hex(h) for h in want_prefixes]}")

    for name, row in RECT_TABLES.items():
        off = row["offset"]
        slot = image[off : off + 8]
        if slot != b"\x00" * 8:
            raise ValueError(f"{name}: +0x{off:x} is {slot.hex()}, expected 8 zero bytes")
        out[name] = {"offset": off}

    return out


def verify_all_bins(bins_dir: Path) -> dict:
    """Verify all 4 core ILCE-7C FW 2.00 ELF binaries extracted into bins_dir."""
    expected = {
        "viewUnified2.so": VIEWUNIFIED2_SHA256,
        "libObj.so": LIBOBJ_SHA256,
        "im.elf": IM_ELF_SHA256,
        "libtestcmd.so": TESTCMD_SHA256,
    }
    for fname, exp_sha in expected.items():
        fpath = bins_dir / fname
        if not fpath.is_file():
            raise FileNotFoundError(f"Missing extracted binary: {fpath}")
        got_sha = hashlib.sha256(fpath.read_bytes()).hexdigest()
        if got_sha != exp_sha:
            raise ValueError(f"FAIL-CLOSED: {fname} SHA-256 {got_sha} != expected {exp_sha}")

    vu2_bytes = (bins_dir / "viewUnified2.so").read_bytes()
    vu2_info = verify_viewunified2(vu2_bytes, expect_sha256=VIEWUNIFIED2_SHA256)

    testcmd_bytes = (bins_dir / "libtestcmd.so").read_bytes()
    if len(testcmd_bytes) != CAVE["file_size"]:
        raise ValueError(f"libtestcmd.so size {len(testcmd_bytes)} != {CAVE['file_size']}")
    cave_slice = testcmd_bytes[CAVE["shim_offset"] : CAVE["rx_page_end"]]
    if cave_slice != b"\x00" * len(cave_slice):
        raise ValueError("libtestcmd.so shim cave [0x2800:0x3000] is NOT zero-padded")

    libobj_path = bins_dir / "libObj.so"
    libobj_bytes = libobj_path.read_bytes()
    znwj_off = LIBOBJ_SYMBOLS["_Znwj"]["offset"]
    if libobj_bytes[znwj_off : znwj_off + 4] != PLT_STUB_PREFIX:
        raise ValueError(f"libObj.so _Znwj PLT @ +0x{znwj_off:x} missing Thumb stub")
    znwj_got = decode_arm_plt_got_target(libobj_bytes, znwj_off + 4)
    if znwj_got != LIBOBJ_SYMBOLS["_Znwj"]["got"]:
        raise ValueError(f"libObj.so _Znwj GOT 0x{znwj_got:08x} != 0x{LIBOBJ_SYMBOLS['_Znwj']['got']:08x}")

    with libobj_path.open("rb") as fh:
        elf = ELFFile(fh)
        dynsym = elf.get_section_by_name(".dynsym")
        found = {s.name: s["st_value"] for s in dynsym.iter_symbols() if s.name in LIBOBJ_SYMBOLS}
        for sym_name in ("_ZN5EventC1Emhh", "_ZN12EventManager4pushEP5Eventb", "g_pEvtMgr"):
            if found.get(sym_name) != LIBOBJ_SYMBOLS[sym_name]["offset"]:
                raise ValueError(
                    f"libObj.so symbol {sym_name} = {hex(found.get(sym_name, 0))}, "
                    f"expected {hex(LIBOBJ_SYMBOLS[sym_name]['offset'])}"
                )

    return {
        "viewUnified2": {k: hex(v["offset"]) for k, v in vu2_info.items()},
        "libtestcmd_cave_zero": True,
        "libObj_symbols": {k: hex(v["offset"]) for k, v in LIBOBJ_SYMBOLS.items()},
    }
