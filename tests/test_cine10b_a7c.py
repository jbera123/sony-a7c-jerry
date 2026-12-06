"""Offline checks for Cine10b.mod (ILCE-7C FW 2.00): build, pack layout, and a Unicorn run of c10_life /
c10_cfg against a simulated physical memory (/dev/mem mmap2 of av-cam pages). The firmware test runs
only when the gitignored .lab/bins/av-cam.bin dump is present."""

import json
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_HOOK_MEM_WRITE, UC_MODE_THUMB, Uc
from unicorn import UC_PROT_READ, UC_PROT_WRITE
from unicorn import arm_const as A

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "src" / "mods" / "cine10b" / "build_a7c.sh"
AVCAM = Path(os.environ.get("A7C_AVCAM", ROOT / ".lab" / "bins" / "av-cam.bin"))

AV_PA = 0x035C6000
ROW_PA, CHHD_PA = 0x03EA52B8, 0x03EA9DE8
ANCHOR, IMOLA, SITE8 = 0x0393BEAA, 0x03691AB4, 0x03A10F90
MODE = [0x045DC51C, 0x045DC554, 0x045DC58C, 0x045DC5C4, 0x045DC5FC, 0x045DC634]
USER = 0x30000000

# Independent copy of the expected images (from the A7C dump / A6400 mod), not read from the .mod.
STOCK_SITES = {
    ANCHOR: bytes.fromhex("013b042b1ad8e54b"),
    IMOLA: bytes.fromhex("91f8363003b1012363610023e361"),
    SITE8: bytes.fromhex("84f8206084f82160e361022384f8226084f82330d5f8b077002f"),
}
PATCH_SITES = {
    ANCHOR: bytes.fromhex("002b1bd0012317e0"),
    IMOLA: bytes.fromhex("00236361a269002a08bf0123e361"),
    SITE8: bytes.fromhex("2662d5f8b077002f08bf5b00e361022384f82330002f00bf00bf"),
}
LVL = [0x2A, 0x2A, 0x29, 0x29, 0x29]


def w32(x):
    return struct.pack("<I", x)


def fixture():
    """Sparse physical memory: dict page_base -> bytearray, holding the stock A7C values."""
    pages = {}

    def put(pa, data):
        for i, b in enumerate(data):
            p = (pa + i) & ~0xFFF
            pages.setdefault(p, bytearray(0x1000))[(pa + i) & 0xFFF] = b

    put(AV_PA, w32(0xEA00000A) + b"ORIL" + w32(4))
    put(AV_PA + 0xB8, w32(0x64587400) + w32(0x000CA5C0))
    for k in range(5):
        r, c = ROW_PA + (10 + k) * 0x64, CHHD_PA + k * 0x28
        put(r + 0x25, bytes([0x64, LVL[k], 1, 0, 5, 7]))
        put(c, bytes([0, 1, 1, 3, 5, 7]))
        put(r + 0x38, w32(0xBEBC1) + w32(6) + w32(0x3937) + w32(4) + w32(0x3D08F))
    for pa, data in STOCK_SITES.items():
        put(pa, data)
    for pa in MODE:
        put(pa, w32(0x295))
    return pages


def expected(stage):
    """Expected image of every touched region for a Stage 0..3, as {pa: bytes}."""
    out = {}
    for k in range(5):
        r, c = ROW_PA + (10 + k) * 0x64, CHHD_PA + k * 0x28
        if stage >= 1:
            out[r + 0x25] = bytes([0x7A, 0x33, 2, 1, 4, 6])
            out[c] = bytes([1, 2, 1, 3, 4, 6])
            out[r + 0x38] = w32(0x172068) + w32(7) + w32(0x2FAE) + w32(5) + w32(0x31974)
        else:
            out[r + 0x25] = bytes([0x64, LVL[k], 1, 0, 5, 7])
            out[c] = bytes([0, 1, 1, 3, 5, 7])
            out[r + 0x38] = w32(0xBEBC1) + w32(6) + w32(0x3937) + w32(4) + w32(0x3D08F)
    for pa in STOCK_SITES:
        out[pa] = (PATCH_SITES if stage >= 2 else STOCK_SITES)[pa]
    for pa in MODE:
        out[pa] = w32(0x2D9 if stage >= 3 else 0x295)
    return out


def read_phys(pages, pa, n):
    return bytes(pages.get((pa + i) & ~0xFFF, bytearray(0x1000))[(pa + i) & 0xFFF] for i in range(n))


@unittest.skipUnless(shutil.which("arm-linux-gnueabi-gcc"), "ARM cross toolchain not installed")
class Cine10bBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        out = Path(cls.tmp.name)
        subprocess.run(["bash", str(BUILD), str(out)], check=True, capture_output=True, text=True)
        cls.pack = json.loads((out / "pack.json").read_text())
        cls.mod = (out / "Cine10b.mod").read_bytes()
        elf = ELFFile(open(out / "c.elf", "rb"))
        cls.text = elf.get_section_by_name(".text").data()
        cls.syms = {s.name: s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols()}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_header(self):
        magic, version, flags = struct.unpack_from("<III", self.mod, 0)
        self.assertEqual((magic, version), (0x444F4D53, 2))
        self.assertEqual(flags, 32)  # SUBMENU only: no relocation table, no hooks
        self.assertEqual(self.mod[12:44].split(b"\0")[0], b"Cine10b")
        for s in (b"SMNU", b"Stage", b"Check only", b"Rows+Path", b"Full"):
            self.assertIn(s, self.mod)
        self.assertNotEqual(len(self.mod) % 512, 0)

    def _vm(self, pages, bad_write_at=None):
        BASE, STUB, STACK = 0x40000000, 0x50000000, 0x60000000
        u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        u.mem_map(BASE, 0x10000)
        u.mem_write(BASE, bytes(self.text))
        u.mem_map(STUB, 0x1000)
        u.mem_map(STACK, 0x10000)
        u.mem_write(STUB + 0x800, b"\x00\xbf")
        bss = BASE + self.syms["__smod_bss"]
        u.mem_write(bss, b"\0" * 64)
        st = {"maps": {}, "next": 0, "writes_to_ro": 0, "rw_maps": 0}

        def intr(_u, _no, _d):
            n = u.reg_read(A.UC_ARM_REG_R7)
            r0, r1, r2, r5 = (u.reg_read(r) for r in (A.UC_ARM_REG_R0, A.UC_ARM_REG_R1, A.UC_ARM_REG_R2, A.UC_ARM_REG_R5))
            ret = 0
            if n == 5:
                cstr = bytes(u.mem_read(r0, 40)).split(b"\0")[0].decode()
                if cstr == "/dev/mem":
                    self.assertEqual(r1, 2 | 0x101000)
                    ret = 3
                else:
                    ret = 0xFFFFFFF7
            elif n == 192:
                pa = r5 * 0x1000
                addr = USER + st["next"] * 0x1000
                st["next"] += 1
                rw = r2 == 3
                self.assertIn(r2, (1, 3))
                u.mem_map(addr, 0x1000, UC_PROT_READ | (UC_PROT_WRITE if rw else 0))
                u.mem_write(addr, bytes(pages.get(pa, bytearray(0x1000))))
                st["maps"][addr] = (pa, rw)
                st["rw_maps"] += rw
                ret = addr
            elif n == 91:
                pa, rw = st["maps"].pop(r0)
                data = bytearray(u.mem_read(r0, 0x1000))
                pages[pa] = data
                u.mem_unmap(r0, 0x1000)
            u.reg_write(A.UC_ARM_REG_R0, ret)

        u.hook_add(UC_HOOK_INTR, intr)

        # A page whose stores "do not stick": undo each store right after it executes, so the
        # read-back inside the mod sees the old bytes.
        pending = []

        def on_write(_u, _access, address, size, _value, _d):
            m = st["maps"].get(address & ~0xFFF)
            if bad_write_at is not None and m and m[0] <= bad_write_at < m[0] + 0x1000:
                pending.append((address, bytes(u.mem_read(address, size))))

        def on_code(_u, _addr, _size, _d):
            while pending:
                a, old = pending.pop()
                u.mem_write(a, old)

        u.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=USER, end=USER + 0x100000)
        u.hook_add(UC_HOOK_CODE, on_code, begin=BASE, end=BASE + 0x10000)

        def call(sym, arg, cfg=None):
            if cfg is not None:
                u.mem_write(bss, bytes(cfg) + b"\0" * (8 - len(cfg)))
            u.reg_write(A.UC_ARM_REG_SP, STACK + 0x8000)
            u.reg_write(A.UC_ARM_REG_R0, arg)
            u.reg_write(A.UC_ARM_REG_LR, (STUB + 0x800) | 1)
            u.emu_start((BASE + self.syms[sym]) | 1, STUB + 0x800, count=2000000)

        return call, st

    def check_image(self, pages, stage):
        for pa, data in expected(stage).items():
            self.assertEqual(read_phys(pages, pa, len(data)), data, f"{pa:#x} stage {stage}")

    def test_check_only_never_writes(self):
        pages = fixture()
        before = {k: bytes(v) for k, v in pages.items()}
        call, st = self._vm(pages)
        call("c10_life", 1, cfg=[0])
        self.assertEqual(st["rw_maps"], 0)       # no writable mapping was even created
        call("c10_life", 0)
        self.assertEqual({k: bytes(v) for k, v in pages.items()}, before)

    def test_every_stage_then_off_restores(self):
        pages = fixture()
        call, st = self._vm(pages)
        call("c10_life", 1, cfg=[0])             # Check only: ON ok
        for stage in (1, 2, 3, 2, 1, 3, 0):
            call("c10_cfg", 2, cfg=[stage])
            self.check_image(pages, stage)
        call("c10_cfg", 2, cfg=[3])
        self.check_image(pages, 3)
        call("c10_life", 0)
        self.check_image(pages, 0)
        self.assertEqual(st["maps"], {})         # every page unmapped

    def test_on_directly_at_full(self):
        pages = fixture()
        call, _st = self._vm(pages)
        call("c10_life", 1, cfg=[3])
        self.check_image(pages, 3)
        call("c10_life", 0)
        self.check_image(pages, 0)

    def test_unknown_bytes_abort_without_any_write(self):
        for pa in (ROW_PA + 10 * 0x64 + 0x38, IMOLA + 3, MODE[4], ANCHOR):
            pages = fixture()
            page = pages[pa & ~0xFFF]
            page[pa & 0xFFF] ^= 0x5A
            before = {k: bytes(v) for k, v in pages.items()}
            call, st = self._vm(pages)
            call("c10_life", 1, cfg=[3])
            self.assertEqual({k: bytes(v) for k, v in pages.items()}, before, hex(pa))
            self.assertEqual(st["rw_maps"], 0)

    def test_wrong_header_aborts(self):
        pages = fixture()
        pages[AV_PA][0xB8] ^= 1
        before = {k: bytes(v) for k, v in pages.items()}
        call, st = self._vm(pages)
        call("c10_life", 1, cfg=[3])
        self.assertEqual({k: bytes(v) for k, v in pages.items()}, before)
        self.assertEqual(st["rw_maps"], 0)

    def test_failed_readback_rolls_back(self):
        pages = fixture()
        call, _st = self._vm(pages, bad_write_at=IMOLA)   # writes to that page never stick
        call("c10_life", 1, cfg=[3])
        self.check_image(pages, 0)               # nothing left patched anywhere

    def test_off_after_foreign_value_leaves_it(self):
        pages = fixture()
        call, _st = self._vm(pages)
        call("c10_life", 1, cfg=[1])
        pages[(MODE[0]) & ~0xFFF][MODE[0] & 0xFFF] = 0x77   # somebody else changed it
        call("c10_life", 0)
        self.assertEqual(read_phys(pages, MODE[0], 1), b"\x77")   # not overwritten


@unittest.skipUnless(AVCAM.is_file(), "needs .lab/bins/av-cam.bin from the user's dump")
class Cine10bFirmware(unittest.TestCase):
    """The fixture and the .mod's stock bytes must equal the real FW 2.00 image."""

    def test_stock_matches_dump(self):
        raw = AVCAM.read_bytes()
        pages = fixture()
        for pa, data in expected(0).items():
            self.assertEqual(raw[pa - AV_PA: pa - AV_PA + len(data)], data, hex(pa))
        self.assertEqual(struct.unpack_from("<III", raw, 0)[1], 0x4C49524F)
        self.assertEqual(struct.unpack_from("<2I", raw, 0xB8), (0x64587400, 0xCA5C0))
        self.assertLess(max(expected(0)) + 26, AV_PA + len(raw))
        del pages

    def test_patched_thumb_branches_land_on_stock_targets(self):
        # Anchor: stock bhi at +4 and patched beq at +2 must reach the same fall-out address.
        t_stock = ANCHOR + 4 + 4 + 0x1A * 2
        t_beq = ANCHOR + 2 + 4 + 0x1B * 2
        self.assertEqual(t_stock, t_beq)
        # patched 'b' (0xe017) at +6 reaches the str.w r3,[r4,#0xe60] two halfwords after the movs
        t_b = ANCHOR + 6 + 4 + 0x17 * 2
        raw = AVCAM.read_bytes()
        self.assertEqual(raw[t_b - AV_PA: t_b - AV_PA + 4].hex(), "c4f8603e")   # str.w r3,[r4,#0xe60]


if __name__ == "__main__":
    unittest.main()
