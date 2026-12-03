#!/usr/bin/env python3
"""Sony ILCE-7C (FW 2.00 / 39119_05.2021111501) Stage 0 read-only preflight, backup, and extractor.

Strictly MIT-compatible dependencies only:
  - Python stdlib
  - refs/Sony-PMCA-RE (MIT)
  - refs/zv-e10-toolkit/linux/host/zve10_senser.py (MIT)
  - refs/bionz-x-research/tools/native_camera/mlv2/a7c_layout.py (MIT)
  - refs/bionz-x-research/emulators/qemu-a7c/tools/wbi.py (MIT-derived WBI reader)

Camera safety invariants:
  - ZERO writes to flash, /setting, /usr, or /tmp_bt RAM.
  - Only uses Sony FileControl READ (0xFF01, subcmd=2) and read-only service shell queries.
  - Enforces double /version.txt verification == b"39119_05.2021111501" (fail-closed).
"""
from __future__ import annotations

import argparse
import ctypes.util
import hashlib
import json
import os
import posixpath
import re
import shutil
import struct
import sys
import time
from io import BytesIO
from pathlib import Path
from typing import BinaryIO

ROOT = Path(__file__).resolve().parents[1]
PMCA_DIR = ROOT / "refs" / "Sony-PMCA-RE"
TOOLKIT_HOST_DIR = ROOT / "refs" / "zv-e10-toolkit" / "linux" / "host"
MLV2_DIR = ROOT / "refs" / "bionz-x-research" / "tools" / "native_camera" / "mlv2"
QEMU_A7C_TOOLS_DIR = ROOT / "refs" / "bionz-x-research" / "emulators" / "qemu-a7c" / "tools"

EXPECTED_VERSION_STR = "39119_05.2021111501"
EXPECTED_VERSION_BYTES = b"39119_05.2021111501"
EXPECTED_KERNEL_SUBSTR = "3.0.27_nl-rt106"

FILE_CONTROL = 0xFF01
FILE_CONTROL_READ = 2
TERMINAL_OUTPUT_LIMIT = 512 * 1024

EXCLUDED_DEVICES = {"nflasha23", "/dev/nflasha23"}
REQUIRED_AREAS = {
    "nflashaB0": 4 * 1024 * 1024,
    "nflashaB1": 4 * 1024 * 1024,
    "nflasha5": 60 * 1024 * 1024,
}
REQUIRED_PARTITIONS = ("nflasha2", "nflasha3", "nflasha5", "nflasha7", "nflasha15")
READONLY_PART_NUMS = {1, 3, 5, 7, 15}

VIEWUNIFIED2_SHA256 = "1e524d4e97e6f0a1fc45e45dbbabec2f5d1a84d59d27e2d22e76f5fad73e2abe"
LIBOBJ_SHA256 = "ac07a5dfb140381bf95813a76794d83437726231a740928e590be8d4ea5dfdbd"
IM_ELF_SHA256 = "fca372d437333271f5d21c880768c02a99509bcc2629e3ba00122fb7a9f716af"
TESTCMD_SHA256 = "ebd2afaab57d26a2e3d93637768a8bb2e0fd2467f4ccbcf27707b53a64545ad5"

FORBIDDEN_CMD_PATTERNS = (
    re.compile(r"(?:^|[^0-9])>+"),
    re.compile(r"\brm\b"),
    re.compile(r"\bmv\b"),
    re.compile(r"\bcp\b"),
    re.compile(r"\bmkdir\b"),
    re.compile(r"\btouch\b"),
    re.compile(r"\btee\b"),
    re.compile(r"\bdd\b"),
    re.compile(r"\bof="),
    re.compile(r"\bmount\b"),
    re.compile(r"\bumount\b"),
    re.compile(r"\binsmod\b"),
    re.compile(r"\brmmod\b"),
    re.compile(r"\bmodprobe\b"),
    re.compile(r"\bchmod\b"),
    re.compile(r"\bchown\b"),
    re.compile(r"\bsync\b"),
    re.compile(r"\bkill\b"),
    re.compile(r"/dev/mem"),
    re.compile(r"/dev/stream"),
    re.compile(r"/dev/nflasha23"),
)


def _add_sys_path(p: Path) -> None:
    s = str(p)
    if p.is_dir() and s not in sys.path:
        sys.path.insert(0, s)


def configure_libusb(backend_mode: str = "libusb0") -> str:
    """Configure PyUSB libusb library discovery without scanning or touching USB devices."""
    if backend_mode not in ("auto", "libusb0", "libusb1"):
        raise ValueError(f"Unsupported usb-backend: {backend_mode}")

    libusb0_candidates = [
        os.environ.get("LIBUSB0_PATH", ""),
        r"C:\Windows\System32\libusb0.dll",
        r"C:\Windows\SysWOW64\libusb0.dll",
    ]
    libusb0_path = next((c for c in libusb0_candidates if c and Path(c).is_file()), None)

    libusb1_path = os.environ.get("LIBUSB_PATH") or None
    if libusb1_path and not Path(libusb1_path).is_file():
        libusb1_path = None
    if libusb1_path is None and backend_mode in ("libusb1", "auto"):
        try:
            import libusb_package

            libusb1_path = libusb_package.find_library("libusb-1.0")
        except ImportError:
            pass

    selected = "system-default"
    chosen_lib0: str | None = None
    chosen_lib1: str | None = None

    if backend_mode == "libusb0":
        chosen_lib0 = libusb0_path
        selected = f"libusb0 ({chosen_lib0})" if chosen_lib0 else "libusb0 (system-search)"
    elif backend_mode == "libusb1":
        chosen_lib1 = libusb1_path
        selected = f"libusb1 ({chosen_lib1})" if chosen_lib1 else "libusb1 (system-search)"
    else:
        if libusb0_path:
            chosen_lib0 = libusb0_path
            selected = f"auto->libusb0 ({chosen_lib0})"
        elif libusb1_path:
            chosen_lib1 = libusb1_path
            selected = f"auto->libusb1 ({chosen_lib1})"

    if chosen_lib0 or chosen_lib1:
        original_find = ctypes.util.find_library

        def _find_library(name: str):
            base = name.removesuffix(".dll")
            if base in ("usb-0.1", "libusb0", "usb") and chosen_lib0:
                return chosen_lib0
            if base in ("usb-1.0", "libusb-1.0", "usb") and chosen_lib1:
                return chosen_lib1
            return original_find(name)

        ctypes.util.find_library = _find_library

    return selected


def _open_senser_session(complete_fn, driver: str = "libusb") -> None:
    """Open a single-threaded Sony Service Mode session with length-delimited Windows framing."""
    _add_sys_path(PMCA_DIR)
    _add_sys_path(TOOLKIT_HOST_DIR)
    try:
        from pmca.commands.usb import senserShellCommand
        import zve10_senser
    except ImportError as exc:
        raise SystemExit(
            f"Missing Sony-PMCA-RE / zve10_senser runtime dependency: {exc}. "
            "Run with .venv\\Scripts\\python.exe."
        ) from exc

    if os.name == "nt":
        zve10_senser.install("length")
    senserShellCommand(driverName=driver, complete=complete_fn)


def set_terminal_timeout(camera, milliseconds: int = 30000) -> None:
    try:
        camera.dev.driver.backend.dev.default_timeout = milliseconds
    except AttributeError:
        pass


def read_path_filecontrol(camera, path: str, sink=None):
    """Read a camera path or block node via FileControl READ (0xFF01, subcmd=2)."""
    if path in EXCLUDED_DEVICES:
        raise ValueError(f"Access to excluded device {path!r} is forbidden")
    name = path.encode("ascii")
    name += b"\x00" * (4 - len(name) % 4)
    payload = struct.pack("<HH", FILE_CONTROL_READ, len(name)) + name
    return camera.dev.sendSenserPacket(FILE_CONTROL, payload, sink)


def verify_a7c_firmware_twice(camera) -> bytes:
    """Read /version.txt twice via FileControl READ and enforce ILCE-7C FW 2.00."""
    reads: list[bytes] = []
    for idx in range(2):
        resp, data = read_path_filecontrol(camera, "/version.txt")
        if resp not in (0, 1) or data is None:
            raise RuntimeError(f"FileControl READ /version.txt failed on pass {idx + 1}: status={resp!r}")
        if len(data) > 21:
            raise RuntimeError(f"Unexpected /version.txt length {len(data)} > 21 bytes: {data!r}")
        trimmed = bytes(data).rstrip(b"\r\n\x00")
        if trimmed != EXPECTED_VERSION_BYTES:
            raise RuntimeError(
                f"Firmware lock mismatch on read {idx + 1}: expected {EXPECTED_VERSION_BYTES!r}, got {data!r}"
            )
        reads.append(trimmed)
    if reads[0] != reads[1]:
        raise RuntimeError(f"/version.txt reads differed: {reads!r}")
    return reads[0]


def validate_readonly_command(cmd: str) -> None:
    """Fail closed if a shell command contains any write, mount, or high-risk device token."""
    for pat in FORBIDDEN_CMD_PATTERNS:
        if pat.search(cmd):
            raise ValueError(f"Blocked potentially mutating/unsafe shell command matching {pat.pattern!r}: {cmd!r}")


def _drain_terminal(dev, seconds: float = 0.7) -> bytes:
    deadline = time.monotonic() + seconds
    buf = bytearray()
    while time.monotonic() < deadline:
        chunk = dev.readTerminal()
        if chunk:
            buf.extend(chunk)
        if len(buf) > TERMINAL_OUTPUT_LIMIT:
            raise RuntimeError("Unexpected terminal output volume while draining")
    return bytes(buf)


def exec_readonly_shell(dev, tag: str, cmd: str, timeout: float = 30.0) -> dict:
    """Execute one read-only ash command using echo markers (safe without BusyBox printf)."""
    validate_readonly_command(cmd)
    nonce = f"{tag}_{time.monotonic_ns()}"
    begin_tok = f"__A7C_BEGIN_{nonce}__"
    done_tok = f"__A7C_DONE_{nonce}__"
    framed = (
        f'echo ""; echo "{begin_tok}"; {cmd}; a7c_rc=$?; '
        f'echo ""; echo "{done_tok}:$a7c_rc"\n'
    )
    dev.writeTerminal(framed.encode("ascii"))
    deadline = time.monotonic() + timeout
    raw = bytearray()
    begin_re = re.compile(rb"(?:^|\n)" + re.escape(begin_tok.encode("ascii")) + rb"\r?\n")
    done_re = re.compile(rb"(?:^|\n)" + re.escape(done_tok.encode("ascii")) + rb":(\d+)\r?(?:\n|$)")
    while time.monotonic() < deadline:
        chunk = dev.readTerminal()
        if chunk:
            raw.extend(chunk)
        if len(raw) > TERMINAL_OUTPUT_LIMIT:
            raise RuntimeError(f"Terminal output limit exceeded for {tag}")
        m_begin = begin_re.search(bytes(raw))
        if m_begin:
            m_end = done_re.search(bytes(raw), m_begin.end())
            if m_end:
                body = bytes(raw[m_begin.end() : m_end.start()]).decode("utf-8", errors="replace")
                return {
                    "tag": tag,
                    "cmd": cmd,
                    "exit_code": int(m_end.group(1)),
                    "output": body.replace("\r\n", "\n"),
                }
    raise TimeoutError(f"Timed out waiting for read-only shell frame: {tag}")


def validate_a7c_emmc_geometry(proc_partitions: str, sysfs_layout: str) -> dict:
    """Cross-check /proc/partitions against /sys/class/block/nflasha* metadata."""
    proc: dict[str, tuple[int, int, int]] = {}
    for line in proc_partitions.splitlines():
        fields = line.split()
        if len(fields) != 4 or not fields[3].startswith("nflasha"):
            continue
        if not all(f.isdecimal() for f in fields[:3]) or fields[3] in proc:
            raise ValueError(f"Malformed or duplicate /proc/partitions entry: {line!r}")
        proc[fields[3]] = (int(fields[0]), int(fields[1]), int(fields[2]) * 1024)

    sys_devs: dict[str, dict[str, str]] = {}
    cur: str | None = None
    cur_field: str | None = None
    for line in sysfs_layout.splitlines():
        if line.startswith("DEVICE:"):
            path = line[7:].strip()
            if not re.fullmatch(r"/sys/class/block/nflasha(?:\d+|B[01])?", path):
                raise ValueError(f"Unexpected eMMC sysfs path: {path!r}")
            cur = path.rsplit("/", 1)[1]
            cur_field = None
            if cur in sys_devs:
                raise ValueError(f"Duplicate sysfs device: {cur}")
            sys_devs[cur] = {}
        elif line.startswith("FIELD:"):
            cur_field = line[6:].strip()
            if cur is None or cur_field not in ("dev", "size", "start", "ro") or cur_field in sys_devs[cur]:
                raise ValueError(f"Unexpected sysfs field {cur_field!r} for {cur!r}")
            sys_devs[cur][cur_field] = ""
        elif line.strip():
            if cur is None or cur_field is None or sys_devs[cur][cur_field]:
                raise ValueError(f"Malformed sysfs value {line!r} for {cur!r}/{cur_field!r}")
            sys_devs[cur][cur_field] = line.strip()

    if not proc or set(proc) != set(sys_devs):
        raise ValueError(f"/proc/partitions vs sysfs mismatch: proc={sorted(proc)} sysfs={sorted(sys_devs)}")

    for req in ("nflasha", *REQUIRED_AREAS.keys(), *REQUIRED_PARTITIONS):
        if req not in proc:
            raise ValueError(f"Missing required α7C eMMC device: {req}")

    seen_devnos: set[tuple[int, int]] = set()
    sizes: dict[str, int] = {}
    starts: dict[str, int] = {}
    for name, fields in sys_devs.items():
        dev_str = fields.get("dev", "")
        sz_str = fields.get("size", "")
        if not re.fullmatch(r"\d+:\d+", dev_str) or not sz_str.isdecimal():
            raise ValueError(f"Missing dev/size for {name}: {fields!r}")
        major, minor = map(int, dev_str.split(":"))
        size_bytes = int(sz_str) * 512
        if (major, minor) in seen_devnos or proc[name] != (major, minor, size_bytes):
            raise ValueError(f"Identity or size mismatch for {name}: proc={proc[name]} sysfs={(major, minor, size_bytes)}")
        seen_devnos.add((major, minor))
        if size_bytes <= 0 or size_bytes % 512 != 0:
            raise ValueError(f"Invalid eMMC byte size for {name}: {size_bytes}")
        sizes[name] = size_bytes
        if name in REQUIRED_AREAS and size_bytes != REQUIRED_AREAS[name]:
            raise ValueError(f"{name} size {size_bytes} != expected {REQUIRED_AREAS[name]}")
        start_str = fields.get("start", "")
        if re.fullmatch(r"nflasha\d+", name):
            if not start_str.isdecimal():
                raise ValueError(f"Missing start sector for {name}")
            starts[name] = int(start_str) * 512
        elif start_str not in ("", "0"):
            raise ValueError(f"Whole area {name} has nonzero start: {start_str!r}")

    whole_size = sizes["nflasha"]
    if whole_size < 1024 * 1024 * 1024:
        raise ValueError(f"Unexpectedly small whole-disk nflasha size: {whole_size}")
    for name, start_off in starts.items():
        if start_off + sizes[name] > whole_size:
            raise ValueError(f"Partition {name} ({start_off}+{sizes[name]}) exceeds nflasha ({whole_size})")

    return {
        "areas": {k: sizes[k] for k in ("nflashaB0", "nflashaB1", "nflasha5", "nflasha")},
        "partitions": {k: {"start": starts[k], "size": sizes[k]} for k in sorted(starts)},
    }


class Sony82461:
    """Parser for Sony '82461.00' eMMC partition table at LBA 0."""

    def __init__(self, f: BinaryIO):
        f.seek(0)
        hdr = f.read(0x400)
        if not hdr.startswith(b"82461.00"):
            raise ValueError("Missing Sony '82461.00' partition table at offset 0")
        self.parts: dict[int, tuple[int, int, int]] = {}
        for i in range(48):
            start, size, flag, _ = struct.unpack_from("<IIII", hdr, 0x20 + 16 * i)
            if size:
                self.parts[i + 1] = (start, size, flag)

    def part_for_offset(self, offset: int) -> list[int]:
        hits = []
        for idx, (start, size, _flag) in self.parts.items():
            if start <= offset < start + size:
                hits.append(idx)
        return hits


class Fat16Reader:
    """Minimal read-only FAT12/16 reader supporting subdirectories and LFN entries."""

    def __init__(self, f: BinaryIO, base: int):
        self.f = f
        self.base = base
        b = self._read(0, 512)
        self.bps, self.spc, res, nfat, self.nroot = struct.unpack_from("<HBHBH", b, 11)
        tot16 = struct.unpack_from("<H", b, 19)[0]
        spf = struct.unpack_from("<H", b, 22)[0]
        tot = tot16 or struct.unpack_from("<I", b, 32)[0]
        self.fat_off = res * self.bps
        self.root_off = (res + nfat * spf) * self.bps
        self.data_off = self.root_off + ((self.nroot * 32 + self.bps - 1) // self.bps) * self.bps
        nclus = (tot - self.data_off // self.bps) // self.spc
        self.fat12 = nclus < 4085
        self.fat = self._read(self.fat_off, spf * self.bps)
        self.csz = self.spc * self.bps
        self.end_marker = 0xFF8 if self.fat12 else 0xFFF8

    def _read(self, off: int, n: int) -> bytes:
        self.f.seek(self.base + off)
        return self.f.read(n)

    def _next_cluster(self, c: int) -> int:
        if self.fat12:
            v = struct.unpack_from("<H", self.fat, c + c // 2)[0]
            return v >> 4 if c & 1 else v & 0xFFF
        return struct.unpack_from("<H", self.fat, 2 * c)[0]

    def _read_cluster_chain(self, start_cluster: int, size: int | None = None) -> bytes:
        out = bytearray()
        c = start_cluster
        visited: set[int] = set()
        while 2 <= c < self.end_marker:
            if c in visited:
                raise ValueError(f"FAT cluster loop at {c}")
            visited.add(c)
            out.extend(self._read(self.data_off + (c - 2) * self.csz, self.csz))
            if size is not None and len(out) >= size:
                return bytes(out[:size])
            c = self._next_cluster(c)
        return bytes(out[:size] if size is not None else out)

    @staticmethod
    def _parse_dir(raw: bytes) -> dict[str, tuple[int, int, int]]:
        entries: dict[str, tuple[int, int, int]] = {}
        lfn_parts: dict[int, str] = {}
        for i in range(0, len(raw) - 31, 32):
            e = raw[i : i + 32]
            first = e[0]
            if first == 0x00:
                break
            if first == 0xE5:
                lfn_parts.clear()
                continue
            attr = e[11]
            if attr == 0x0F:
                seq = first & 0x1F
                chars = e[1:11] + e[14:26] + e[28:32]
                decoded = chars.decode("utf-16-le", errors="ignore").split("\x00", 1)[0].rstrip("\uffff")
                lfn_parts[seq] = decoded
                continue
            if attr & 0x08:  # volume label
                lfn_parts.clear()
                continue
            short_base = e[:8].decode("latin1").rstrip()
            short_ext = e[8:11].decode("latin1").rstrip()
            short_name = short_base + ("." + short_ext if short_ext else "")
            clus = struct.unpack_from("<H", e, 26)[0]
            size = struct.unpack_from("<I", e, 28)[0]
            entries[short_name.lower()] = (clus, size, attr)
            if lfn_parts:
                lfn = "".join(lfn_parts[k] for k in sorted(lfn_parts))
                entries[lfn.lower()] = (clus, size, attr)
            lfn_parts.clear()
        return entries

    def read_file(self, rel_path: str) -> bytes:
        parts = [p for p in rel_path.strip("/").split("/") if p]
        raw_dir = self._read(self.root_off, self.nroot * 32)
        for idx, comp in enumerate(parts):
            entries = self._parse_dir(raw_dir)
            hit = entries.get(comp.lower())
            if hit is None:
                raise FileNotFoundError(f"FAT16 path not found: {rel_path}")
            clus, size, attr = hit
            if idx == len(parts) - 1:
                if attr & 0x10:
                    raise IsADirectoryError(rel_path)
                return self._read_cluster_chain(clus, size)
            if not (attr & 0x10):
                raise NotADirectoryError(comp)
            raw_dir = self._read_cluster_chain(clus)
        raise FileNotFoundError(rel_path)


class Ext2Reader:
    """Minimal read-only ext2 reader supporting direct, 1/2/3-indirect blocks, sparse blocks, and symlinks."""

    S_IFMT = 0xF000
    S_IFLNK = 0xA000
    S_IFREG = 0x8000
    S_IFDIR = 0x4000

    def __init__(self, f: BinaryIO, base: int):
        self.f = f
        self.base = base
        sb = self._read(1024, 1024)
        magic = struct.unpack_from("<H", sb, 56)[0]
        if magic != 0xEF53:
            raise ValueError(f"Invalid ext2 superblock magic: 0x{magic:04x}")
        self.inodes_count, self.blocks_count = struct.unpack_from("<II", sb, 0)
        self.first_data_block, log_block_size = struct.unpack_from("<II", sb, 20)
        self.block_size = 1024 << log_block_size
        self.blocks_per_group = struct.unpack_from("<I", sb, 32)[0]
        self.inodes_per_group = struct.unpack_from("<I", sb, 40)[0]
        rev_level = struct.unpack_from("<I", sb, 76)[0]
        self.inode_size = struct.unpack_from("<H", sb, 88)[0] if rev_level >= 1 else 128

        ngroups = (self.blocks_count - self.first_data_block + self.blocks_per_group - 1) // self.blocks_per_group
        bgdt_block = self.first_data_block + 1
        bgdt_raw = self._read_block(bgdt_block, max(self.block_size, ngroups * 32))
        self.inode_tables: list[int] = []
        for g in range(ngroups):
            self.inode_tables.append(struct.unpack_from("<I", bgdt_raw, g * 32 + 8)[0])

    def _read(self, off: int, n: int) -> bytes:
        self.f.seek(self.base + off)
        return self.f.read(n)

    def _read_block(self, blk_no: int, size: int | None = None) -> bytes:
        n = size or self.block_size
        if blk_no == 0:
            return b"\x00" * n
        return self._read(blk_no * self.block_size, n)

    def _read_inode(self, ino: int) -> dict:
        if ino < 1 or ino > self.inodes_count:
            raise ValueError(f"Invalid inode number: {ino}")
        grp = (ino - 1) // self.inodes_per_group
        idx = (ino - 1) % self.inodes_per_group
        table_off = self.inode_tables[grp] * self.block_size + idx * self.inode_size
        raw = self._read(table_off, self.inode_size)
        i_mode, _uid, i_size_lo = struct.unpack_from("<HHI", raw, 0)
        i_links_count, i_blocks = struct.unpack_from("<HI", raw, 26)
        i_block_raw = raw[40:100]
        i_blocks_ptrs = list(struct.unpack_from("<15I", i_block_raw, 0))
        i_size_high = struct.unpack_from("<I", raw, 108)[0] if (i_mode & self.S_IFMT) == self.S_IFREG else 0
        size = i_size_lo | (i_size_high << 32)
        return {
            "mode": i_mode,
            "size": size,
            "blocks": i_blocks,
            "i_block_raw": i_block_raw,
            "ptrs": i_blocks_ptrs,
        }

    def _iter_indirect(self, blk_no: int, level: int):
        ptrs_per_blk = self.block_size // 4
        if blk_no == 0:
            count = ptrs_per_blk ** level
            for _ in range(count):
                yield 0
            return
        raw = self._read_block(blk_no)
        entries = struct.unpack_from(f"<{ptrs_per_blk}I", raw, 0)
        if level == 1:
            for e in entries:
                yield e
        else:
            for e in entries:
                yield from self._iter_indirect(e, level - 1)

    def _iter_data_blocks(self, inode: dict):
        ptrs = inode["ptrs"]
        for b in ptrs[:12]:
            yield b
        if ptrs[12]:
            yield from self._iter_indirect(ptrs[12], 1)
        if ptrs[13]:
            yield from self._iter_indirect(ptrs[13], 2)
        if ptrs[14]:
            yield from self._iter_indirect(ptrs[14], 3)

    def _read_inode_data(self, inode: dict) -> bytes:
        size = inode["size"]
        if (inode["mode"] & self.S_IFMT) == self.S_IFLNK and size <= 60 and inode["blocks"] == 0:
            return inode["i_block_raw"][:size]
        out = bytearray()
        for blk in self._iter_data_blocks(inode):
            if len(out) >= size:
                break
            out.extend(self._read_block(blk))
        return bytes(out[:size])

    def _read_dir(self, inode: dict) -> dict[str, int]:
        if (inode["mode"] & self.S_IFMT) != self.S_IFDIR:
            raise NotADirectoryError("Expected ext2 directory inode")
        raw = self._read_inode_data(inode)
        entries: dict[str, int] = {}
        pos = 0
        while pos + 8 <= len(raw):
            ino, rec_len, name_len, _ftype = struct.unpack_from("<IHBB", raw, pos)
            if rec_len < 8:
                break
            if ino and name_len:
                name = raw[pos + 8 : pos + 8 + name_len].decode("utf-8", errors="replace")
                entries[name] = ino
            pos += rec_len
        return entries

    def resolve_ino(self, rel_path: str, depth: int = 0) -> int:
        if depth > 12:
            raise RuntimeError(f"Symlink loop resolving {rel_path}")
        cur_ino = 2  # root inode
        parts = [p for p in posixpath.normpath("/" + rel_path).split("/") if p]
        for idx, comp in enumerate(parts):
            entries = self._read_dir(self._read_inode(cur_ino))
            if comp not in entries:
                raise FileNotFoundError(f"ext2 path not found: {rel_path}")
            cur_ino = entries[comp]
            inode = self._read_inode(cur_ino)
            if (inode["mode"] & self.S_IFMT) == self.S_IFLNK:
                target = self._read_inode_data(inode).decode("utf-8", errors="replace")
                parent = "/" + "/".join(parts[:idx])
                resolved = posixpath.normpath(target if target.startswith("/") else posixpath.join(parent, target))
                remaining = "/".join(parts[idx + 1 :])
                full = posixpath.join(resolved, remaining) if remaining else resolved
                return self.resolve_ino(full, depth + 1)
        return cur_ino

    def read_file(self, rel_path: str) -> bytes:
        ino = self.resolve_ino(rel_path)
        inode = self._read_inode(ino)
        if (inode["mode"] & self.S_IFMT) != self.S_IFREG:
            raise IsADirectoryError(f"Not a regular ext2 file: {rel_path}")
        return self._read_inode_data(inode)


class _StreamSink:
    def __init__(self, fh: BinaryIO, expected: int, label: str):
        self.fh = fh
        self.expected = expected
        self.label = label
        self.size = 0
        self.sha = hashlib.sha256()
        self.pending = bytearray()
        self.chunks_1mib: list[str] = []
        self.started = time.monotonic()
        self.last_report = self.started

    def write(self, data: bytes) -> None:
        if self.size + len(data) > self.expected:
            raise RuntimeError(f"{self.label}: response exceeds expected size {self.expected}")
        self.fh.write(data)
        self.sha.update(data)
        self.size += len(data)
        self.pending.extend(data)
        while len(self.pending) >= 1048576:
            self.chunks_1mib.append(hashlib.sha256(self.pending[:1048576]).hexdigest())
            del self.pending[:1048576]
        now = time.monotonic()
        if now - self.last_report >= 10:
            elapsed = max(now - self.started, 0.001)
            print(
                f"  PROGRESS {self.label}: {self.size}/{self.expected} bytes "
                f"({100.0 * self.size / self.expected:.1f}%, {self.size / 1048576 / elapsed:.2f} MiB/s)",
                flush=True,
            )
            self.last_report = now

    def finish(self) -> tuple[str, list[str]]:
        if self.pending:
            self.chunks_1mib.append(hashlib.sha256(self.pending).hexdigest())
            self.pending.clear()
        return self.sha.hexdigest(), self.chunks_1mib


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(4 * 1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def _collect_readonly_metadata(dev) -> dict[str, dict]:
    cmds = (
        ("uname", "uname -a"),
        ("proc_version", "busybox cat /proc/version"),
        ("proc_cpuinfo", "busybox cat /proc/cpuinfo"),
        ("proc_cmdline", "busybox cat /proc/cmdline"),
        ("proc_mounts", "busybox cat /proc/mounts"),
        ("proc_partitions", "busybox cat /proc/partitions"),
        ("proc_meminfo", "busybox cat /proc/meminfo"),
        ("proc_iomem", "busybox cat /proc/iomem"),
        ("proc_interrupts", "busybox cat /proc/interrupts"),
        ("busybox_list", "busybox --list"),
        (
            "sysfs_layout",
            'for p in /sys/class/block/nflasha*; do echo "DEVICE:$p"; '
            'for f in dev size start ro; do echo "FIELD:$f"; '
            'busybox cat "$p/$f" 2>/dev/null; done; done',
        ),
        ("im_pid", "pidof im.elf"),
        (
            "stock_files_check",
            "ls -la /etc/ld.so.preload /setting /setting/zvc /tmp /tmp_bt 2>&1",
        ),
        (
            "dmesg_wbi",
            'dmesg | grep -i -E "wbi|warm|liro|backup" 2>&1',
        ),
    )
    results = {}
    for tag, cmd in cmds:
        results[tag] = exec_readonly_shell(dev, tag, cmd, timeout=30.0)
    pid = results["im_pid"]["output"].strip().split()[0] if results["im_pid"]["output"].strip() else ""
    if pid and pid.isdigit():
        results["im_maps"] = exec_readonly_shell(dev, "im_maps", f"busybox cat /proc/{pid}/maps", timeout=30.0)
    else:
        results["im_maps"] = {"tag": "im_maps", "cmd": "", "exit_code": 1, "output": "im.elf PID not found"}
    return results


def cmd_preflight(args: argparse.Namespace) -> int:
    backend_info = configure_libusb(args.usb_backend)
    print(f"[preflight] USB backend={backend_info}", flush=True)
    out_dir = Path(args.out_dir) if args.out_dir else (ROOT / ".lab" / "logs" / f"stage0-preflight-{time.strftime('%Y%m%d-%H%M%S')}")
    out_dir.mkdir(parents=True, exist_ok=True)

    captured: dict = {"usb_backend": backend_info, "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")}
    session_entered = False

    def _on_camera(camera):
        nonlocal session_entered
        session_entered = True
        set_terminal_timeout(camera, 30000)
        ver = verify_a7c_firmware_twice(camera)
        captured["version_txt"] = ver.decode("ascii")
        print(f"[preflight] /version.txt verified twice: {captured['version_txt']}", flush=True)

        enabled = False
        try:
            camera.setTerminalEnable(True)
            enabled = True
            time.sleep(0.8)
            _drain_terminal(camera.dev, 0.7)
            captured["commands"] = _collect_readonly_metadata(camera.dev)
        finally:
            if enabled:
                try:
                    camera.setTerminalEnable(False)
                except Exception:
                    pass

    _open_senser_session(_on_camera)

    if not session_entered:
        print(
            "[ACTION_NEEDED] Camera has either not bound libusb-win32 on 054C:0D29 yet, "
            "or just switched to Sony Service Mode (054C:0336) and is waiting for Zadig to install libusb-win32 on 054C:0336.",
            file=sys.stderr,
        )
        return 2

    cmds = captured["commands"]
    meta_dir = out_dir / "metadata"
    meta_dir.mkdir(parents=True, exist_ok=True)
    for k in ("proc_version", "proc_cpuinfo", "proc_cmdline", "proc_mounts", "proc_partitions", "proc_iomem", "proc_interrupts", "im_maps"):
        (meta_dir / k).write_text(cmds[k]["output"], encoding="utf-8")
    (out_dir / "preflight.json").write_text(json.dumps(captured, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    try:
        kver = cmds["proc_version"]["output"]
        if EXPECTED_KERNEL_SUBSTR not in kver:
            raise RuntimeError(f"Kernel mismatch: expected {EXPECTED_KERNEL_SUBSTR!r}, got {kver!r}")
        geom = validate_a7c_emmc_geometry(cmds["proc_partitions"]["output"], cmds["sysfs_layout"]["output"])
    except Exception as exc:
        captured["validation_error"] = str(exc)
        (out_dir / "preflight.json").write_text(json.dumps(captured, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        raise

    captured["emmc_geometry"] = geom
    (out_dir / "preflight.json").write_text(json.dumps(captured, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[PASS] Preflight saved to {out_dir}")
    print(f"  im.elf pid = {cmds['im_pid']['output'].strip() or 'N/A'}")
    print(f"  eMMC areas = {geom['areas']}")
    return 0


def _pull_region(camera, device_name: str, expected_bytes: int, dest_part: Path, label: str) -> dict:
    dev_path = f"/dev/{device_name}"
    if dev_path in EXCLUDED_DEVICES:
        raise ValueError(f"Forbidden device {dev_path}")
    tmp_path = dest_part.with_suffix(dest_part.suffix + ".part")
    if tmp_path.exists():
        tmp_path.unlink()
    started = time.monotonic()
    with tmp_path.open("xb") as fh:
        sink = _StreamSink(fh, expected_bytes, label)
        status, _ = read_path_filecontrol(camera, dev_path, sink)
        if status not in (0, 1) or sink.size != expected_bytes:
            raise RuntimeError(f"FileControl READ {dev_path} failed: status={status!r}, got {sink.size}/{expected_bytes}")
        stream_sha, chunks = sink.finish()
        fh.flush()
        os.fsync(fh.fileno())
    reread_sha = _sha256_file(tmp_path)
    if reread_sha != stream_sha:
        raise RuntimeError(f"Host disk reread SHA-256 mismatch for {tmp_path}: {reread_sha} != {stream_sha}")
    tmp_path.replace(dest_part)
    return {
        "device": dev_path,
        "file": dest_part.name,
        "bytes": expected_bytes,
        "sha256": reread_sha,
        "seconds": round(time.monotonic() - started, 3),
        "chunks_1mib": chunks,
    }


def cmd_backup(args: argparse.Namespace) -> int:
    backend_info = configure_libusb(args.usb_backend)
    out_dir = Path(args.out_dir)
    part_dir = out_dir / "partitions"
    meta_dir = out_dir / "metadata"
    part_dir.mkdir(parents=True, exist_ok=True)
    meta_dir.mkdir(parents=True, exist_ok=True)

    manifest: dict = {
        "camera": "ILCE-7C",
        "version_txt": EXPECTED_VERSION_STR,
        "usb_backend": backend_info,
        "passes": args.passes,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "partitions": [],
        "reads": [],
        "comparisons": {},
    }

    session_entered = False

    def _on_camera(camera):
        nonlocal session_entered
        session_entered = True
        set_terminal_timeout(camera, 30000)
        verify_a7c_firmware_twice(camera)
        print(f"[backup] /version.txt verified twice == {EXPECTED_VERSION_STR}", flush=True)

        enabled = False
        try:
            camera.setTerminalEnable(True)
            enabled = True
            time.sleep(0.8)
            _drain_terminal(camera.dev, 0.7)
            cmds = _collect_readonly_metadata(camera.dev)
        finally:
            if enabled:
                camera.setTerminalEnable(False)

        if EXPECTED_KERNEL_SUBSTR not in cmds["proc_version"]["output"]:
            raise RuntimeError("Kernel version mismatch; aborting backup")
        geom = validate_a7c_emmc_geometry(cmds["proc_partitions"]["output"], cmds["sysfs_layout"]["output"])
        manifest["emmc_geometry"] = geom
        for k in ("proc_version", "proc_cpuinfo", "proc_cmdline", "proc_mounts", "proc_partitions", "proc_iomem", "proc_interrupts", "im_maps"):
            (meta_dir / k).write_text(cmds[k]["output"], encoding="utf-8")
        (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        areas = geom["areas"]
        need_bytes = args.passes * sum(areas.values()) + 1024**3
        free_bytes = shutil.disk_usage(out_dir).free
        if free_bytes < need_bytes:
            raise RuntimeError(f"Insufficient disk space in {out_dir}: free={free_bytes}, need={need_bytes}")

        targets = [
            ("nflashaB0", areas["nflashaB0"], "nflashaB0.raw", True),
            ("nflashaB1", areas["nflashaB1"], "nflashaB1.raw", True),
            ("nflasha5", areas["nflasha5"], "nflasha5.raw", True),
            ("nflasha", areas["nflasha"], "nflasha.raw", False),
        ]
        for dev_name, size_bytes, final_name, strict_identical in targets:
            pass_rows = []
            for p_idx in range(1, args.passes + 1):
                fname = final_name if p_idx == 1 else f"{dev_name}.pass{p_idx}.raw"
                dest = part_dir / fname
                print(f"[backup] Reading /dev/{dev_name} pass {p_idx}/{args.passes} ({size_bytes} bytes)...", flush=True)
                row = _pull_region(camera, dev_name, size_bytes, dest, f"{dev_name}#p{p_idx}")
                row["pass"] = p_idx
                pass_rows.append(row)
                manifest["reads"].append({k: v for k, v in row.items() if k != "chunks_1mib"})
                (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

            if args.passes >= 2:
                r1, r2 = pass_rows[0], pass_rows[1]
                diff_chunks = [
                    idx for idx, (a, b) in enumerate(zip(r1["chunks_1mib"], r2["chunks_1mib"])) if a != b
                ]
                identical = r1["sha256"] == r2["sha256"]
                manifest["comparisons"][dev_name] = {
                    "identical": identical,
                    "differing_1mib_chunks": diff_chunks,
                }
                if strict_identical and not identical:
                    raise RuntimeError(f"Double-read mismatch on static region {dev_name}: diff_chunks={diff_chunks[:10]}")
                if identical:
                    # Keep canonical single raw file for identical static passes
                    extra = part_dir / r2["file"]
                    if extra.exists():
                        extra.unlink()
                elif dev_name == "nflasha":
                    # Map differing chunks to Sony 82461.00 partitions; fail if any RO partition changed!
                    with (part_dir / final_name).open("rb") as f1:
                        tbl = Sony82461(f1)
                    touched_parts: set[int] = set()
                    for cidx in diff_chunks:
                        touched_parts.update(tbl.part_for_offset(cidx * 1048576))
                    manifest["comparisons"][dev_name]["touched_partitions"] = sorted(touched_parts)
                    ro_hit = sorted(touched_parts & READONLY_PART_NUMS)
                    if ro_hit:
                        raise RuntimeError(f"Read-only partition(s) {ro_hit} changed between backup passes!")

            manifest["partitions"].append(
                {"name": dev_name, "file": f"partitions/{final_name}", "bytes": size_bytes, "sha256": pass_rows[0]["sha256"]}
            )
            (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    _open_senser_session(_on_camera)

    if not session_entered:
        print(
            "[ACTION_NEEDED] Camera has either not bound libusb-win32 on 054C:0D29 yet, "
            "or just switched to Sony Service Mode (054C:0336) and is waiting for Zadig to install libusb-win32 on 054C:0336.",
            file=sys.stderr,
        )
        return 2

    # Check WBI status in nflasha5.raw (read-only)
    wbi_hdr = (part_dir / "nflasha5.raw").read_bytes()[:512]
    manifest["wbi_status"] = "valid" if wbi_hdr[:4] == b"WBI1" else ("already-invalid" if wbi_hdr == b"\x00" * 512 else "unknown")

    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    sums = [f"{p['sha256']}  {p['file']}" for p in manifest["partitions"]]
    (out_dir / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
    print(f"[PASS] Full backup complete at {out_dir} (wbi_status={manifest['wbi_status']})")
    return 0


def cmd_extract_bins(args: argparse.Namespace) -> int:
    _add_sys_path(ROOT / "tools")
    _add_sys_path(QEMU_A7C_TOOLS_DIR)
    import a7c_fw200_layout

    dump_dir = Path(args.dump)
    part_dir = dump_dir / "partitions"
    nflasha_path = part_dir / "nflasha.raw"
    manifest_path = dump_dir / "manifest.json"
    if not nflasha_path.is_file() or not manifest_path.is_file():
        raise FileNotFoundError(f"Missing nflasha.raw or manifest.json in {dump_dir}")

    man = json.loads(manifest_path.read_text(encoding="utf-8"))
    want = {p["name"]: p["sha256"] for p in man.get("partitions", [])}
    actual_sha = _sha256_file(nflasha_path)
    if want.get("nflasha") and actual_sha != want["nflasha"]:
        raise RuntimeError(f"nflasha.raw SHA-256 mismatch: {actual_sha} != {want['nflasha']}")

    bins_out = Path(args.bins_out)
    bins_out.mkdir(parents=True, exist_ok=True)
    extracted: dict[str, dict] = {}

    with nflasha_path.open("rb") as f:
        tbl = Sony82461(f)
        for req_part in (2, 3, 7, 15):
            if req_part not in tbl.parts:
                raise RuntimeError(f"Missing Sony partition nflasha{req_part} in 82461.00 table")

        fat_setting = Fat16Reader(f, tbl.parts[2][0])
        fat_system = Fat16Reader(f, tbl.parts[3][0])
        ext_root = Ext2Reader(f, tbl.parts[7][0])
        ext_usr = Ext2Reader(f, tbl.parts[15][0])

        jobs = [
            ("Backup.bin", lambda: fat_setting.read_file("BACKUP.BIN")),
            ("av-cam.bin", lambda: fat_system.read_file("AV-CAM.BIN")),
            ("vmlinux.bin", lambda: fat_system.read_file("VMLINUX.BIN")),
            ("initrd.img", lambda: fat_system.read_file("INITRD.IMG")),
            ("im.elf", lambda: ext_usr.read_file("bin/im.elf")),
            ("viewUnified2.so", lambda: ext_usr.read_file("lib/viewUnified2.so")),
            ("libObj.so", lambda: ext_usr.read_file("lib/libObj.so")),
            ("libtestcmd.so", lambda: ext_usr.read_file("lib/libtestcmd.so")),
            ("backup.ko", lambda: ext_usr.read_file("kmod/backup.ko")),
            ("liro.ko", lambda: ext_usr.read_file("kmod/liro.ko")),
            ("libc-2.11.2.so", lambda: ext_root.read_file("lib/libc-2.11.2.so")),
            ("libdl-2.11.2.so", lambda: ext_root.read_file("lib/libdl-2.11.2.so")),
            ("ld-2.11.2.so", lambda: ext_root.read_file("lib/ld-2.11.2.so")),
        ]
        for out_name, reader_fn in jobs:
            data = reader_fn()
            dst = bins_out / out_name
            dst.write_bytes(data)
            extracted[out_name] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            print(f"  extracted {out_name:<18} {len(data):>10} bytes  sha256={extracted[out_name]['sha256'][:16]}...")

    # Fail-closed ILCE-7C FW 2.00 binary identity, hook, PLT, and cave verification
    avcam_hdr = (bins_out / "av-cam.bin").read_bytes()[:16]
    if avcam_hdr[4:8] != b"ORIL":
        raise RuntimeError(f"av-cam.bin missing LIRO/ORIL magic: {avcam_hdr!r}")

    verified_layout = a7c_fw200_layout.verify_all_bins(bins_out)

    summary = {
        "dump_dir": str(dump_dir),
        "nflasha_sha256": actual_sha,
        "extracted": extracted,
        "a7c_fw200_layout_verified": verified_layout,
    }

    if args.qemu_out:
        import a7c_extract

        qemu_out = Path(args.qemu_out)
        fw_dir = qemu_out / "fw"
        img_dir = qemu_out / "img"
        fw_dir.mkdir(parents=True, exist_ok=True)
        img_dir.mkdir(parents=True, exist_ok=True)
        (fw_dir / "VMLINUX.BIN").write_bytes((bins_out / "vmlinux.bin").read_bytes())
        (fw_dir / "INITRD.IMG").write_bytes((bins_out / "initrd.img").read_bytes())
        cmd_src = dump_dir / "metadata" / "proc_cmdline"
        if cmd_src.is_file():
            (fw_dir / "proc_cmdline").write_text(cmd_src.read_text(encoding="utf-8").strip() + "\n", encoding="utf-8")
        sm = a7c_extract.submicro_frames(str(part_dir / "nflasha5.raw"))
        (fw_dir / "submicro_frames.bin").write_bytes(sm)
        emmc_out = img_dir / "a7c_emmc.img"
        with emmc_out.open("wb") as o:
            for bp in ("nflashaB0.raw", "nflashaB1.raw"):
                bpath = part_dir / bp
                if bpath.stat().st_size != 4 << 20:
                    raise RuntimeError(f"{bp} must be 4 MiB")
                a7c_extract.copy_into(o, str(bpath))
            a7c_extract.copy_into(o, str(nflasha_path))
        summary["qemu_extracted"] = str(qemu_out)

    (bins_out / "BINS_MANIFEST.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"[PASS] Verified all 4 ILCE-7C FW 2.00 core binaries and hooks against a7c_layout.py -> {bins_out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)

    p_pre = sub.add_parser("preflight", help="Read-only camera identity and layout preflight (zero writes)")
    p_pre.add_argument("--out-dir", help="Output directory (default .lab/logs/stage0-preflight-<ts>)")
    p_pre.add_argument("--usb-backend", choices=("auto", "libusb0", "libusb1"), default="libusb0")
    p_pre.set_defaults(func=cmd_preflight)

    p_bak = sub.add_parser("backup", help="Two-pass read-only eMMC backup via FileControl READ (zero writes)")
    p_bak.add_argument("--out-dir", default=str(ROOT / ".lab" / "dumps" / "a7c-fw200-stock"))
    p_bak.add_argument("--passes", type=int, default=2, choices=(1, 2))
    p_bak.add_argument("--usb-backend", choices=("auto", "libusb0", "libusb1"), default="libusb0")
    p_bak.set_defaults(func=cmd_backup)

    p_ext = sub.add_parser("extract-bins", help="Offline extraction from nflasha.raw + a7c_layout verification")
    p_ext.add_argument("--dump", default=str(ROOT / ".lab" / "dumps" / "a7c-fw200-stock"))
    p_ext.add_argument("--bins-out", default=str(ROOT / ".lab" / "bins"))
    p_ext.add_argument("--qemu-out", help="Optional directory to also populate fw/ and img/ for qemu-a7c")
    p_ext.set_defaults(func=cmd_extract_bins)

    return ap


def main() -> int:
    ap = build_parser()
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
