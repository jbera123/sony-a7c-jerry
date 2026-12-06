"""Offline checks for ScreenColor.mod (ILCE-7C FW 2.00): build, pack layout and a Unicorn run of
sc_life / sc_cfg with stubbed dlsym and libBizFw calls. Firmware anchor checks run only when the
gitignored .lab/bins dump is present."""

import json
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_MODE_THUMB, Uc
from unicorn import arm_const as A

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "src" / "mods" / "screen_color" / "build_a7c.sh"
BINS = ROOT / ".lab" / "bins"

DLSYM_PLT = 0x05D00000 + 0x0010C60C
NAMES = [
    "_ZN17OBJAVBBCBASECLASS5VdfChC1Et",
    "_ZN17OBJAVBBCBASECLASS5VdfChD1Ev",
    "_ZN3VDF28VDF_PRM_DISP_SET_PANEL_COLORC1Ev",
    "_ZN3VDF33VDF_PRM_DISP_GET_PANEL_COLOR_COMPC1Ev",
    "_ZN17OBJAVBBCBASECLASS5VdfCh13setPanelColorERKN3VDF28VDF_PRM_DISP_SET_PANEL_COLORE",
    "_ZN17OBJAVBBCBASECLASS5VdfCh13getPanelColorERN3VDF33VDF_PRM_DISP_GET_PANEL_COLOR_COMPE",
]
LAST_ERR_OFF = 0x2C


@unittest.skipUnless(shutil.which("arm-linux-gnueabi-gcc"), "ARM cross toolchain not installed")
class ScreenColorBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        out = Path(cls.tmp.name)
        subprocess.run(["bash", str(BUILD), str(out)], check=True, capture_output=True, text=True)
        cls.pack = json.loads((out / "pack.json").read_text())
        cls.mod = (out / "ScreenColor.mod").read_bytes()
        elf = ELFFile(open(out / "sc.elf", "rb"))
        cls.text = elf.get_section_by_name(".text").data()
        cls.syms = {s.name: s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols()}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_header_flags_and_single_reloc(self):
        magic, version, flags = struct.unpack_from("<III", self.mod, 0)
        self.assertEqual(magic, 0x444F4D53)
        self.assertEqual(version, 2)
        self.assertEqual(flags, 4 | 32)  # RELOC + SUBMENU, no hooks, not ACTION
        name = self.mod[12:44].split(b"\0")[0]
        self.assertEqual(name, b"Screen Color")
        hook_count = struct.unpack_from("<I", self.mod, 64)[0]
        self.assertEqual(hook_count, 0)
        # Only one word may refer to the firmware: the dlsym PLT entry in libObj.so.
        self.assertEqual([(w["value"], w["lib"]) for w in self.pack["reloc_words"]],
                         [(hex(DLSYM_PLT), "libObj.so")])
        self.assertIn(b"SMNU", self.mod)
        self.assertIn(b"Color step", self.mod)

    def _run(self):
        BASE, STUB, STACK = 0x40000000, 0x50000000, 0x60000000
        code = bytearray(self.text)
        off = bytes(code).index(struct.pack("<I", DLSYM_PLT))
        struct.pack_into("<I", code, off, STUB)  # what RLC1 does on the camera, pointing at a stub
        u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        u.mem_map(BASE, 0x10000)
        u.mem_write(BASE, bytes(code))
        u.mem_map(STUB, 0x1000)
        u.mem_map(STACK, 0x10000)
        u.mem_write(STUB, b"\x1e\xff\x2f\xe1")  # ARM bx lr
        fa = {n: STUB + 0x100 + i * 0x10 for i, n in enumerate(NAMES)}
        for a in fa.values():
            u.mem_write(a, b"\x70\x47")  # Thumb bx lr
        bss = BASE + self.syms["__smod_bss"]
        u.mem_write(bss, b"\0" * 512)
        st = {"lcd": 7, "evf": 6, "get_ret": 0, "log": []}

        def cstr(a):
            b = bytes(u.mem_read(a, 160))
            return b[: b.index(0)].decode()

        def hook(_u, addr, _size, _d):
            r0, r1 = u.reg_read(A.UC_ARM_REG_R0), u.reg_read(A.UC_ARM_REG_R1)
            if addr == STUB:
                self.assertEqual(r0, 0)  # RTLD_DEFAULT
                u.reg_write(A.UC_ARM_REG_R0, fa[cstr(r1)] | 1)
                return
            for n, a in fa.items():
                if addr != a:
                    continue
                if n.endswith("C1Et"):
                    self.assertEqual(r1, 0x2A)
                elif "SET_PANEL_COLORC1" in n:
                    u.mem_write(r0, b"\xaa" * 8 + b"\0" * 4)
                elif "COMPC1" in n:
                    u.mem_write(r0, b"\xbb" * 8 + b"\0" * 8)
                elif "setPanelColor" in n:
                    b = bytes(u.mem_read(r1, 12))
                    self.assertEqual(b[:8], b"\xaa" * 8)  # constructor header kept
                    st["log"].append(("set", b[8], b[9]))
                    u.reg_write(A.UC_ARM_REG_R0, 0)
                elif "getPanelColor" in n:
                    u.mem_write(r1 + 8, bytes([st["lcd"], st["evf"]]))
                    st["log"].append(("get",))
                    u.reg_write(A.UC_ARM_REG_R0, st["get_ret"])

        u.hook_add(UC_HOOK_CODE, hook)

        def intr(_u, _no, _d):  # svc from sc_log: count calls, answer open() with -EBADF
            st["svc"] = st.get("svc", 0) + 1
            u.reg_write(A.UC_ARM_REG_R0, 0xFFFFFFF7)

        u.hook_add(UC_HOOK_INTR, intr)

        def call(sym, arg, cfg=None):
            if cfg is not None:
                u.mem_write(bss, bytes([cfg]))
            u.mem_write(STUB + 0x800, b"\x00\xbf")
            u.reg_write(A.UC_ARM_REG_SP, STACK + 0x8000)
            u.reg_write(A.UC_ARM_REG_R0, arg)
            u.reg_write(A.UC_ARM_REG_LR, (STUB + 0x800) | 1)
            u.emu_start((BASE + self.syms[sym]) | 1, STUB + 0x800, count=200000)
            out, st["log"] = st["log"], []
            return out

        def last_err():
            return struct.unpack("<i", bytes(u.mem_read(bss + LAST_ERR_OFF, 4)))[0]

        return st, call, last_err

    def test_on_edit_off_restores_saved_steps(self):
        st, call, _ = self._run()
        self.assertEqual(call("sc_life", 1, cfg=4), [("get",), ("set", 3, 12)])
        self.assertEqual(call("sc_cfg", 2, cfg=0), [("set", 3, 0)])
        self.assertEqual(call("sc_life", 0), [("set", 1, 7), ("set", 2, 6)])
        self.assertEqual(call("sc_cfg", 2, cfg=5), [])  # no change while OFF

    def test_equal_saved_steps_restore_with_both(self):
        st, call, _ = self._run()
        st.update(lcd=6, evf=6)
        self.assertEqual(call("sc_life", 1, cfg=1), [("get",), ("set", 3, 3)])
        self.assertEqual(call("sc_life", 0), [("set", 3, 6)])

    def test_fail_closed_when_get_fails_or_reply_out_of_range(self):
        st, call, last_err = self._run()
        st["get_ret"] = 1
        self.assertEqual(call("sc_life", 1, cfg=5), [("get",)])
        self.assertEqual(last_err(), -2)
        self.assertEqual(call("sc_life", 0), [])
        st.update(get_ret=0, lcd=16)
        self.assertEqual(call("sc_life", 1), [("get",)])
        self.assertEqual(last_err(), -3)

    def test_out_of_range_index_falls_back_to_step_6(self):
        _, call, _ = self._run()
        self.assertEqual(call("sc_life", 1, cfg=9), [("get",), ("set", 3, 6)])


@unittest.skipUnless((BINS / "libObj.so").exists() and (BINS / "extra" / "libBizFw.so").exists(),
                     "needs the FW 2.00 dump in .lab/bins")
class ScreenColorFirmwareAnchors(unittest.TestCase):
    def test_dlsym_plt_entry(self):
        elf = ELFFile(open(BINS / "libObj.so", "rb"))
        plt = elf.get_section_by_name(".plt")
        off = 0x0010C60C - plt["sh_addr"]
        a, b, c = struct.unpack_from("<III", plt.data(), off)

        def rot(w):
            imm, r = w & 0xFF, ((w >> 8) & 0xF) * 2
            return ((imm >> r) | (imm << (32 - r))) & 0xFFFFFFFF

        self.assertEqual(0x0010C60C + 8 + rot(a) + rot(b) + (c & 0xFFF), 0x013D08D4)
        rel = elf.get_section_by_name(".rel.plt")
        dyn = elf.get_section_by_name(".dynsym")
        got = {r["r_offset"]: dyn.get_symbol(r["r_info_sym"]).name for r in rel.iter_relocations()}
        self.assertEqual(got[0x013D08D4], "dlsym")

    def test_libbizfw_exports(self):
        elf = ELFFile(open(BINS / "extra" / "libBizFw.so", "rb"))
        names = {s.name for s in elf.get_section_by_name(".dynsym").iter_symbols() if s["st_shndx"] != "SHN_UNDEF"}
        for n in NAMES:
            self.assertIn(n, names)


if __name__ == "__main__":
    unittest.main()
