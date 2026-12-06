"""Offline checks for ScreenColor.mod v2 (ILCE-7C FW 2.00): build, pack layout, and a Unicorn run of
sc_life / sc_cfg with emulated syscalls (/dev/mem mmap of a fake VPH page, /proc/self/maps, GOT
slot). Firmware anchor checks run only when the gitignored .lab/bins dump is present."""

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
OBJ_BASE = 0x05D00000
GOT_SEM = OBJ_BASE + 0x013D0E04
VPH_USER = 0x30000000          # where the fake mmap2 of 0xF3445000 lands
IDENT = [512 << 16, 0, 512 << 16, 0, 512, 1]

# Expected diagonal (R, G, B) per (tint, strength index): rows scaled by 1 - cut * strength.
CUT = [(0, 341, 1024), (1024, 341, 0), (512, 0, 512), (0, 1024, 0)]
STR = [51, 102, 154, 256, 358, 512]


def expected_words(stock, tint, si):
    def c(w, k):
        v = w[4] if k == 8 else (w[k >> 1] if k & 1 else w[k >> 1] >> 16)
        v &= 0x7FF
        return v - 2048 if v & 0x400 else v
    out = []
    coefs = []
    for k in range(9):
        g = 1024 - ((CUT[tint][k // 3] * STR[si]) >> 10)
        v = int(c(stock, k) * g / 1024)          # C division truncates toward zero
        coefs.append(max(-1024, min(1023, v)) & 0x7FF)
    for i in range(4):
        out.append((stock[i] & ~0x07FF07FF) | (coefs[2 * i] << 16) | coefs[2 * i + 1])
    out.append((stock[4] & ~0x7FF) | coefs[8])
    out.append(stock[5] | 1)
    return out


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
        self.assertEqual(flags, 4 | 32)  # RELOC + SUBMENU
        self.assertEqual(self.mod[12:44].split(b"\0")[0], b"Screen Color")
        self.assertEqual([(w["value"], w["lib"]) for w in self.pack["reloc_words"]],
                         [(hex(DLSYM_PLT), "libObj.so")])
        for s in (b"SMNU", b"Tint", b"Strength", b"Magenta"):
            self.assertIn(s, self.mod)
        self.assertNotEqual(len(self.mod) % 512, 0)  # USB readback hang on 512-multiples

    def _vm(self, stock, ones=False):
        BASE, STUB, STACK = 0x40000000, 0x50000000, 0x60000000
        code = bytearray(self.text)
        off = bytes(code).index(struct.pack("<I", DLSYM_PLT))
        struct.pack_into("<I", code, off, STUB)
        u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        u.mem_map(BASE, 0x10000)
        u.mem_write(BASE, bytes(code))
        u.mem_map(STUB, 0x1000)
        u.mem_map(STACK, 0x10000)
        u.mem_write(STUB, b"\x1e\xff\x2f\xe1")           # ARM bx lr (dlsym stub)
        u.mem_write(STUB + 0x200, b"\x70\x47")           # real osal_wai_sem_tmo stub
        u.mem_map(OBJ_BASE, 0x1000)
        u.mem_write(OBJ_BASE, b"\x7fELF")
        u.mem_map(GOT_SEM & ~0xFFF, 0x1000)
        u.mem_write(GOT_SEM, struct.pack("<I", OBJ_BASE + 0x100))   # lazy: points at the PLT
        u.mem_map(VPH_USER, 0x1000)
        words = [0xFFFFFFFF] * 6 if ones else stock
        u.mem_write(VPH_USER + 0x300, struct.pack("<6I", *words))
        bss = BASE + self.syms["__smod_bss"]
        u.mem_write(bss, b"\0" * 256)
        maps = (f"{OBJ_BASE:08x}-{OBJ_BASE + 0x1000000:08x} r-xp 00000000 1f:07 12 /lib/libObj.so\n"
                f"{GOT_SEM & ~0xFFFF:08x}-{(GOT_SEM & ~0xFFFF) + 0x20000:08x} rw-p 013c0000 1f:07 12"
                f" /lib/libObj.so\n").encode()
        st = {"fds": {}, "maps": maps, "unmapped": [], "dlsym": []}

        def cstr(a):
            b = bytes(u.mem_read(a, 160))
            return b[: b.index(0)].decode()

        def code_hook(_u, addr, _size, _d):
            if addr == STUB:
                name = cstr(u.reg_read(A.UC_ARM_REG_R1))
                st["dlsym"].append(name)
                u.reg_write(A.UC_ARM_REG_R0, (STUB + 0x200) | 1 if name == "osal_wai_sem_tmo" else 0)

        u.hook_add(UC_HOOK_CODE, code_hook, begin=STUB, end=STUB + 4)

        def intr(_u, _no, _d):
            n = u.reg_read(A.UC_ARM_REG_R7)
            r0, r1, r2 = (u.reg_read(r) for r in (A.UC_ARM_REG_R0, A.UC_ARM_REG_R1, A.UC_ARM_REG_R2))
            ret = 0
            if n == 5:      # open
                path = cstr(r0)
                if path == "/dev/mem":
                    self.assertEqual(r1, 2 | 0x101000)     # O_RDWR | O_SYNC
                    ret = 3
                elif path == "/proc/self/maps":
                    ret = 4
                    st["mpos"] = 0
                else:
                    ret = 0xFFFFFFF7                       # log file: -EBADF
            elif n == 3:    # read (maps only)
                chunk = st["maps"][st["mpos"]: st["mpos"] + r2]
                st["mpos"] += len(chunk)
                u.mem_write(r1, chunk)
                ret = len(chunk)
            elif n == 192:  # mmap2
                self.assertEqual(u.reg_read(A.UC_ARM_REG_R5), 0xF3445000 // 0x1000)
                ret = VPH_USER
            elif n == 91:   # munmap
                st["unmapped"].append(r0)
            elif n == 263:  # clock_gettime
                u.mem_write(r1, b"\0" * 8)
            u.reg_write(A.UC_ARM_REG_R0, ret)

        u.hook_add(UC_HOOK_INTR, intr)

        def call(sym, arg, cfg=None):
            if cfg is not None:
                u.mem_write(bss, bytes(cfg))
            u.mem_write(STUB + 0x800, b"\x00\xbf")
            u.reg_write(A.UC_ARM_REG_SP, STACK + 0x8000)
            u.reg_write(A.UC_ARM_REG_R0, arg)
            u.reg_write(A.UC_ARM_REG_LR, (STUB + 0x800) | 1)
            u.emu_start((BASE + self.syms[sym]) | 1, STUB + 0x800, count=500000)

        def regs():
            return list(struct.unpack("<6I", bytes(u.mem_read(VPH_USER + 0x300, 24))))

        def slot():
            return struct.unpack("<I", bytes(u.mem_read(GOT_SEM, 4)))[0]

        return u, st, call, regs, slot, bss

    def test_on_every_option_off_restores(self):
        stock = list(IDENT)
        _u, st, call, regs, slot, _bss = self._vm(stock)
        call("sc_life", 1, cfg=[0, 3])
        self.assertEqual(regs(), expected_words(stock, 0, 3))
        self.assertEqual(slot(), (self.syms["sc_sem"] + 0x40000000) | 1)    # heartbeat hooked
        self.assertIn("osal_wai_sem_tmo", st["dlsym"])
        for t in range(4):
            for si in range(6):
                call("sc_cfg", 2, cfg=[t, si])
                self.assertEqual(regs(), expected_words(stock, t, si), (t, si))
        call("sc_life", 0)
        self.assertEqual(regs(), stock)
        self.assertEqual(slot(), 0x50000200 | 1)  # real function back in the slot
        self.assertEqual(st["unmapped"], [VPH_USER])

    def test_non_identity_stock_and_m8_low_field(self):
        # Off-diagonal and negative coefficients, extra bits outside the fields kept.
        def pk(hi, lo):
            return ((hi & 0x7FF) << 16) | (lo & 0x7FF)
        stock = [pk(600, -40) | 0x80008000, pk(10, -20), pk(500, 30), pk(-5, 7), 480 | 0x8000, 1 | 0x10]
        _u, _st, call, regs, _slot, _bss = self._vm(stock)
        call("sc_life", 1, cfg=[1, 5])
        self.assertEqual(regs(), expected_words(stock, 1, 5))
        call("sc_life", 0)
        self.assertEqual(regs(), stock)

    def test_disabled_stock_starts_from_identity(self):
        stock = [0, 0, 0, 0, 0, 0x10]          # matrix off
        _u, _st, call, regs, _slot, _bss = self._vm(stock)
        call("sc_life", 1, cfg=[3, 5])
        base = list(IDENT)
        base[5] = 0x11
        self.assertEqual(regs(), expected_words(base, 3, 5))
        call("sc_life", 0)
        self.assertEqual(regs(), stock)

    def test_all_ones_page_is_left_alone(self):
        _u, st, call, regs, slot, _bss = self._vm(IDENT, ones=True)
        call("sc_life", 1, cfg=[0, 5])
        self.assertEqual(regs(), [0xFFFFFFFF] * 6)
        self.assertEqual(slot(), OBJ_BASE + 0x100)    # no hook
        self.assertEqual(st["unmapped"], [VPH_USER])


@unittest.skipUnless((BINS / "av-cam.bin").is_file(), "needs .lab/bins/av-cam.bin from the user's dump")
class ScreenColorFirmware(unittest.TestCase):
    def test_vph_matrix_setters(self):
        raw = (BINS / "av-cam.bin").read_bytes()
        base = 0x635C6000
        # SetMatrix(u16 m[9]) stores m0..m7 through setters, then tail-calls the m8 setter.
        f = raw[0x63DE26FA - base: 0x63DE2738 - base]
        self.assertEqual(f[:6], bytes.fromhex("10b5 0446 0088".replace(" ", "")))
        # Every setter loads the 0xF3445300 page base from a literal.
        self.assertGreaterEqual(raw.count(struct.pack("<I", 0xF3445300)), 9)


if __name__ == "__main__":
    unittest.main()
