"""Offline verification & Unicorn Thumb/ARM tests for ILCE-7C FW 2.00 LookPicker.mod & zvc_ctl.elf."""

import hashlib
import json
import struct
import subprocess
import sys
import unittest
from pathlib import Path

from elftools.elf.elffile import ELFFile
import unicorn as uc
from unicorn import arm_const as A

ROOT = Path(__file__).resolve().parent.parent
BUILD_DIR = ROOT / ".lab" / "builds" / "look-a7c"
BINS_DIR = ROOT / ".lab" / "bins"
VENDOR_DIR = ROOT / "refs" / "a7c-look-picker" / "vendor"
MOD_PATH = BUILD_DIR / "LookPicker.mod"
CTL_PATH = BUILD_DIR / "zvc_ctl.elf"
SYM_PATH = BUILD_DIR / "lp.sym"

SMOD_MAGIC = 0x444F4D53
RELOC_MAGIC = 0x31434C52
SMOD_V2_FLAG_RELOC = 4
SMOD_V2_FLAG_ACTION = 16
LP_MAGIC = 0x4C504B32  # "LPK2"
BSS_BYTES = 32768

REF_LIBOBJ_LO, REF_LIBOBJ_HI = 0x05D00000, 0x07190000
HOOK_EVENT_PUSH_OFF = 0x0089A0BC
ORIG_EVENT_PUSH = bytes.fromhex("2de9f04184b0044602af0846")

ZVC_FD_SEL = 0x7E57
ZVC_FD_STAT = 0x7E59
ZVC_FD_LOAD = 0x7E5C
ZVC_FD_APPLY = 0x7E5D
ZVC_FD_CATALOG = 0x7E5E
ZVC_CATALOG_DIGEST = 0x5C6715FF
ZVC_CATALOG_COMMIT = 0x100
ZVC_NEUTRAL_WORD = 9 | (9 << 5) | (9 << 10) | (9 << 15) | (0 << 20) | (10 << 24)

KEY_ENTER_PRESS = 0x15010042
KEY_ENTER_REL = 0x15010041
KEY_UP_PRESS = 0x15010052
KEY_DOWN_PRESS = 0x15010062
KEY_RIGHT_PRESS = 0x15010072
KEY_LEFT_PRESS = 0x15010082
KEY_MENU_PRESS = 0x150100F2
KEY_MENU_REL = 0x150100F1
KEY_MENU_EVENT = 0x15010102

LIBOBJ_SYMS = {
    "_ZN2ux6wgtsys6WidgetC1Ev": 0x006192ED,
    "_ZN9GEN_PanelC1Ev": 0x00435FF9,
    "_ZN9GEN_LabelC1Ev": 0x003E8AA9,
    "_ZN2ux6wgtsys6Widget10setLayerIDERKNS_4core2IDE": 0x0061924D,
    "_ZN2ux6wgtsys6Widget11setLocalPosERKNS_4core7Vector2E": 0x0061919D,
    "_ZN2ux6wgtsys6Widget14setFilterColorERKN6stella6CColorE": 0x006191D5,
    "_ZN2ux6wgtsys6Widget13setLocalScaleERKNS_4core7Vector2E": 0x006191F1,
    "_ZN9GEN_Panel7setSizeEff": 0x0043643B,
    "_ZN9GEN_Panel11setEdgeSizeEff": 0x0043641F,
    "_ZN9GEN_Panel18setEdgeColorDirectERKN6stella6CColorE": 0x00435EFB,
    "_ZN9GEN_Label7setSizeEff": 0x003E90E9,
    "_ZN9GEN_Label13setTextDirectEPKc": 0x003E8637,
    "_ZN9GEN_Label18setHorizontalAlignEj": 0x003E86A5,
    "_ZN9GEN_Label16setVerticalAlignE17WGT_VerticalAlign": 0x003E87F3,
    "_ZN9GEN_Label7setFontEj": 0x003E8717,
    "_ZN9GEN_Panel14setColorDirectERKN6stella6CColorE": 0x00435F31,
    "_ZN2ux6wgtsys5Layer9setActiveEb": 0x0061AE6F,
    "_ZN2ux6wgtsys5Layer8setClearEb": 0x0061AE99,
    "_ZN2ux6wgtsys10WidgetBase10setAnimateEb": 0x00632691,
    "_ZN2ux6wgtsys10WidgetBase9onAnimateEv": 0x00632333,
    "_ZN2ux6wgtsys9LayerBase8moveLastEv": 0x0062D071,
    "_ZN2ux4core2ID5genIDEPKc": 0x0066D49D,
    "_ZN2ux6wgtsys12WidgetSystem15sys_getInstanceEv": 0x0061CA71,
    "_ZN2ux6wgtsys12WidgetSystem11createLayerERKNS_4core2IDE": 0x0061CC89,
    "_ZNK2ux6wgtsys12WidgetSystem8getLayerERKNS_4core2IDE": 0x0061E791,
    "_ZN9GEN_LabelD1Ev": 0x003E94D9,
    "_ZN9GEN_PanelD1Ev": 0x00435F69,
    "_ZN2ux6wgtsys6WidgetD2Ev": 0x006192A9,
    "_ZNK2ux6wgtsys12WidgetSystem24getMousePosInFramebufferEhRsS2_": 0x0061CD59,
    "_ZNK2ux6wgtsys12WidgetSystem13getMouseStateEhh": 0x0061CD85,
    "_ZN10InfraInput11GetInstanceEv": 0x008B8AFD,
    "_ZN10InfraInput14GetEventStatusEiiP16_InfraInputEvent": 0x008B925D,
}


def fnv1a_32(data: bytes, init: int = 0x811C9DC5) -> int:
    h = init
    for b in data:
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h


def parse_smod_v2(blob: bytes):
    magic, ver, flags, name, code_size, fnv, bss, on_off, off_off, hook_count = struct.unpack_from(
        "<III32s6I", blob
    )
    hooks = []
    pos = 68
    for _ in range(hook_count):
        target, size, fix = struct.unpack_from("<IBB", blob, pos)
        orig = blob[pos + 8 : pos + 8 + size]
        tmpl = blob[pos + 24 : pos + 24 + size]
        hooks.append((target, orig, tmpl, fix))
        pos += 40
    code = blob[pos : pos + code_size]
    tail = blob[pos + code_size :]
    return {
        "magic": magic,
        "version": ver,
        "flags": flags,
        "name": name.rstrip(b"\0").decode("ascii"),
        "code_size": code_size,
        "fnv": fnv,
        "bss": bss,
        "on_off": on_off,
        "off_off": off_off,
        "hooks": hooks,
        "code": code,
        "tail": tail,
    }


def parse_rlc1(tail: bytes):
    magic, nlib, nrel = struct.unpack_from("<IHH", tail, 0)
    assert magic == RELOC_MAGIC
    pos = 8
    libs = []
    for _ in range(nlib):
        lo, hi, name_raw = struct.unpack_from("<II24s", tail, pos)
        libs.append((lo, hi, name_raw.split(b"\0", 1)[0].decode("ascii")))
        pos += 32
    rels = list(struct.unpack_from(f"<{nrel}I", tail, pos))
    pos += 4 * nrel
    crc, = struct.unpack_from("<I", tail, pos)
    assert crc == fnv1a_32(tail[:pos])
    return libs, rels


def parse_syms():
    syms = {}
    for line in SYM_PATH.read_text().splitlines():
        parts = line.split()
        if len(parts) == 3:
            syms[parts[2]] = int(parts[0], 16)
    return syms


def enable_vfp(emu: uc.Uc):
    cpacr = emu.reg_read(A.UC_ARM_REG_C1_C0_2)
    emu.reg_write(A.UC_ARM_REG_C1_C0_2, cpacr | (0xF << 20))
    emu.reg_write(A.UC_ARM_REG_FPEXC, 0x40000000)


class TestLookPickerA7C(unittest.TestCase):
    def test_smod_v2_and_abi_gates(self):
        self.assertTrue(MOD_PATH.is_file(), f"Missing {MOD_PATH}")
        self.assertTrue(CTL_PATH.is_file(), f"Missing {CTL_PATH}")
        blob = MOD_PATH.read_bytes()
        mod = parse_smod_v2(blob)
        self.assertEqual(mod["magic"], SMOD_MAGIC)
        self.assertEqual(mod["version"], 2)
        self.assertEqual(mod["flags"], SMOD_V2_FLAG_RELOC | SMOD_V2_FLAG_ACTION)
        self.assertEqual(mod["off_off"], 0)
        self.assertEqual(mod["name"], "Look Picker")
        self.assertEqual(mod["bss"], BSS_BYTES)
        self.assertEqual(fnv1a_32(mod["code"]), mod["fnv"])
        self.assertEqual(len(mod["hooks"]), 1)
        t0, o0, tmpl0, fix0 = mod["hooks"][0]
        self.assertEqual(t0, REF_LIBOBJ_LO + HOOK_EVENT_PUSH_OFF)
        self.assertEqual(o0, ORIG_EVENT_PUSH)
        self.assertEqual(len(tmpl0), 12)
        self.assertEqual(fix0, 8)

        libs, rels = parse_rlc1(mod["tail"])
        self.assertEqual(libs, [(REF_LIBOBJ_LO, REF_LIBOBJ_HI, "libObj.so")])
        self.assertGreaterEqual(len(rels), 23)
        dis = (BUILD_DIR / "lp.dis").read_text()
        self.assertNotIn("movt", dis)

        pack = json.loads((BUILD_DIR / "pack.json").read_text())
        self.assertEqual(pack["name"], "Look Picker")

        for args in (
            ["--mode", "reloc", str(BUILD_DIR / "lp.o")],
            ["--mode", "reloc", str(BUILD_DIR / "lp_tramp.o")],
            ["--mode", "exec", str(CTL_PATH)],
            ["--mode", "kmod", str(VENDOR_DIR / "zvc_fl4.ko")],
        ):
            r = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "verify_elf_abi.py"), *args],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_stock_binary_locks_and_symbols(self):
        libobj_path = BINS_DIR / "libObj.so"
        self.assertEqual(
            hashlib.sha256(libobj_path.read_bytes()).hexdigest(),
            "ac07a5dfb140381bf95813a76794d83437726231a740928e590be8d4ea5dfdbd",
        )
        self.assertEqual(
            hashlib.sha256((VENDOR_DIR / "zvc_fl4.ko").read_bytes()).hexdigest(),
            "cc8bc5de7c0db6a613d11c8b2556f6ad621f3a865814607bc5153db853649963",
        )
        self.assertEqual(
            hashlib.sha256((VENDOR_DIR / "zvc_all_sel1.elf").read_bytes()).hexdigest(),
            "44cf951401996c313be43f75b3a5bf2eab92df3d52857ad8b0bcbfe3bb09ca74",
        )

        with open(libobj_path, "rb") as fh:
            ef = ELFFile(fh)
            dynsym = {
                s.name: s["st_value"]
                for s in ef.get_section_by_name(".dynsym").iter_symbols()
                if s["st_shndx"] != "SHN_UNDEF"
            }
        for name, expected_val in LIBOBJ_SYMS.items():
            self.assertEqual(dynsym.get(name), expected_val, f"Symbol mismatch for {name}")

        raw_libobj = libobj_path.read_bytes()
        self.assertEqual(
            raw_libobj[HOOK_EVENT_PUSH_OFF : HOOK_EVENT_PUSH_OFF + 12],
            ORIG_EVENT_PUSH,
        )
        self.assertEqual(
            raw_libobj[0x0061E7AE:0x0061E7B6],
            bytes.fromhex("b0b500affff7c5ff"),
        )

    def test_unicorn_zvc_ctl_syscalls(self):
        sel_packets = (VENDOR_DIR / "zvc_all_sel1.elf").read_bytes()[0x1000:0xA000]

        def run_cli(argv):
            emu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_ARM)
            enable_vfp(emu)
            with open(CTL_PATH, "rb") as fh:
                ef = ELFFile(fh)
                entry = ef.header["e_entry"]
                for seg in ef.iter_segments():
                    if seg["p_type"] != "PT_LOAD":
                        continue
                    vaddr = seg["p_vaddr"] & ~0xFFF
                    end = (seg["p_vaddr"] + seg["p_memsz"] + 0xFFF) & ~0xFFF
                    emu.mem_map(vaddr, end - vaddr)
                    emu.mem_write(seg["p_vaddr"], seg.data())

            sp = 0x20000000
            emu.mem_map(sp - 0x4000, 0x8000)
            arg_str_addr = sp + 0x100
            ptrs = []
            for a in argv:
                b = a.encode("ascii") + b"\0"
                emu.mem_write(arg_str_addr, b)
                ptrs.append(arg_str_addr)
                arg_str_addr += len(b)
            sp_top = sp - (len(ptrs) + 2) * 4
            emu.mem_write(sp_top, struct.pack(f"<I{len(ptrs)}II", len(ptrs), *ptrs, 0))
            emu.reg_write(A.UC_ARM_REG_SP, sp_top)

            calls = []
            stdout = bytearray()

            def on_intr(u, intno, _):
                if intno != 2:
                    return
                r7 = u.reg_read(A.UC_ARM_REG_R7)
                r0 = u.reg_read(A.UC_ARM_REG_R0)
                r1 = u.reg_read(A.UC_ARM_REG_R1)
                r2 = u.reg_read(A.UC_ARM_REG_R2)
                if r7 == 1:
                    calls.append(("exit", r0))
                    u.emu_stop()
                    return
                if r7 == 4:
                    if r0 in (1, 2):
                        stdout.extend(bytes(u.mem_read(r1, r2)))
                        u.reg_write(A.UC_ARM_REG_R0, r2)
                    elif r0 == ZVC_FD_LOAD:
                        pkt = bytes(u.mem_read(r1, r2))
                        calls.append(("FD_LOAD", r2, pkt))
                        u.reg_write(A.UC_ARM_REG_R0, 0)
                    else:
                        calls.append((r0, r1, r2))
                        u.reg_write(A.UC_ARM_REG_R0, 0)

            emu.hook_add(uc.UC_HOOK_INTR, on_intr)
            emu.emu_start(entry, 0, count=200000)
            return calls, stdout.decode("ascii", "replace")

        calls_load, out_load = run_cli(["zvc_ctl", "load"])
        loads = [c for c in calls_load if c[0] == "FD_LOAD"]
        self.assertEqual(len(loads), 18)
        for idx, (_, size, pkt) in enumerate(loads):
            self.assertEqual(size, 2048)
            self.assertEqual(pkt, sel_packets[idx * 2048 : (idx + 1) * 2048])
        self.assertEqual(calls_load[0], (ZVC_FD_CATALOG, 0, 18))
        self.assertIn((ZVC_FD_CATALOG, ZVC_CATALOG_DIGEST, ZVC_CATALOG_COMMIT), calls_load)
        self.assertIn((ZVC_FD_APPLY, ZVC_NEUTRAL_WORD, 0), calls_load)
        self.assertIn(("exit", 0), calls_load)
        self.assertIn("ZVC_LOAD_OK count=18 apply0_rc=0", out_load)

        calls_apply, out_apply = run_cli(["zvc_ctl", "apply", "13"])
        self.assertIn((ZVC_FD_APPLY, ZVC_NEUTRAL_WORD, 13), calls_apply)
        self.assertIn(("exit", 0), calls_apply)
        self.assertIn("ZVC_APPLY slot=13 rc=0", out_apply)

    def test_unicorn_look_picker_relocated_ui_dpad_and_touch(self):
        blob = MOD_PATH.read_bytes()
        mod = parse_smod_v2(blob)
        libs, rels = parse_rlc1(mod["tail"])
        syms = parse_syms()

        libobj_base = 0x06031000  # non-zero shifted base (+0x331000, same as qemu-a7c)
        bias = libobj_base - REF_LIBOBJ_LO
        mod_base = 0x04A00000

        code = bytearray(mod["code"])
        for word_ref in rels:
            off = word_ref & 0x00FFFFFF
            val = struct.unpack_from("<I", code, off)[0] + bias
            struct.pack_into("<I", code, off, val)

        emu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_ARM)
        enable_vfp(emu)

        # Map mod + BSS, libObj stub page(s), and runtime objects/stack
        emu.mem_map(mod_base, 0x20000)
        emu.mem_write(mod_base, bytes(code))
        bss_base = mod_base + len(code)

        # Map relocated libObj spans used by hooks and stubs
        emu.mem_map(libobj_base + 0x003E0000, 0x00060000)  # GEN_Label / GEN_Panel
        emu.mem_map(libobj_base + 0x00610000, 0x00070000)  # wgtsys / ID
        emu.mem_map(libobj_base + 0x00890000, 0x00030000)  # EventManager / InfraInput

        # Patch EventManager::push hook template from SMOD v2
        hk_target, hk_orig, hk_tmpl, hk_fix = mod["hooks"][0]
        hk_addr = hk_target + bias
        emu.mem_write(hk_addr, hk_orig)
        tmpl = bytearray(hk_tmpl)
        fn_off = struct.unpack_from("<I", tmpl, hk_fix)[0]
        struct.pack_into("<I", tmpl, hk_fix, mod_base + fn_off)
        emu.mem_write(hk_addr, bytes(tmpl))

        # Build mock WidgetBase vtable (orig - 2 .. orig + 40), slot 32 == onAnimate
        DATA_BASE = 0x18000000
        emu.mem_map(DATA_BASE, 0x10000)
        WIDGET_VT_MEM = DATA_BASE + 0x100
        on_anim_rel = libobj_base + LIBOBJ_SYMS["_ZN2ux6wgtsys10WidgetBase9onAnimateEv"]
        struct.pack_into("<I", (buf := bytearray(44 * 4)), (2 + 32) * 4, on_anim_rel)
        emu.mem_write(WIDGET_VT_MEM, bytes(buf))
        WIDGET_VPTR = WIDGET_VT_MEM + 8

        SYS_OBJ = DATA_BASE + 0x1000
        KEYS_OBJ = DATA_BASE + 0x1100
        LAYER_UI = DATA_BASE + 0x1200
        LAYER_TICK = DATA_BASE + 0x1300
        EV_OBJ = DATA_BASE + 0x2000
        MGR_OBJ = DATA_BASE + 0x2100
        SP_TOP = 0x20010000
        SENTINEL = 0x30000000
        emu.mem_map(0x20000000, 0x20000)
        emu.mem_map(SENTINEL, 0x1000)
        emu.mem_write(SENTINEL, b"\xfe\xe7" * 8)

        # Write bx lr at every stub entry so Unicorn intercepts via UC_HOOK_CODE
        stub_addrs = {name: libobj_base + (off & ~1) for name, off in LIBOBJ_SYMS.items()}
        destroy_layer_addr = libobj_base + 0x0061E7AE
        orig_cont_addr = libobj_base + HOOK_EVENT_PUSH_OFF + 12  # 0x89a0c8
        for addr in list(stub_addrs.values()) + [destroy_layer_addr, orig_cont_addr]:
            emu.mem_write(addr, b"\x70\x47")  # Thumb bx lr

        state = {
            "staging_count": 0,
            "staging_slots": 0,
            "catalog_count": 0,
            "loaded_pkts": [],
            "applied": [],
            "layers_created": [],
            "layers_by_id": {},
            "layer_active": {},
            "dtor_calls": 0,
            "move_last_calls": 0,
            "animate_calls": [],
            "texts": {},
            "colors": {},
            "orig_events": [],
            "mouse_state": 6,
            "mouse_x": 0,
            "mouse_y": 0,
            "menu_key_down": 0,
            "poll_keys": {},
        }

        def read_cstr(u, p):
            raw = bytes(u.mem_read(p, 96))
            return raw.split(b"\0", 1)[0].decode("ascii", "replace")

        cur_tid = [777]
        ui_stub_set = set(stub_addrs.values()) | {destroy_layer_addr}

        def on_code(u, address, _size, _ud):
            if address in ui_stub_set and cur_tid[0] != 777:
                raise RuntimeError(f"Off-thread ux::wgtsys call at {address:#x} from tid={cur_tid[0]}")
            if address == stub_addrs["_ZN2ux6wgtsys12WidgetSystem15sys_getInstanceEv"]:
                u.reg_write(A.UC_ARM_REG_R0, SYS_OBJ)
            elif address == stub_addrs["_ZN10InfraInput11GetInstanceEv"]:
                u.reg_write(A.UC_ARM_REG_R0, KEYS_OBJ)
            elif address == stub_addrs["_ZN2ux4core2ID5genIDEPKc"]:
                name = read_cstr(u, u.reg_read(A.UC_ARM_REG_R0))
                u.reg_write(A.UC_ARM_REG_R0, fnv1a_32(name.encode("ascii")))
            elif address == stub_addrs["_ZN2ux6wgtsys12WidgetSystem11createLayerERKNS_4core2IDE"]:
                lid = struct.unpack("<I", bytes(u.mem_read(u.reg_read(A.UC_ARM_REG_R1), 4)))[0]
                if lid in state["layers_by_id"]:
                    raise RuntimeError(f"Duplicate Layer ID {lid:#x}")
                handle = LAYER_UI if not state["layers_created"] or len(state["layers_by_id"]) == 0 else LAYER_TICK
                state["layers_created"].append(lid)
                state["layers_by_id"][lid] = handle
                u.reg_write(A.UC_ARM_REG_R0, handle)
            elif address == stub_addrs["_ZNK2ux6wgtsys12WidgetSystem8getLayerERKNS_4core2IDE"]:
                lid = struct.unpack("<I", bytes(u.mem_read(u.reg_read(A.UC_ARM_REG_R1), 4)))[0]
                u.reg_write(A.UC_ARM_REG_R0, state["layers_by_id"].get(lid, 0))
            elif address == destroy_layer_addr:
                lid = struct.unpack("<I", bytes(u.mem_read(u.reg_read(A.UC_ARM_REG_R1), 4)))[0]
                state["layers_by_id"].pop(lid, None)
            elif address in (
                stub_addrs["_ZN9GEN_LabelD1Ev"],
                stub_addrs["_ZN9GEN_PanelD1Ev"],
                stub_addrs["_ZN2ux6wgtsys6WidgetD2Ev"],
            ):
                state["dtor_calls"] += 1
            elif address == stub_addrs["_ZN2ux6wgtsys5Layer9setActiveEb"]:
                state["layer_active"][u.reg_read(A.UC_ARM_REG_R0)] = u.reg_read(A.UC_ARM_REG_R1)
            elif address == stub_addrs["_ZN2ux6wgtsys9LayerBase8moveLastEv"]:
                state["move_last_calls"] += 1
            elif address == stub_addrs["_ZN2ux6wgtsys10WidgetBase10setAnimateEb"]:
                state["animate_calls"].append(u.reg_read(A.UC_ARM_REG_R1))
            elif address == stub_addrs["_ZN2ux6wgtsys6WidgetC1Ev"]:
                obj = u.reg_read(A.UC_ARM_REG_R0)
                u.mem_write(obj, struct.pack("<I", WIDGET_VPTR))
            elif address == stub_addrs["_ZN9GEN_Label7setFontEj"]:
                obj = u.reg_read(A.UC_ARM_REG_R0)
                u.mem_write(obj + 0x1F4, struct.pack("<I", 0x12345678))
            elif address == stub_addrs["_ZN9GEN_Label13setTextDirectEPKc"]:
                obj = u.reg_read(A.UC_ARM_REG_R0)
                state["texts"][obj] = read_cstr(u, u.reg_read(A.UC_ARM_REG_R1))
            elif address == stub_addrs["_ZN9GEN_Panel14setColorDirectERKN6stella6CColorE"]:
                obj = u.reg_read(A.UC_ARM_REG_R0)
                state["colors"][obj] = tuple(bytes(u.mem_read(u.reg_read(A.UC_ARM_REG_R1), 4)))
            elif address == stub_addrs["_ZNK2ux6wgtsys12WidgetSystem24getMousePosInFramebufferEhRsS2_"]:
                u.mem_write(u.reg_read(A.UC_ARM_REG_R2), struct.pack("<h", state["mouse_x"]))
                u.mem_write(u.reg_read(A.UC_ARM_REG_R3), struct.pack("<h", state["mouse_y"]))
            elif address == stub_addrs["_ZNK2ux6wgtsys12WidgetSystem13getMouseStateEhh"]:
                u.reg_write(A.UC_ARM_REG_R0, state["mouse_state"])
            elif address == stub_addrs["_ZN10InfraInput14GetEventStatusEiiP16_InfraInputEvent"]:
                key_id = u.reg_read(A.UC_ARM_REG_R2)
                if key_id == 0x150100F0:
                    u.reg_write(A.UC_ARM_REG_R0, state["menu_key_down"])
                else:
                    u.reg_write(A.UC_ARM_REG_R0, state["poll_keys"].get(key_id, 0))
            elif address == orig_cont_addr:
                # Reached from lp_orig_event_push: r0 == ev, r4 == mgr, sp+0x10+4 == lr
                ev = u.reg_read(A.UC_ARM_REG_R0)
                ev_id = struct.unpack("<I", bytes(u.mem_read(ev + 4, 4)))[0]
                state["orig_events"].append(ev_id)
                sp_cur = u.reg_read(A.UC_ARM_REG_SP)
                u.reg_write(A.UC_ARM_REG_SP, sp_cur + 0x10)
                regs = struct.unpack("<6I", bytes(u.mem_read(sp_cur + 0x10, 24)))
                u.reg_write(A.UC_ARM_REG_SP, sp_cur + 0x28)
                u.reg_write(A.UC_ARM_REG_R4, regs[0])
                u.reg_write(A.UC_ARM_REG_R5, regs[1])
                u.reg_write(A.UC_ARM_REG_R6, regs[2])
                u.reg_write(A.UC_ARM_REG_R7, regs[3])
                u.reg_write(A.UC_ARM_REG_R8, regs[4])
                u.reg_write(A.UC_ARM_REG_LR, regs[5])
                u.reg_write(A.UC_ARM_REG_R0, 1)

        tick_ms = [100]

        def on_intr(u, intno, _):
            if intno != 2:
                return
            r7 = u.reg_read(A.UC_ARM_REG_R7)
            r0 = u.reg_read(A.UC_ARM_REG_R0)
            r1 = u.reg_read(A.UC_ARM_REG_R1)
            r2 = u.reg_read(A.UC_ARM_REG_R2)
            if r7 == 224:  # gettid
                u.reg_write(A.UC_ARM_REG_R0, cur_tid[0])
            elif r7 == 263:  # clock_gettime
                tick_ms[0] += 25
                u.mem_write(r1, struct.pack("<II", tick_ms[0] // 1000, (tick_ms[0] % 1000) * 1000000))
                u.reg_write(A.UC_ARM_REG_R0, 0)
            elif r7 == 5:  # open log
                u.reg_write(A.UC_ARM_REG_R0, -2)
            elif r7 == 4:  # write
                if r0 == ZVC_FD_LOAD:
                    if state["staging_count"] == 0:
                        u.reg_write(A.UC_ARM_REG_R0, (-22) & 0xFFFFFFFF)
                    else:
                        pkt = bytes(u.mem_read(r1, r2))
                        slot_idx = struct.unpack_from("<I", pkt, 0)[0]
                        state["staging_slots"] |= (1 << slot_idx)
                        state["loaded_pkts"].append(pkt)
                        u.reg_write(A.UC_ARM_REG_R0, 0)
                elif r0 == ZVC_FD_CATALOG:
                    if state["catalog_count"] == 0 and state["staging_count"] == 0 and 1 <= r2 <= 24:
                        state["staging_count"] = r2
                        state["staging_slots"] = 0
                        u.reg_write(A.UC_ARM_REG_R0, 0)
                    elif r2 == ZVC_CATALOG_COMMIT and state["staging_count"] > 0 and state["staging_slots"] == (1 << state["staging_count"]) - 1:
                        state["catalog_count"] = state["staging_count"]
                        state["staging_count"] = 0
                        state["staging_slots"] = 0
                        u.reg_write(A.UC_ARM_REG_R0, 0)
                    else:
                        u.reg_write(A.UC_ARM_REG_R0, (-22) & 0xFFFFFFFF)
                elif r0 == ZVC_FD_APPLY:
                    if (r1 >> 28) != 0 or r2 > state["catalog_count"]:
                        u.reg_write(A.UC_ARM_REG_R0, (-22) & 0xFFFFFFFF)
                    else:
                        state["applied"].append((r1, r2))
                        u.reg_write(A.UC_ARM_REG_R0, 0)
                else:
                    u.reg_write(A.UC_ARM_REG_R0, r2)

        emu.hook_add(uc.UC_HOOK_CODE, on_code)
        emu.hook_add(uc.UC_HOOK_INTR, on_intr)

        def call(addr, r0=0, r1=0, r2=0):
            emu.reg_write(A.UC_ARM_REG_SP, SP_TOP)
            emu.reg_write(A.UC_ARM_REG_R0, r0)
            emu.reg_write(A.UC_ARM_REG_R1, r1)
            emu.reg_write(A.UC_ARM_REG_R2, r2)
            emu.reg_write(A.UC_ARM_REG_LR, SENTINEL | 1)
            emu.emu_start(addr | 1, SENTINEL, count=500000)
            return emu.reg_read(A.UC_ARM_REG_R0)

        # 1. Enable LookPicker via lp_life(1) -> auto-catalog 18 packets + open UI
        rc = call(mod_base + (mod["on_off"] & ~1), 1)
        self.assertEqual(rc, 0)
        self.assertEqual(state["catalog_count"], 18)
        self.assertEqual(len(state["loaded_pkts"]), 18)
        self.assertEqual(state["applied"][-1], (ZVC_NEUTRAL_WORD, 0))
        self.assertEqual(len(state["layers_created"]), 2)
        self.assertEqual(state["layer_active"][LAYER_UI], 1)
        self.assertEqual(state["layer_active"][LAYER_TICK], 1)
        self.assertEqual(state["animate_calls"][-1], 1)

        st_magic = struct.unpack_from("<I", bytes(emu.mem_read(bss_base, 4)))[0]
        st_text = bytes(emu.mem_read(bss_base + 4, 16)).split(b"\x00", 1)[0]
        self.assertEqual(st_magic, 0x46534C31)
        self.assertEqual(st_text, b"Off")
        magic, attached, visible, cursor, scroll_top, sel, last_sel, strength10 = struct.unpack_from(
            "<I7i", bytes(emu.mem_read(bss_base + 20, 32))
        )
        self.assertEqual(
            (magic, attached, visible, cursor, scroll_top, sel, last_sel, strength10),
            (LP_MAGIC, 1, 1, 0, 0, 0, 1, 10),
        )

        # 2. Simulate mlv2 post_menu_key() first KEY_MENU_EVENT on Input thread (888) -> forwarded
        def send_event(ev_id):
            emu.mem_write(EV_OBJ, struct.pack("<II", 0, ev_id))
            cur_tid[0] = 888
            try:
                return call(hk_addr, MGR_OBJ, EV_OBJ, 0)
            finally:
                cur_tid[0] = 777

        send_event(KEY_MENU_EVENT)
        self.assertEqual(state["orig_events"], [KEY_MENU_EVENT])

        ticker_addr = bss_base + syms["lp_life"]  # locate ticker via struct scan for LP_MAGIC? No, vptr!
        # Read vtable[34] inside ticker_buf to call lp_tick via actual hooked vtable!
        bss_bytes = bytes(emu.mem_read(bss_base, BSS_BYTES))
        # Find where vtable+2 is stored (ticker_buf[0])
        vt_ptr = None
        for off in range(0, BSS_BYTES - 4, 4):
            val = struct.unpack_from("<I", bss_bytes, off)[0]
            if bss_base < val < bss_base + BSS_BYTES:
                # Check if val + 32*4 holds lp_tick inside mod_base..mod_base+len(code)
                fn_cand = struct.unpack_from("<I", bss_bytes, (val - bss_base) + 32 * 4)[0]
                if mod_base < fn_cand < mod_base + len(code):
                    vt_ptr = (bss_base + off, fn_cand)
                    break
        self.assertIsNotNone(vt_ptr, "Widget vtable override not found in __smod_bss")
        ticker_obj, tick_fn = vt_ptr

        prev_moves = state["move_last_calls"]
        call(tick_fn, ticker_obj)
        self.assertGreater(state["move_last_calls"], prev_moves)

        # 3. Live Preview on Scroll (Input thread 888 queues 13 DOWN presses, UI thread 777 drains in 1 frame!)
        for _ in range(13):
            self.assertEqual(send_event(KEY_DOWN_PRESS), 0)
        call(tick_fn, ticker_obj)
        self.assertEqual(state["applied"][-1], (ZVC_NEUTRAL_WORD, 13))
        self.assertTrue(any("FILM | Velvia 100%" in t for t in state["texts"].values()))
        self.assertTrue(any("13/18" in t for t in state["texts"].values()))

        # 3b. Live Strength adjust: LEFT x2 -> 80% (strength10=8), RIGHT x1 -> 90% (strength10=9)
        self.assertEqual(send_event(KEY_LEFT_PRESS), 0)
        self.assertEqual(send_event(KEY_LEFT_PRESS), 0)
        call(tick_fn, ticker_obj)
        word_80 = (ZVC_NEUTRAL_WORD & ~(0xF << 24)) | (8 << 24)
        self.assertEqual(state["applied"][-1], (word_80, 13))
        self.assertTrue(any("STRENGTH  80%" in t for t in state["texts"].values()))
        self.assertEqual(send_event(KEY_RIGHT_PRESS), 0)
        call(tick_fn, ticker_obj)
        word_90 = (ZVC_NEUTRAL_WORD & ~(0xF << 24)) | (9 << 24)
        self.assertEqual(state["applied"][-1], (word_90, 13))

        # 4. Touch interactions: FILM tab (x=500,y=70)->slot 9, GR tab (x=580,y=70)->slot 17, A/B compare, liveview tap
        def tap_xy(x, y):
            state["mouse_x"], state["mouse_y"], state["mouse_state"] = x, y, 5
            call(tick_fn, ticker_obj)
            state["mouse_state"] = 6
            call(tick_fn, ticker_obj)

        tap_xy(500, 70)  # FILM tab -> slot 9 (Classic Chrome)
        self.assertEqual(state["applied"][-1], (word_90, 9))
        self.assertTrue(any("FILM | Classic Chrome 90%" in t for t in state["texts"].values()))

        tap_xy(580, 70)  # GR tab -> slot 17 (GR Positive)
        self.assertEqual(state["applied"][-1], (word_90, 17))
        self.assertTrue(any("GR | GR Positive 90%" in t for t in state["texts"].values()))

        tap_xy(450, 420)  # A/B compare -> temporarily Stock (slot 0)
        self.assertEqual(state["applied"][-1], (word_90, 0))
        self.assertTrue(any("ORIG | A/B Compare" in t for t in state["texts"].values()))
        tap_xy(450, 420)  # A/B compare again -> back to GR Positive (slot 17)
        self.assertEqual(state["applied"][-1], (word_90, 17))

        # 4b. GetEventStatus returning 0x7ffffffe (key absent) must NOT trigger MENU hold
        state["menu_key_down"] = 0x7FFFFFFE
        for _ in range(100):
            call(tick_fn, ticker_obj)
        self.assertEqual(state["layer_active"][LAYER_UI], 1)
        state["menu_key_down"] = 0

        # 5. Physical KEY_MENU_PRESS (0x150100f2) queues close on Input thread, UI thread closes cleanly
        self.assertEqual(send_event(KEY_MENU_PRESS), 0)
        self.assertEqual(send_event(KEY_MENU_REL), 0)
        call(tick_fn, ticker_obj)
        self.assertEqual(state["layer_active"][LAYER_UI], 0)
        st_text = bytes(emu.mem_read(bss_base + 4, 16)).split(b"\x00", 1)[0]
        self.assertEqual(st_text, b"GR Positive 90%")
        send_event(KEY_UP_PRESS)
        self.assertEqual(state["orig_events"], [KEY_MENU_EVENT, KEY_UP_PRESS])

        # 5b. Fast 1-click reopen via lp_life(1) preserves slot 17 + 90% with ZERO createLayer churn!
        prev_layers_created = len(state["layers_created"])
        self.assertEqual(call(mod_base + (mod["on_off"] & ~1), 1), 0)
        self.assertEqual(len(state["layers_created"]), prev_layers_created)
        self.assertEqual(state["layer_active"][LAYER_UI], 1)
        self.assertTrue(any("GR | GR Positive 90%" in t for t in state["texts"].values()))
        # Tap unobstructed liveview (x=120, y=240) closes cleanly while keeping slot 17 + 90%
        state["mouse_state"] = 6
        call(tick_fn, ticker_obj)  # arm touch_ready
        tap_xy(120, 240)
        self.assertEqual(state["layer_active"][LAYER_UI], 0)

        # 6. Direct lp_life(0) teardown -> resets slot 0 (stock) and tears down all 42 widgets + 2 layers
        self.assertEqual(call(mod_base + (mod["on_off"] & ~1), 0), 0)
        self.assertEqual(state["applied"][-1], (ZVC_NEUTRAL_WORD, 0))
        self.assertEqual(state["animate_calls"][-1], 0)
        self.assertEqual(state["dtor_calls"], 42)
        self.assertEqual(state["layers_by_id"], {})

        # 7. Full cold re-enable after teardown via lp_life(1) recreates both layers cleanly
        self.assertEqual(call(mod_base + (mod["on_off"] & ~1), 1), 0)
        self.assertEqual(len(state["layers_by_id"]), 2)


if __name__ == "__main__":
    unittest.main()
