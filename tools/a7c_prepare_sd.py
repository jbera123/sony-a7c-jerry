#!/usr/bin/env python3
"""Stage 2.3 SD card tree & compact MBR+exFAT test-image builder for Sony ILCE-7C FW 2.00.

MIT License - strictly clean-room Python stdlib + project artifact locks.
NEVER modifies any camera partitions or release/beta-stage1-ram/.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import a7c_stage1_ram_deploy as s1  # noqa: E402

SECTOR = 512
SPC_SHIFT = 3  # 8 sectors/cluster = 4096 bytes/cluster
SPC = 1 << SPC_SHIFT
CLUS_BYTES = SECTOR * SPC
EXFAT_EOC = 0xFFFFFFFF


def _exfat_name_hash(name: str) -> int:
    h = 0
    for b in name.upper().encode("utf-16le"):
        h = (((h & 1) << 15) | (h >> 1)) + b
        h &= 0xFFFF
    return h


def _exfat_checksum_entry(raw_set: bytes) -> int:
    s = 0
    for idx, b in enumerate(raw_set):
        if idx in (2, 3):
            continue
        s = (((s & 1) << 15) | (s >> 1)) + b
        s &= 0xFFFF
    return s


def _exfat_entry_set(name: str, is_dir: bool, first_cluster: int, size: int, no_fat_chain: bool = False) -> bytes:
    u16 = name.encode("utf-16le")
    n_chars = len(u16) // 2
    n_name_ents = max(1, (n_chars + 14) // 15)
    sec_count = 1 + n_name_ents
    attr = 0x10 if is_dir else 0x20
    flags = 0x03 if no_fat_chain else 0x01
    nhash = _exfat_name_hash(name)

    buf = bytearray((1 + sec_count) * 32)
    struct.pack_into("<BBHHI", buf, 0, 0x85, sec_count, 0, attr, 0)
    struct.pack_into("<BBBBHHQIIQ", buf, 32, 0xC0, flags, 0, n_chars, nhash, 0, size, 0, first_cluster, size)
    for i in range(n_name_ents):
        off = (2 + i) * 32
        buf[off] = 0xC1
        buf[off + 1] = 0
        chunk = u16[i * 30 : (i + 1) * 30]
        buf[off + 2 : off + 2 + len(chunk)] = chunk
    csum = _exfat_checksum_entry(bytes(buf))
    struct.pack_into("<H", buf, 2, csum)
    return bytes(buf)


def _boot_checksum(sectors_0_to_10: bytes) -> int:
    s = 0
    for idx, b in enumerate(sectors_0_to_10):
        if idx in (106, 107, 112):
            continue
        s = (((s & 1) << 31) | (s >> 1)) + b
        s &= 0xFFFFFFFF
    return s


def _load_verified_sd_payload(
    *,
    with_zvc: list[Path] | None = None,
    with_a7c_off: bool = False,
    corrupt_mod: bool = False,
) -> dict[str, dict[str, bytes] | bytes]:
    loaded = {spec.rel_src: data for spec, data in s1.load_and_verify_local_artifacts(ROOT)}
    a7c_boot_files: dict[str, bytes] = {
        "core.bin": loaded[".lab/builds/mlv2-a7c/core.bin"],
        "mlv2.req": loaded[".lab/builds/mlv2-a7c/mlv2.req"],
        "mlv2_guard": loaded[".lab/builds/mlv2-a7c/mlv2_guard_compact.elf"],
        "zvc_fl4.ko": loaded["refs/a7c-look-picker/vendor/zvc_fl4.ko"],
    }
    mtf_bytes = loaded[".lab/builds/mtf-a7c/MenuTouchFull.mod"]
    lp_bytes = loaded[".lab/builds/look-a7c/LookPicker.mod"]
    if corrupt_mod:
        lp_bytes = bytearray(lp_bytes)
        lp_bytes[0:4] = b"BAD!"
        lp_bytes = bytes(lp_bytes)

    mods_files: dict[str, bytes] = {
        "MenuTouchFull.mod": mtf_bytes,
        "LookPicker.mod": lp_bytes,
    }
    tree: dict[str, dict[str, bytes] | bytes] = {
        "a7c_boot": a7c_boot_files,
        "mods": mods_files,
    }
    if with_zvc:
        zvc_files: dict[str, bytes] = {}
        for zp in with_zvc:
            zvc_files[zp.name] = zp.read_bytes()
        tree["ZVC"] = zvc_files
    if with_a7c_off:
        tree["A7C_OFF"] = b""
    return tree


def build_sd_directory(
    out_dir: Path,
    *,
    with_zvc: list[Path] | None = None,
    with_a7c_off: bool = False,
    corrupt_mod: bool = False,
) -> dict[str, str]:
    tree = _load_verified_sd_payload(
        with_zvc=with_zvc,
        with_a7c_off=with_a7c_off,
        corrupt_mod=corrupt_mod,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, str] = {}
    for name, item in tree.items():
        if isinstance(item, dict):
            sub = out_dir / name
            sub.mkdir(parents=True, exist_ok=True)
            for fname, data in item.items():
                fp = sub / fname
                fp.write_bytes(data)
                written[f"{name}/{fname}"] = hashlib.sha256(data).hexdigest()[:16]
        else:
            fp = out_dir / name
            fp.write_bytes(item)
            written[name] = hashlib.sha256(item).hexdigest()[:16]
    return written


def build_compact_exfat_image(
    out_img: Path,
    *,
    with_zvc: list[Path] | None = None,
    with_a7c_off: bool = False,
    corrupt_mod: bool = False,
    total_kib: int = 512,
) -> tuple[int, dict[str, int]]:
    """Build a compact MBR+exFAT raw block image matching zvc_sd.h & a7c_sd_fs.h."""
    if total_kib < 384:
        raise ValueError("total_kib must be >= 384 KiB to fit Stage 2.3 core + mods")
    tree = _load_verified_sd_payload(
        with_zvc=with_zvc,
        with_a7c_off=with_a7c_off,
        corrupt_mod=corrupt_mod,
    )

    total_sectors = (total_kib * 1024) // SECTOR
    part_lba = 64
    part_sectors = total_sectors - part_lba
    fat_off = 24
    fat_len = 8
    heap_off = fat_off + fat_len
    clu_cnt = (part_sectors - heap_off) // SPC
    if clu_cnt < 32:
        raise ValueError("Image too small for exFAT heap clusters")

    img = bytearray(total_sectors * SECTOR)

    # 1. Protective MBR partition #1 (type 0x07 exFAT)
    struct.pack_into("<16s", img, 446, struct.pack("<B3sB3sII", 0x00, b"\x00\x00\x00", 0x07, b"\x00\x00\x00", part_lba, part_sectors))
    struct.pack_into("<H", img, 510, 0xAA55)

    fat = {0: 0xFFFFFFF8, 1: EXFAT_EOC}
    next_clu = [2]
    data_map: dict[int, bytearray] = {}

    def alloc_chain(nbytes: int) -> int:
        n_clus = max(1, (nbytes + CLUS_BYTES - 1) // CLUS_BYTES)
        if next_clu[0] + n_clus - 2 > clu_cnt:
            raise ValueError(f"exFAT image full (need {n_clus} clusters at {next_clu[0]}, cap={clu_cnt})")
        first = next_clu[0]
        for i in range(n_clus):
            fat[first + i] = first + i + 1 if i < n_clus - 1 else EXFAT_EOC
            data_map[first + i] = bytearray(CLUS_BYTES)
        next_clu[0] += n_clus
        return first

    def write_chain(first: int, raw: bytes) -> None:
        c = first
        off = 0
        while off < len(raw):
            chunk = raw[off : off + CLUS_BYTES]
            data_map[c][: len(chunk)] = chunk
            off += len(chunk)
            c = fat[c]

    bitmap_clu = alloc_chain((clu_cnt + 7) // 8)
    upcase_clu = alloc_chain(4)
    write_chain(upcase_clu, b"\x00\x00\x00\x00")
    root_clu = alloc_chain(CLUS_BYTES)

    root_dir = bytearray()
    root_dir += struct.pack("<BBH28s", 0x83, 6, 0, "A7C_SD".encode("utf-16le").ljust(22, b"\x00"))
    root_dir += struct.pack("<B19sIQ", 0x81, b"\x00" * 19, bitmap_clu, (clu_cnt + 7) // 8)
    root_dir += struct.pack("<B3sI12sIQ", 0x82, b"\x00" * 3, 0, b"\x00" * 12, upcase_clu, 4)

    sizes_out: dict[str, int] = {}
    for name, item in tree.items():
        if isinstance(item, dict):
            sub_dir = bytearray()
            for fname, fdata in item.items():
                fc = alloc_chain(len(fdata))
                write_chain(fc, fdata)
                sub_dir += _exfat_entry_set(fname, False, fc, len(fdata), no_fat_chain=False)
                sizes_out[f"{name}/{fname}"] = len(fdata)
            dc = alloc_chain(len(sub_dir))
            write_chain(dc, bytes(sub_dir))
            root_dir += _exfat_entry_set(name, True, dc, len(sub_dir), no_fat_chain=False)
        else:
            fc = alloc_chain(len(item))
            if item:
                write_chain(fc, item)
            root_dir += _exfat_entry_set(name, False, fc, len(item), no_fat_chain=False)
            sizes_out[name] = len(item)

    if len(root_dir) > CLUS_BYTES:
        raise ValueError("Root directory exceeds 1 cluster")
    write_chain(root_clu, bytes(root_dir))

    # Populate allocation bitmap for clusters 2 .. next_clu[0]-1
    bm_bytes = bytearray((clu_cnt + 7) // 8)
    for clu in range(2, next_clu[0]):
        idx = clu - 2
        bm_bytes[idx // 8] |= 1 << (idx % 8)
    write_chain(bitmap_clu, bytes(bm_bytes))

    # 2. Write exFAT VBR (sectors 0..11 inside partition)
    part_off = part_lba * SECTOR
    img[part_off : part_off + 3] = b"\xEB\x76\x90"
    img[part_off + 3 : part_off + 11] = b"EXFAT   "
    struct.pack_into(
        "<QQIIIIIIHHBBB",
        img,
        part_off + 64,
        part_lba,
        part_sectors,
        fat_off,
        fat_len,
        heap_off,
        clu_cnt,
        root_clu,
        0x20261204,
        0x0100,
        0,
        9,
        SPC_SHIFT,
        1,
    )
    img[part_off + 111] = 0x80
    img[part_off + 112] = 0xFF
    struct.pack_into("<H", img, part_off + 510, 0xAA55)
    for ext in (9, 10):
        struct.pack_into("<H", img, part_off + ext * SECTOR + 510, 0xAA55)
    csum = _boot_checksum(bytes(img[part_off : part_off + 11 * SECTOR]))
    csum_sec = struct.pack("<I", csum) * (SECTOR // 4)
    img[part_off + 11 * SECTOR : part_off + 12 * SECTOR] = csum_sec
    img[part_off + 12 * SECTOR : part_off + 24 * SECTOR] = img[part_off : part_off + 12 * SECTOR]

    # 3. Write FAT
    fat_off_bytes = part_off + fat_off * SECTOR
    for idx, nxt in fat.items():
        struct.pack_into("<I", img, fat_off_bytes + idx * 4, nxt)

    # 4. Write Cluster Heap
    heap_off_bytes = part_off + heap_off * SECTOR
    for clu, cbytes in data_map.items():
        pos = heap_off_bytes + (clu - 2) * CLUS_BYTES
        img[pos : pos + CLUS_BYTES] = cbytes

    out_img.parent.mkdir(parents=True, exist_ok=True)
    out_img.write_bytes(bytes(img))
    return len(img), sizes_out


def main() -> int:
    ap = argparse.ArgumentParser(description="Prepare SD card files or compact MBR+exFAT test image for Stage 2.3")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_dir = sub.add_parser("dir", help="Populate an SD card root directory with /a7c_boot/ and /mods/")
    p_dir.add_argument("--out", required=True, type=Path)
    p_dir.add_argument("--with-zvc", type=Path, action="append", default=[])
    p_dir.add_argument("--with-a7c-off", action="store_true")
    p_dir.add_argument("--corrupt-mod", action="store_true")

    p_img = sub.add_parser("exfat-img", help="Build compact MBR+exFAT image for QEMU/Unicorn cold-boot tests")
    p_img.add_argument("--out", required=True, type=Path)
    p_img.add_argument("--with-zvc", type=Path, action="append", default=[])
    p_img.add_argument("--with-a7c-off", action="store_true")
    p_img.add_argument("--corrupt-mod", action="store_true")
    p_img.add_argument("--total-kib", type=int, default=512)

    args = ap.parse_args()
    if args.cmd == "dir":
        written = build_sd_directory(
            args.out,
            with_zvc=args.with_zvc,
            with_a7c_off=args.with_a7c_off,
            corrupt_mod=args.corrupt_mod,
        )
        print(f"Prepared SD dir {args.out} ({len(written)} files):")
        for k, h in sorted(written.items()):
            print(f"  {k}: sha256={h}...")
        return 0

    total_bytes, sizes = build_compact_exfat_image(
        args.out,
        with_zvc=args.with_zvc,
        with_a7c_off=args.with_a7c_off,
        corrupt_mod=args.corrupt_mod,
        total_kib=args.total_kib,
    )
    print(f"Wrote {args.out} ({total_bytes} bytes, {len(sizes)} files):")
    for k, sz in sorted(sizes.items()):
        print(f"  {k}: {sz} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
