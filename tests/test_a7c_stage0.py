#!/usr/bin/env python3
"""Offline unit tests for tools/a7c_stage0.py (no camera or USB required)."""
from __future__ import annotations

import argparse
import struct
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import a7c_fw200_layout as fw200  # noqa: E402
import a7c_stage0 as s0  # noqa: E402


class _FakeCamera:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []
        self.dev = self

    def sendSenserPacket(self, pfunc, payload, sink=None):
        self.calls.append((pfunc, payload))
        return self._responses.pop(0)


class TestFirmwareAndGuardrails(unittest.TestCase):
    def test_verify_a7c_firmware_twice_accepts_exact_and_newline(self):
        cam = _FakeCamera([(0, b"39119_05.2021111501"), (1, b"39119_05.2021111501\n")])
        self.assertEqual(s0.verify_a7c_firmware_twice(cam), b"39119_05.2021111501")
        self.assertEqual(len(cam.calls), 2)

    def test_verify_a7c_firmware_twice_rejects_wrong_version(self):
        cam = _FakeCamera([(0, b"30110_05.2025031501"), (0, b"30110_05.2025031501")])
        with self.assertRaises(RuntimeError):
            s0.verify_a7c_firmware_twice(cam)

    def test_verify_a7c_firmware_twice_rejects_mismatch_on_second_read(self):
        cam = _FakeCamera([(0, b"39119_05.2021111501"), (0, b"39119_06.2022010101")])
        with self.assertRaises(RuntimeError):
            s0.verify_a7c_firmware_twice(cam)

    def test_readonly_shell_guardrail_blocks_unsafe_commands(self):
        for bad in (
            "echo hi > /tmp_bt/x",
            "rm -rf /setting/zvc",
            "mount -o remount,rw /usr",
            "dd if=/dev/mem of=/tmp_bt/x bs=1 count=4",
            "cat /dev/stream",
            "insmod /tmp_bt/x.ko",
            "cp /a /b",
        ):
            with self.assertRaises(ValueError, msg=f"Should block: {bad}"):
                s0.validate_readonly_command(bad)

        for good in (
            "busybox cat /proc/partitions",
            "ls -la /etc/ld.so.preload /setting /setting/zvc /tmp /tmp_bt 2>&1",
            'dmesg | grep -i -E "wbi|warm|liro|backup" 2>&1',
        ):
            s0.validate_readonly_command(good)

    def test_preflight_returns_2_when_session_callback_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            args = argparse.Namespace(out_dir=td, usb_backend="libusb0")
            with mock.patch.object(s0, "_open_senser_session", return_value=None):
                rc = s0.cmd_preflight(args)
            self.assertEqual(rc, 2)


class TestGeometryValidation(unittest.TestCase):
    def _sample_proc_and_sysfs(self):
        rows = [
            ("nflasha", 179, 0, 0, 1908736 * 2, 0),  # 1864 MiB in 512B sectors
            ("nflashaB0", 179, 8, 0, 8192, 0),
            ("nflashaB1", 179, 16, 0, 8192, 0),
            ("nflasha2", 179, 2, 4096, 40960, 0),
            ("nflasha3", 179, 3, 45056, 131072, 0),
            ("nflasha5", 179, 5, 180224, 122880, 0),
            ("nflasha7", 179, 7, 303104, 131072, 0),
            ("nflasha15", 179, 15, 434176, 524288, 0),
        ]
        proc_lines = ["major minor  #blocks  name", ""]
        sysfs_lines = []
        for name, maj, mino, start_sec, size_sec, ro in rows:
            proc_lines.append(f"{maj:4d} {mino:5d} {size_sec // 2:10d} {name}")
            sysfs_lines.append(f"DEVICE:/sys/class/block/{name}")
            sysfs_lines.append(f"FIELD:dev\n{maj}:{mino}")
            sysfs_lines.append(f"FIELD:size\n{size_sec}")
            if not name.startswith("nflashaB") and name != "nflasha":
                sysfs_lines.append(f"FIELD:start\n{start_sec}")
            sysfs_lines.append(f"FIELD:ro\n{ro}")
        return "\n".join(proc_lines), "\n".join(sysfs_lines)

    def test_valid_a7c_geometry(self):
        proc, sysfs = self._sample_proc_and_sysfs()
        geom = s0.validate_a7c_emmc_geometry(proc, sysfs)
        self.assertEqual(geom["areas"]["nflashaB0"], 4 * 1024 * 1024)
        self.assertEqual(geom["areas"]["nflasha5"], 60 * 1024 * 1024)
        self.assertEqual(geom["partitions"]["nflasha15"]["size"], 524288 * 512)

    def test_reject_mismatched_size(self):
        proc, sysfs = self._sample_proc_and_sysfs()
        proc = proc.replace("     61440 nflasha5", "     32768 nflasha5")
        with self.assertRaises(ValueError):
            s0.validate_a7c_emmc_geometry(proc, sysfs)


def _build_synthetic_fat16(files: dict[str, bytes]) -> bytes:
    """Build a minimal valid FAT16 image with 512B sectors, 1 sector/cluster, root dir."""
    bps = 512
    spc = 1
    res = 1
    nfat = 1
    spf = 4
    nroot = 16  # 16 * 32 = 512 bytes = 1 sector
    tot_sectors = 256
    img = bytearray(tot_sectors * bps)
    struct.pack_into("<3s8sHBHBHHBHHHII", img, 0, b"\xeb\x3c\x90", b"MSDOS5.0", bps, spc, res, nfat, nroot, tot_sectors, 0xF8, spf, 1, 1, 0, 0)
    fat_off = res * bps
    root_off = (res + nfat * spf) * bps
    data_off = root_off + nroot * 32

    struct.pack_into("<HH", img, fat_off, 0xFFF8, 0xFFFF)
    next_clus = 2
    root_idx = 0
    for name, data in files.items():
        base, _, ext = name.upper().partition(".")
        s_name = base.ljust(8)[:8].encode("ascii")
        s_ext = ext.ljust(3)[:3].encode("ascii")
        first_clus = next_clus
        nclus = max(1, (len(data) + bps - 1) // bps)
        for i in range(nclus):
            c = first_clus + i
            chunk = data[i * bps : (i + 1) * bps]
            c_off = data_off + (c - 2) * bps
            img[c_off : c_off + len(chunk)] = chunk
            struct.pack_into("<H", img, fat_off + c * 2, 0xFFFF if i == nclus - 1 else c + 1)
        next_clus += nclus
        struct.pack_into("<8s3sB10sHHHI", img, root_off + root_idx * 32, s_name, s_ext, 0x20, b"\x00" * 10, 0, 0, first_clus, len(data))
        root_idx += 1
    return bytes(img)


def _build_synthetic_ext2(long_payload: bytes, symlink_target: str) -> bytes:
    """Build a minimal 1 KiB-block ext2 image exercising indirect blocks (i_block[12]) and symlinks."""
    bs = 1024
    nblocks = 64
    img = bytearray(nblocks * bs)
    # Superblock at offset 1024 (block 1)
    struct.pack_into("<IIIIIII", img, 1024, 16, nblocks, 0, 10, 10, 1, 0)  # inodes=16, blocks=64, first_data=1, log_bs=0
    struct.pack_into("<II", img, 1024 + 32, nblocks, nblocks)  # blocks_per_group=64
    struct.pack_into("<I", img, 1024 + 40, 16)  # inodes_per_group=16
    struct.pack_into("<H", img, 1024 + 56, 0xEF53)
    struct.pack_into("<I", img, 1024 + 76, 1)  # rev_level=1
    struct.pack_into("<H", img, 1024 + 88, 128)  # inode_size=128

    # BGDT at block 2 -> inode table starts at block 3 (inodes 1..16 occupy blocks 3..4)
    struct.pack_into("<III", img, 2 * bs, 0, 0, 3)

    def write_inode(ino: int, mode: int, size: int, blocks_512: int, ptrs: list[int], raw_iblock: bytes | None = None):
        off = 3 * bs + (ino - 1) * 128
        struct.pack_into("<HHI", img, off, mode, 0, size)
        struct.pack_into("<HI", img, off + 26, 1, blocks_512)
        if raw_iblock is not None:
            img[off + 40 : off + 40 + len(raw_iblock)] = raw_iblock
        else:
            for i, p in enumerate(ptrs[:15]):
                struct.pack_into("<I", img, off + 40 + i * 4, p)

    # Root dir (inode 2) -> data block 5
    dir_entries = [
        (2, 12, 1, 2, b"."),
        (11, 12, 3, 2, b"lib"),
        (12, 1000, 8, 7, b"alias.so"),
    ]
    pos = 5 * bs
    for ino, rec_len, nlen, ft, nm in dir_entries:
        struct.pack_into("<IHBB", img, pos, ino, rec_len, nlen, ft)
        img[pos + 8 : pos + 8 + nlen] = nm
        pos += rec_len
    write_inode(2, s0.Ext2Reader.S_IFDIR | 0o755, bs, 2, [5])

    # /lib dir (inode 11) -> data block 6
    lib_entries = [
        (11, 12, 1, 2, b"."),
        (13, 1012, 8, 1, b"real.bin"),
    ]
    pos = 6 * bs
    for ino, rec_len, nlen, ft, nm in lib_entries:
        struct.pack_into("<IHBB", img, pos, ino, rec_len, nlen, ft)
        img[pos + 8 : pos + 8 + nlen] = nm
        pos += rec_len
    write_inode(11, s0.Ext2Reader.S_IFDIR | 0o755, bs, 2, [6])

    # Fast symlink /alias.so (inode 12) -> symlink_target
    sym_bytes = symlink_target.encode("ascii")
    write_inode(12, s0.Ext2Reader.S_IFLNK | 0o777, len(sym_bytes), 0, [], raw_iblock=sym_bytes)

    # Multi-block file /lib/real.bin (inode 13) using 12 direct blocks + 1 indirect block (block 22)
    n_file_blocks = (len(long_payload) + bs - 1) // bs
    assert n_file_blocks > 12
    ptrs = [0] * 15
    data_blk = 10
    for i in range(12):
        ptrs[i] = data_blk
        chunk = long_payload[i * bs : (i + 1) * bs]
        img[data_blk * bs : data_blk * bs + len(chunk)] = chunk
        data_blk += 1
    ind_blk = 25
    ptrs[12] = ind_blk
    for j in range(n_file_blocks - 12):
        blk = 26 + j
        chunk = long_payload[(12 + j) * bs : (13 + j) * bs]
        img[blk * bs : blk * bs + len(chunk)] = chunk
        struct.pack_into("<I", img, ind_blk * bs + j * 4, blk)
    write_inode(13, s0.Ext2Reader.S_IFREG | 0o644, len(long_payload), n_file_blocks * 2, ptrs)
    return bytes(img)


class TestSonyImageReaders(unittest.TestCase):
    def test_sony82461_fat16_and_ext2_indirect_symlink(self):
        fat = _build_synthetic_fat16({"BACKUP.BIN": b"BKUP1234", "AV-CAM.BIN": b"\x00\x00\x00\x00ORIL_OK"})
        long_blob = bytes((i * 17) & 0xFF for i in range(14 * 1024 + 123))
        ext2 = _build_synthetic_ext2(long_blob, "lib/real.bin")

        p2_start = 0x1000
        p15_start = p2_start + len(fat)
        whole = bytearray(p15_start + len(ext2))
        whole[0:8] = b"82461.00"
        struct.pack_into("<IIII", whole, 0x20 + 16 * 1, p2_start, len(fat), 0, 0xFFFFFFFF)  # part 2
        struct.pack_into("<IIII", whole, 0x20 + 16 * 14, p15_start, len(ext2), 0, 0xFFFFFFFF)  # part 15
        whole[p2_start : p2_start + len(fat)] = fat
        whole[p15_start : p15_start + len(ext2)] = ext2

        bio = BytesIO(bytes(whole))
        tbl = s0.Sony82461(bio)
        self.assertEqual(tbl.parts[2][0], p2_start)
        self.assertEqual(tbl.parts[15][0], p15_start)
        self.assertEqual(tbl.part_for_offset(p15_start + 100), [15])

        fat_reader = s0.Fat16Reader(bio, tbl.parts[2][0])
        self.assertEqual(fat_reader.read_file("BACKUP.BIN"), b"BKUP1234")
        self.assertEqual(fat_reader.read_file("av-cam.bin"), b"\x00\x00\x00\x00ORIL_OK")

        ext2_reader = s0.Ext2Reader(bio, tbl.parts[15][0])
        self.assertEqual(ext2_reader.read_file("lib/real.bin"), long_blob)
        self.assertEqual(ext2_reader.read_file("alias.so"), long_blob)


class TestRealA7CFw200Layout(unittest.TestCase):
    BINS_DIR = ROOT / ".lab" / "bins"

    def test_extracted_bins_pass_verified_layout_and_reject_upstream_bug(self):
        if not (self.BINS_DIR / "viewUnified2.so").is_file():
            self.skipTest(".lab/bins not extracted yet")
        res = fw200.verify_all_bins(self.BINS_DIR)
        self.assertEqual(res["viewUnified2"]["SET_TEXT"], "0x181c84")
        self.assertEqual(res["viewUnified2"]["SET_MODE"], "0x188b7c")
        self.assertTrue(res["libtestcmd_cave_zero"])

        vu2 = (self.BINS_DIR / "viewUnified2.so").read_bytes()
        # Upstream buggy offsets (0x181c44 / 0x188b3c) must NOT decode as Thumb PLT stubs
        for name, row in fw200.PLT_CONSTANTS.items():
            buggy = row["upstream_buggy"]
            self.assertNotEqual(vu2[buggy : buggy + 4], fw200.PLT_STUB_PREFIX, f"{name} buggy offset matched unexpectedly")

        # Tampering hook bytes must fail closed
        tampered = bytearray(vu2)
        off = fw200.HOOKS["set_root"]["offset"]
        tampered[off : off + 2] = b"\x00\x00"
        with self.assertRaises(ValueError):
            fw200.verify_viewunified2(bytes(tampered), expect_sha256=None)


if __name__ == "__main__":
    unittest.main()
