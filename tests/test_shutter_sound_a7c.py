"""Offline checks for ShutterSound.mod (ILCE-7C FW 2.00) and the one-command deploy helper.

- Build: SMOD header, size not a multiple of 512 (USB readback hang).
- Unicorn: ss_sem with a zeroed bss (the core zeroes it on every ON while Screen Color may still
  chain into ss_sem) must tail-call im.elf's PLT stub 0x9118 instead of address 0.
- tools/a7c_mod_test_deploy.py: sound rules (WAV convert, 32-byte blocks, 512 padding, max 3),
  and an --all --dry-run that never touches USB.
"""

import importlib.util
import json
import math
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "src" / "mods" / "shutter_sound" / "build_a7c.sh"
HELPER = ROOT / "tools" / "a7c_mod_test_deploy.py"
OSAL_IM_PLT = 0x9118
SEM_REAL_OFF = 48          # struct ss_state: cfg[4] + 11 words


def load_helper():
    spec = importlib.util.spec_from_file_location("a7c_mod_test_deploy", HELPER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_wav(path, ms, rate=48000, ch=2):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(rate)
        n = int(rate * ms / 1000)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i * 0.1))) * ch for i in range(n)))


@unittest.skipUnless(shutil.which("arm-linux-gnueabi-gcc"), "ARM cross toolchain not installed")
class ShutterSoundBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        out = Path(cls.tmp.name)
        subprocess.run(["bash", str(BUILD), str(out)], check=True, capture_output=True, text=True)
        cls.pack = json.loads((out / "pack.json").read_text())
        cls.mod = (out / "ShutterSound.mod").read_bytes()
        cls.elf_path = out / "ss.elf"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_header_and_size(self):
        magic, version = struct.unpack_from("<II", self.mod, 0)
        self.assertEqual(magic, 0x444F4D53)
        self.assertEqual(version, 2)
        self.assertEqual(self.mod[12:44].split(b"\0")[0], b"Shutter Sound")
        self.assertNotEqual(len(self.mod) % 512, 0)

    def test_prebuilt_matches_build(self):
        pre = (ROOT / "src" / "mods" / "shutter_sound" / "prebuilt" / "ShutterSound.mod").read_bytes()
        self.assertEqual(pre, self.mod, "rebuild and copy the prebuilt mod")

    def _run_sem(self, sem_real):
        try:
            from elftools.elf.elffile import ELFFile
            from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB, Uc
            from unicorn import arm_const as A
        except ImportError:
            self.skipTest("unicorn / pyelftools not installed")
        with open(self.elf_path, "rb") as f:
            elf = ELFFile(f)
            text = elf.get_section_by_name(".text")
            code, text_addr = text.data(), text["sh_addr"]
            syms = {s.name: s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols()}
        BASE, STUB, STACK = 0x40000000, 0x50000000, 0x60000000
        u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        u.mem_map(0x8000, 0x2000)
        u.mem_write(OSAL_IM_PLT, b"\x1e\xff\x2f\xe1")    # ARM bx lr: the im.elf PLT stub
        u.mem_map(BASE, 0x20000)
        u.mem_write(BASE + text_addr, code)
        u.mem_map(STUB, 0x1000)
        u.mem_write(STUB, b"\x1e\xff\x2f\xe1")           # ARM bx lr: a bound real function
        u.mem_write(STUB + 0x800, b"\x00\xbf")
        u.mem_map(STACK, 0x10000)
        bss = BASE + syms["__smod_bss"]
        u.mem_write(bss, b"\0" * 256)                    # what the core leaves after ON
        u.mem_write(bss + SEM_REAL_OFF, struct.pack("<I", sem_real))
        hits = []
        u.hook_add(UC_HOOK_CODE, lambda _u, a, _s, _d: hits.append(a), begin=0x8000, end=0x9FFF)
        u.hook_add(UC_HOOK_CODE, lambda _u, a, _s, _d: hits.append(a), begin=STUB, end=STUB + 4)
        u.reg_write(A.UC_ARM_REG_SP, STACK + 0x8000)
        for r, v in ((A.UC_ARM_REG_R0, 0x11), (A.UC_ARM_REG_R1, 0x22), (A.UC_ARM_REG_R2, 0x33),
                     (A.UC_ARM_REG_R3, 0x44)):
            u.reg_write(r, v)
        u.reg_write(A.UC_ARM_REG_LR, (STUB + 0x800) | 1)
        u.emu_start((BASE + syms["ss_sem"]) | 1, STUB + 0x800, count=20000)
        args = [u.reg_read(r) for r in (A.UC_ARM_REG_R0, A.UC_ARM_REG_R1, A.UC_ARM_REG_R2, A.UC_ARM_REG_R3)]
        return hits, args, u.reg_read(A.UC_ARM_REG_SP) - (STACK + 0x8000)

    def test_zeroed_state_falls_back_to_plt(self):
        hits, args, sp = self._run_sem(0)
        self.assertEqual(hits, [OSAL_IM_PLT])
        self.assertEqual(args, [0x11, 0x22, 0x33, 0x44])  # arguments passed through untouched
        self.assertEqual(sp, 0)                          # tail call: stack balanced

    def test_bound_real_is_used(self):
        hits, args, sp = self._run_sem(0x50000000)
        self.assertEqual(hits, [0x50000000])
        self.assertEqual(args, [0x11, 0x22, 0x33, 0x44])
        self.assertEqual(sp, 0)


class DeployHelperRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = load_helper()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.d = Path(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_wav_is_converted(self):
        p = self.d / "a.wav"
        write_wav(p, 80)
        b = self.h.sound_bytes(p)
        self.assertEqual(len(b), 1920)                  # 80 ms at 24 kHz, whole 32-byte blocks

    def test_bin_rules(self):
        ok = self.d / "ok.bin"
        ok.write_bytes(bytes(1024))
        self.assertEqual(len(self.h.sound_bytes(ok)), 1056)   # 512-multiple padded by one block
        odd = self.d / "odd.bin"
        odd.write_bytes(bytes(33))
        with self.assertRaises(SystemExit):
            self.h.sound_bytes(odd)
        big = self.d / "big.bin"
        big.write_bytes(bytes(self.h.MAX_SOUND + 32))
        with self.assertRaises(SystemExit):
            self.h.sound_bytes(big)
        mp3 = self.d / "x.mp3"
        mp3.write_bytes(b"ID3")
        with self.assertRaises(SystemExit):
            self.h.sound_bytes(mp3)

    def test_folder_order_and_limit(self):
        sd = self.d / "sounds"
        sd.mkdir()
        for n in ("B.bin", "a.bin", "README.md"):
            (sd / n).write_bytes(bytes(64))
        got = self.h.collect_sounds([], [sd])
        self.assertEqual([p.name for p in got], ["a.bin", "B.bin"])
        dests = [d for d, _ in self.h.read_sounds(got)]
        self.assertEqual(dests, ["/tmp_bt/mods/ss_custom1.bin", "/tmp_bt/mods/ss_custom2.bin"])
        (sd / "c.bin").write_bytes(bytes(64))
        (sd / "d.bin").write_bytes(bytes(64))
        with self.assertRaises(SystemExit):
            self.h.collect_sounds([], [sd])

    def test_all_dry_run_lists_every_prebuilt_mod(self):
        sd = self.d / "dry"
        sd.mkdir()
        write_wav(sd / "1.wav", 50)
        r = subprocess.run([sys.executable, "-I", "-B", str(HELPER), "--all", "--sounds-dir", str(sd), "--dry-run"],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for p in sorted(ROOT.glob("src/mods/*/prebuilt/*.mod")):
            self.assertIn(f"/tmp_bt/mods/{p.name}", r.stdout)
        self.assertIn("/tmp_bt/mods/ss_custom1.bin", r.stdout)
        self.assertIn("camera not touched", r.stdout)


if __name__ == "__main__":
    unittest.main()
