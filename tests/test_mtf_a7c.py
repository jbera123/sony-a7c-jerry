"""Offline verification & Unicorn Thumb tests for ILCE-7C FW 2.00 MenuTouchFull.mod v3."""

import hashlib
import json
import struct
import unittest
from pathlib import Path

from elftools.elf.elffile import ELFFile
import unicorn as uc
from unicorn import arm_const as A

ROOT = Path(__file__).resolve().parent.parent
BUILD_DIR = ROOT / ".lab" / "builds" / "mtf-a7c"
BINS_DIR = ROOT / ".lab" / "bins"
MOD_PATH = BUILD_DIR / "MenuTouchFull.mod"
SYM_PATH = BUILD_DIR / "mtf.sym"

SMOD_MAGIC = 0x444F4D53
RELOC_MAGIC = 0x31434C52  # "RLC1"
SMOD_V2_FLAG_RELOC = 4
MT_FULL_MAGIC = 0x4D544632
MT_FULL_VERSION = 3
STATE_BYTES = 640

REF_LIBOBJ_LO, REF_LIBOBJ_HI = 0x05D00000, 0x07190000
REF_VU2_LO, REF_VU2_HI = 0x155E6000, 0x16385000
REF_CC_LO, REF_CC_HI = 0x17000000, 0x180E0000

HOOK_REL = REF_LIBOBJ_LO + 0x0061DA88
HOOK_PRS = REF_LIBOBJ_LO + 0x0061DB94
ORIG_REL = bytes.fromhex("2de9f04788b04ff014080122")
ORIG_PRS = bytes.fromhex("2de9f04788b04ff014090122")

GET_SYSTEM = REF_LIBOBJ_LO + 0x0061CA70
GET_POS = REF_LIBOBJ_LO + 0x0061CD58
WGT_LOOKUP = REF_LIBOBJ_LO + 0x005F7272
WGT_IS_HIT = REF_LIBOBJ_LO + 0x00618DC0
WGT_INH_MODE = REF_LIBOBJ_LO + 0x00632554
VIEW_GET_WGT = REF_LIBOBJ_LO + 0x0040C704
VIEW_MGR_SLOT = REF_LIBOBJ_LO + 0x01488FDC
EVMGR_SLOT = REF_LIBOBJ_LO + 0x01488EA0
OP_NEW = REF_LIBOBJ_LO + 0x001084D0
EV_CTOR = REF_LIBOBJ_LO + 0x00898B10
EVMGR_PUSH = REF_LIBOBJ_LO + 0x0089A0BC

MENU_BINDING = REF_VU2_LO + 0x007FA02C
MENU_REFRESH = REF_VU2_LO + 0x007FA718
MENU_REFRESH_TABS = REF_VU2_LO + 0x007FA970
MENU_MAIN_STATE = REF_VU2_LO + 0x007F90F4
POPUP_OPEN = REF_VU2_LO + 0x007E26F0
POPUP_UP = REF_VU2_LO + 0x007F9F46
POPUP_DOWN = REF_VU2_LO + 0x007F9F70
POPUP_SET_ROW = REF_VU2_LO + 0x007E3AA0
POPUP_GET_COUNT = REF_VU2_LO + 0x007E2F74
POPUP_APPLY = REF_VU2_LO + 0x002D8FC4
FN_EXISTS = REF_VU2_LO + 0x004A15D0
CHECK_FN_BTN = REF_VU2_LO + 0x00820C00
CHECK_FN_BELT = REF_VU2_LO + 0x00831F60
VT_MENU_TAB = REF_VU2_LO + 0x00B70E50
VT_VIEW_SETTING = REF_VU2_LO + 0x00B132C0

VT_SETTING_NODE = REF_CC_LO + 0x00EA7FD8
NODE_SEL_INDEX = REF_CC_LO + 0x00AC7064
NODE_IDX_CHILD = REF_CC_LO + 0x00AC7000
NODE_SET_SEL_IDX = REF_CC_LO + 0x00AC7536

KEY_ENTER = 0x15010042
KEY_UP = 0x15010052
KEY_DOWN = 0x15010062
KEY_RIGHT = 0x15010072
KEY_LEFT = 0x15010082
KEY_WHEEL_CW = 0x15010092
KEY_WHEEL_CCW = 0x150100A2
KEY_MENU = 0x150100F2

FN_BELT_ID = 0xE22901F2
FN_BTN_IDS = (
    0xA50E7508, 0x0267006D, 0x5FBF8BD2, 0xBD181737, 0x2FAC4774, 0x8D04D2D9,
    0xEA5D5E3E, 0x47B5E9A3, 0xBA4A19E0, 0x17A2A545, 0xB8B7006D, 0x441C006D,
)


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
        lo, hi, raw_name = struct.unpack_from("<II24s", tail, pos)
        libs.append((lo, hi, raw_name.split(b"\0", 1)[0].decode("ascii")))
        pos += 32
    words = list(struct.unpack_from(f"<{nrel}I", tail, pos))
    pos += nrel * 4
    want_fnv = struct.unpack_from("<I", tail, pos)[0]
    assert pos + 4 == len(tail)
    assert fnv1a_32(tail[:pos]) == want_fnv
    return libs, words


def read_syms(path: Path) -> dict[str, int]:
    out = {}
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) == 3:
            out[parts[2]] = int(parts[0], 16)
    return out


class TestMenuTouchFullA7C(unittest.TestCase):
    @unittest.skipUnless((BINS_DIR / "BINS_MANIFEST.json").exists(), ".lab/bins not extracted")
    def test_stock_binary_locks_and_symbols(self):
        manifest = json.loads((BINS_DIR / "BINS_MANIFEST.json").read_text())
        expected = {k: v["sha256"] for k, v in manifest["extracted"].items()}
        expected["CautionConfig.so"] = "aea39e6682ed11967c364968498c8140dd2a0c4f7b45b3fd90f1fa659ad8bc44"

        def open_elf(name):
            p = BINS_DIR / name
            raw = p.read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), expected[name], f"{name} sha256")
            with p.open("rb") as f:
                ef = ELFFile(f)
                segs = [
                    (s["p_vaddr"], s["p_filesz"], s["p_offset"])
                    for s in ef.iter_segments()
                    if s["p_type"] == "PT_LOAD"
                ]

                def v2o(va, _segs=segs):
                    for va0, fs, fo in _segs:
                        if va0 <= va < va0 + fs:
                            return va - va0 + fo
                    raise AssertionError(f"{name}: va {va:#x} unmapped")

                ds = {
                    s.name: s["st_value"]
                    for s in ef.get_section_by_name(".dynsym").iter_symbols()
                    if s.name
                }
            return raw, v2o, ds

        lo_raw, lo_v2o, lo_sym = open_elf("libObj.so")
        self.assertEqual(lo_raw[lo_v2o(0x0061DA88) : lo_v2o(0x0061DA88) + 12], ORIG_REL)
        self.assertEqual(lo_raw[lo_v2o(0x0061DB94) : lo_v2o(0x0061DB94) + 12], ORIG_PRS)
        self.assertEqual(lo_sym["_ZN2ux6wgtsys12WidgetSystem15sys_getInstanceEv"], 0x0061CA71)
        self.assertEqual(lo_sym["_ZNK2ux6wgtsys12WidgetSystem24getMousePosInFramebufferEhRsS2_"], 0x0061CD59)
        self.assertEqual(lo_sym["_ZN2ux6wgtlay14WidgetLayouter9getWidgetEjjjRNS0_9ErrorCodeE"], 0x005F7273)
        self.assertEqual(lo_sym["_ZN2ux6wgtsys6Widget5isHitERKNS_4core7Vector2E"], 0x00618DC1)
        self.assertEqual(lo_sym["_ZN8ViewBase9getWidgetEj"], 0x0040C705)
        self.assertEqual(lo_sym["pViewManager"], 0x01488FDC)
        self.assertEqual(lo_sym["g_pEvtMgr"], 0x01488EA0)
        self.assertEqual(lo_sym["_ZN5EventC1Emhh"], 0x00898B11)
        self.assertEqual(lo_sym["_ZN12EventManager4pushEP5Eventb"], 0x0089A0BD)

        vu2_raw, vu2_v2o, vu2_sym = open_elf("viewUnified2.so")
        self.assertEqual(vu2_sym["_ZN15PAS_MenuListTab12setPopupPrevEv"], 0x007F9F47)
        self.assertEqual(vu2_sym["_ZN15PAS_MenuListTab12setPopupNextEv"], 0x007F9F71)
        self.assertEqual(vu2_sym["_ZN15PAS_MenuListTab15openLevel2PopupEP18CmnViewSettingNode"], 0x007FACDD)
        self.assertEqual(vu2_sym["_ZN17PAS_MenuListPopup14closeMenuPopupEv"], 0x007E25F5)
        self.assertEqual(vu2_sym["_ZN27CmnForUseMultipleViewStatus24getFnMenuExistenceStatusEv"], 0x004A15D1)
        self.assertEqual(vu2_sym["_Z19Check_PAS_BtnFnMenuPN2ux6wgtsys6WidgetE"], 0x00820C01)
        self.assertEqual(vu2_sym["_Z26Check_PAS_MenuSelectBeltFnPN2ux6wgtsys6WidgetE"], 0x00831F61)
        rtti_tab = struct.unpack_from("<I", vu2_raw, vu2_v2o(0x00B70E50 - 4))[0]
        rtti_tab_name_va = struct.unpack_from("<I", vu2_raw, vu2_v2o(rtti_tab + 4))[0]
        self.assertTrue(vu2_raw[vu2_v2o(rtti_tab_name_va) : vu2_v2o(rtti_tab_name_va) + 32].startswith(b"15PAS_MenuListTab\0"))
        rtti_vsm = struct.unpack_from("<I", vu2_raw, vu2_v2o(0x00B132C0 - 4))[0]
        rtti_vsm_name_va = struct.unpack_from("<I", vu2_raw, vu2_v2o(rtti_vsm + 4))[0]
        self.assertTrue(vu2_raw[vu2_v2o(rtti_vsm_name_va) : vu2_v2o(rtti_vsm_name_va) + 32].startswith(b"15ViewSettingMenu\0"))

        cc_raw, cc_v2o, cc_sym = open_elf("CautionConfig.so")
        self.assertEqual(cc_sym["_ZTV18CmnViewSettingNode"] + 8, 0x00EA7FD8)
        self.assertEqual(cc_sym["_ZN18CmnViewSettingNode20getSRNumSelectedItemERi"], 0x00AC7065)
        self.assertEqual(cc_sym["_ZN18CmnViewSettingNode17getSubItemBySRNumEiPPS_"], 0x00AC7001)
        self.assertEqual(cc_sym["_ZN18CmnViewSettingNode22setItemSelectedBySRNumEi"], 0x00AC7537)
        zts = cc_sym["_ZTS18CmnViewSettingNode"]
        self.assertTrue(cc_raw[cc_v2o(zts) : cc_v2o(zts) + 32].startswith(b"18CmnViewSettingNode\0"))

    def test_smod_v2_and_reloc_table(self):
        self.assertTrue(MOD_PATH.exists(), f"missing {MOD_PATH}")
        mod = MOD_PATH.read_bytes()
        syms = read_syms(SYM_PATH)
        hdr = parse_smod_v2(mod)

        self.assertEqual(hdr["magic"], SMOD_MAGIC)
        self.assertEqual(hdr["version"], 2)
        self.assertEqual(hdr["name"], "Menu Touch Full")
        self.assertEqual(hdr["flags"] & SMOD_V2_FLAG_RELOC, SMOD_V2_FLAG_RELOC)
        self.assertEqual(hdr["bss"], STATE_BYTES)
        self.assertEqual(syms["__smod_bss"], hdr["code_size"])
        self.assertEqual(hdr["on_off"], syms["mt_life"] | 1)
        self.assertEqual(hdr["off_off"], syms["mt_life"] | 1)
        self.assertEqual(hdr["fnv"], fnv1a_32(hdr["code"]))
        self.assertEqual([(h[0], h[1]) for h in hdr["hooks"]], [(HOOK_REL, ORIG_REL), (HOOK_PRS, ORIG_PRS)])

        libs, rel_words = parse_rlc1(hdr["tail"])
        lib_names = [n for _, _, n in libs]
        self.assertEqual(set(lib_names), {"libObj.so", "viewUnified2.so", "CautionConfig.so"})
        self.assertEqual(libs[lib_names.index("libObj.so")][:2], (REF_LIBOBJ_LO, REF_LIBOBJ_HI))
        self.assertEqual(libs[lib_names.index("viewUnified2.so")][:2], (REF_VU2_LO, REF_VU2_HI))
        self.assertEqual(libs[lib_names.index("CautionConfig.so")][:2], (REF_CC_LO, REF_CC_HI))

        rel_offs = {w & 0xFFFFFF for w in rel_words}
        for roff in rel_offs:
            val = struct.unpack_from("<I", hdr["code"], roff)[0]
            self.assertNotIn(val, (KEY_ENTER, KEY_UP, KEY_DOWN, KEY_RIGHT, KEY_LEFT, KEY_WHEEL_CW, KEY_WHEEL_CCW, KEY_MENU, 0x15010102, 0x17A2A545))
        self.assertGreaterEqual(len(rel_words), 38)

    def _run_unicorn_suite(self, base: int, system: int, biases: dict[str, int]):
        mod = MOD_PATH.read_bytes()
        hdr = parse_smod_v2(mod)
        libs, rel_words = parse_rlc1(hdr["tail"])

        code = bytearray(hdr["code"])
        for w in rel_words:
            off = w & 0xFFFFFF
            lib_name = libs[w >> 24][2]
            val = struct.unpack_from("<I", code, off)[0] + biases[lib_name]
            struct.pack_into("<I", code, off, val & 0xFFFFFFFF)

        b_lo = biases["libObj.so"]
        b_vu2 = biases["viewUnified2.so"]
        b_cc = biases["CautionConfig.so"]

        hook_rel = HOOK_REL + b_lo
        hook_prs = HOOK_PRS + b_lo
        get_sys = GET_SYSTEM + b_lo
        get_pos = GET_POS + b_lo
        wgt_lookup = WGT_LOOKUP + b_lo
        wgt_is_hit = WGT_IS_HIT + b_lo
        wgt_inh_mode = WGT_INH_MODE + b_lo
        view_get_wgt = VIEW_GET_WGT + b_lo
        view_mgr_slot = VIEW_MGR_SLOT + b_lo
        evmgr_slot = EVMGR_SLOT + b_lo
        op_new = OP_NEW + b_lo
        ev_ctor = EV_CTOR + b_lo
        evmgr_push = EVMGR_PUSH + b_lo

        menu_binding = MENU_BINDING + b_vu2
        menu_refresh = MENU_REFRESH + b_vu2
        menu_refresh_tabs = MENU_REFRESH_TABS + b_vu2
        menu_main_state = MENU_MAIN_STATE + b_vu2
        popup_open = POPUP_OPEN + b_vu2
        popup_up = POPUP_UP + b_vu2
        popup_down = POPUP_DOWN + b_vu2
        popup_set_row = POPUP_SET_ROW + b_vu2
        popup_get_count = POPUP_GET_COUNT + b_vu2
        popup_apply = POPUP_APPLY + b_vu2
        fn_exists = FN_EXISTS + b_vu2
        check_fn_btn = CHECK_FN_BTN + b_vu2
        check_fn_belt = CHECK_FN_BELT + b_vu2
        vt_menu_tab = VT_MENU_TAB + b_vu2
        vt_view_setting = VT_VIEW_SETTING + b_vu2

        vt_node = VT_SETTING_NODE + b_cc
        node_sel_idx = NODE_SEL_INDEX + b_cc
        node_idx_child = NODE_IDX_CHILD + b_cc
        node_set_sel_idx = NODE_SET_SEL_IDX + b_cc

        stack, stop, msg = 0x50000000, 0x5F000000, 0x52000000
        menu_obj = 0x53000000
        root_node, tab_node, page_node, popup_node = 0x54000000, 0x54000100, 0x54000200, 0x54000300
        vm_obj, vm_entries, setting_view, fn_view, ev_mgr, ev_heap = (
            0x55000000, 0x55000100, 0x55000200, 0x55001000, 0x55002000, 0x55003000
        )
        fn_belt_wgt = 0x56000000
        fn_btn_wgts = [0x56001000 + i * 0x100 for i in range(12)]
        tab_wgt = menu_obj + 2 * 0x220 + 0x0B9C

        m = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        m.reg_write(A.UC_ARM_REG_C1_C0_2, m.reg_read(A.UC_ARM_REG_C1_C0_2) | 0x00F00000)
        m.reg_write(A.UC_ARM_REG_FPEXC, 0x40000000)
        m.mem_map(base, (hdr["code_size"] + STATE_BYTES + 0x1FFF) & ~0xFFF)
        m.mem_write(base, bytes(code))
        m.mem_write(base + hdr["code_size"] + STATE_BYTES, b"\xA5" * 64)

        mapped_pages = set()
        for addr in (
            hook_rel, hook_prs, get_sys, get_pos, wgt_lookup, wgt_is_hit, wgt_inh_mode,
            view_get_wgt, view_mgr_slot, evmgr_slot, op_new, ev_ctor, evmgr_push,
            menu_binding, menu_refresh, menu_refresh_tabs, menu_main_state, popup_open,
            popup_up, popup_down, popup_set_row, popup_get_count, popup_apply, fn_exists, check_fn_btn, check_fn_belt,
            node_sel_idx, node_idx_child, node_set_sel_idx,
        ):
            pg = addr & ~0xFFF
            for p in (pg, pg + 0x1000):
                if p not in mapped_pages:
                    m.mem_map(p, 0x1000)
                    mapped_pages.add(p)

        m.mem_map(menu_obj, 0x20000)
        m.mem_map(root_node, 0x1000)
        m.mem_map(vm_obj, 0x4000)
        m.mem_map(fn_belt_wgt, 0x3000)

        # Populate menu_obj + nodes + pViewManager + g_pEvtMgr
        m.mem_write(menu_obj + 0x00, struct.pack("<I", vt_menu_tab))
        m.mem_write(menu_obj + 0x1C, struct.pack("<I", menu_obj))
        m.mem_write(menu_obj + 0x21, b"\x02")
        m.mem_write(menu_obj + 0x14C, struct.pack("<I", 0x55))  # vid
        m.mem_write(menu_obj + 0x186AC, struct.pack("<I", root_node))
        m.mem_write(root_node + 0x00, struct.pack("<I", vt_node))
        m.mem_write(root_node + 0x08, struct.pack("<I", 7))
        m.mem_write(tab_node + 0x00, struct.pack("<I", vt_node))
        m.mem_write(tab_node + 0x08, struct.pack("<I", 4))
        m.mem_write(page_node + 0x00, struct.pack("<I", vt_node))
        m.mem_write(page_node + 0x08, struct.pack("<I", 6))
        m.mem_write(popup_node + 0x00, struct.pack("<I", vt_node))
        m.mem_write(popup_node + 0x08, struct.pack("<I", 5))
        popup_base = menu_obj + 0xFB20
        m.mem_write(popup_base + 0x6490, struct.pack("<I", popup_node))
        m.mem_write(popup_base + 0x6480, b"\x05")  # vis_cnt = 5
        m.mem_write(popup_base + 0x648C, b"\x00")  # top = 0

        m.mem_write(view_mgr_slot, struct.pack("<I", vm_obj))
        m.mem_write(evmgr_slot, struct.pack("<I", ev_mgr))
        m.mem_write(vm_obj + 0x00, struct.pack("<I", 2))
        m.mem_write(vm_obj + 0x20, struct.pack("<I", vm_entries))
        # Entry 0: ViewSettingMenu (vid=0x55), Entry 1: ViewFnMenu (vid=0x3c)
        m.mem_write(setting_view + 0x00, struct.pack("<I", vt_view_setting))
        m.mem_write(vm_entries + 0x00, struct.pack("<IIII", 0, setting_view, 0x55, 0))
        m.mem_write(vm_entries + 0x10, struct.pack("<IIII", 0, fn_view, 0x3C, 0))
        m.mem_write(fn_view + 0x178, struct.pack("<I", fn_belt_wgt))
        m.mem_write(fn_view + 0x17C, struct.pack("<I", 0))  # cur_slot = 0
        for i in range(12):
            m.mem_write(fn_view + 0x2CC + i * 8, struct.pack("<I", i + 1))

        for target, orig in ((hook_rel, ORIG_REL), (hook_prs, ORIG_PRS)):
            m.mem_write(target, orig)
            ret = 0x5A if target == hook_rel else 0x6B
            m.mem_write(target + 12, bytes([0x08, 0xB0, ret, 0x20, 0xBD, 0xE8, 0xF0, 0x87]))

        for target, orig, tmpl, fix in hdr["hooks"]:
            patch = bytearray(tmpl)
            if fix != 0xFF:
                struct.pack_into("<I", patch, fix, struct.unpack_from("<I", patch, fix)[0] + base)
            m.mem_write(target + b_lo, bytes(patch))

        m.mem_map(stack - 0x10000, 0x10000)
        m.mem_map(stop, 0x1000)
        m.mem_map(msg, 0x1000)

        calls = []
        pushed_events = []
        state = {
            "sys": system,
            "pos": (100, 200),
            "menu_active": False,
            "popup_open": False,
            "fn_open": False,
            "tab_sel": 1,
            "page_sel": 1,
            "row_sel": 1,
            "popup_count": 5,
            "now_ms": 1000,
            "hit_wgts": set(),
            "hit_boxes": {},
            "ev_seq": 0,
        }

        def unmapped(_m, access, addr, size, value, _):
            raise AssertionError(f"unmapped {addr:#x} pc={m.reg_read(A.UC_ARM_REG_PC):#x}")

        def intr(_m, _intno, _):
            nr = m.reg_read(A.UC_ARM_REG_R7)
            if nr == 224:
                m.reg_write(A.UC_ARM_REG_R0, 777)
            elif nr == 263:
                ts_ptr = m.reg_read(A.UC_ARM_REG_R1)
                ms = state["now_ms"]
                m.mem_write(ts_ptr, struct.pack("<II", ms // 1000, (ms % 1000) * 1000000))
                m.reg_write(A.UC_ARM_REG_R0, 0)
            else:
                raise AssertionError(f"unexpected syscall {nr}")

        def on_code(_m, pc, _size, _):
            if pc == stop:
                m.emu_stop()
            elif pc in (hook_rel + 12, hook_prs + 12):
                want_r8 = pc == hook_rel + 12
                r8 = m.reg_read(A.UC_ARM_REG_R8)
                r9 = m.reg_read(A.UC_ARM_REG_R9)
                r2 = m.reg_read(A.UC_ARM_REG_R2)
                ok = r2 == 1 and ((r8 == 0x14) if want_r8 else (r9 == 0x14))
                calls.append(("orig_rel" if want_r8 else "orig_prs", ok))
            elif pc == get_sys:
                m.reg_write(A.UC_ARM_REG_R0, state["sys"])
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == get_pos:
                r0, r1, r2, r3 = (m.reg_read(r) for r in (A.UC_ARM_REG_R0, A.UC_ARM_REG_R1, A.UC_ARM_REG_R2, A.UC_ARM_REG_R3))
                calls.append(("get_pos", r0, r1))
                m.mem_write(r2, struct.pack("<h", state["pos"][0]))
                m.mem_write(r3, struct.pack("<h", state["pos"][1]))
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == wgt_lookup:
                err_ptr = m.reg_read(A.UC_ARM_REG_R3)
                m.mem_write(err_ptr, struct.pack("<I", 0 if state["menu_active"] else 1))
                m.reg_write(A.UC_ARM_REG_R0, menu_obj if state["menu_active"] else 0)
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == wgt_inh_mode:
                m.reg_write(A.UC_ARM_REG_R0, 2)
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == popup_open:
                m.reg_write(A.UC_ARM_REG_R0, 1 if state["popup_open"] else 0)
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == menu_main_state:
                m.reg_write(A.UC_ARM_REG_R0, 1)
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == node_sel_idx:
                node = m.reg_read(A.UC_ARM_REG_R0)
                out_ptr = m.reg_read(A.UC_ARM_REG_R1)
                val = state["tab_sel"] if node == root_node else (state["page_sel"] if node == tab_node else state["row_sel"])
                m.mem_write(out_ptr, struct.pack("<I", val))
                m.reg_write(A.UC_ARM_REG_R0, 1)
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == node_idx_child:
                node = m.reg_read(A.UC_ARM_REG_R0)
                out_ptr = m.reg_read(A.UC_ARM_REG_R2)
                child = tab_node if node == root_node else page_node
                m.mem_write(out_ptr, struct.pack("<I", child))
                m.reg_write(A.UC_ARM_REG_R0, 1)
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == wgt_is_hit:
                wgt = m.reg_read(A.UC_ARM_REG_R0)
                pt_ptr = m.reg_read(A.UC_ARM_REG_R1)
                hit = wgt in state["hit_wgts"]
                if not hit and wgt in state["hit_boxes"]:
                    px, py = struct.unpack("<ff", bytes(m.mem_read(pt_ptr, 8)))
                    x0, y0, x1, y1 = state["hit_boxes"][wgt]
                    hit = (x0 <= px <= x1) and (y0 <= py <= y1)
                m.reg_write(A.UC_ARM_REG_R0, 1 if hit else 0)
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == node_set_sel_idx:
                node = m.reg_read(A.UC_ARM_REG_R0)
                val = m.reg_read(A.UC_ARM_REG_R1)
                if node == root_node:
                    state["tab_sel"] = val
                elif node == tab_node:
                    state["page_sel"] = val
                elif node == page_node:
                    state["row_sel"] = val
                    m.mem_write(menu_obj + 0x1F8, struct.pack("<I", val - 1))
                calls.append(("set_sel_idx", node, val))
                m.reg_write(A.UC_ARM_REG_R0, 1)
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == menu_binding:
                calls.append(("binding", m.reg_read(A.UC_ARM_REG_R0)))
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == menu_refresh_tabs:
                calls.append(("refresh_tabs", m.reg_read(A.UC_ARM_REG_R0)))
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == menu_refresh:
                calls.append(("refresh", m.reg_read(A.UC_ARM_REG_R0), m.reg_read(A.UC_ARM_REG_R1)))
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == popup_down:
                calls.append(("popup_down", m.reg_read(A.UC_ARM_REG_R0)))
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == popup_up:
                calls.append(("popup_up", m.reg_read(A.UC_ARM_REG_R0)))
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == popup_set_row:
                calls.append(("popup_set_row", m.reg_read(A.UC_ARM_REG_R1)))
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == popup_get_count:
                m.reg_write(A.UC_ARM_REG_R0, state["popup_count"])
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == popup_apply:
                calls.append(("popup_apply", m.reg_read(A.UC_ARM_REG_R0)))
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == fn_exists:
                m.reg_write(A.UC_ARM_REG_R0, 1 if state["fn_open"] else 0)
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == view_get_wgt:
                v = m.reg_read(A.UC_ARM_REG_R0)
                wid = m.reg_read(A.UC_ARM_REG_R1)
                res = 0
                if v == fn_view:
                    if wid == FN_BELT_ID:
                        res = fn_belt_wgt
                    elif wid in FN_BTN_IDS:
                        res = fn_btn_wgts[FN_BTN_IDS.index(wid)]
                m.reg_write(A.UC_ARM_REG_R0, res)
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == check_fn_belt:
                w = m.reg_read(A.UC_ARM_REG_R0)
                m.reg_write(A.UC_ARM_REG_R0, w if w == fn_belt_wgt else 0)
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == check_fn_btn:
                w = m.reg_read(A.UC_ARM_REG_R0)
                m.reg_write(A.UC_ARM_REG_R0, w if w in fn_btn_wgts else 0)
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == op_new:
                addr = ev_heap + (state["ev_seq"] % 32) * 16
                state["ev_seq"] += 1
                m.reg_write(A.UC_ARM_REG_R0, addr)
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == ev_ctor:
                ev_p, ev_id, ev_t = m.reg_read(A.UC_ARM_REG_R0), m.reg_read(A.UC_ARM_REG_R1), m.reg_read(A.UC_ARM_REG_R2)
                m.mem_write(ev_p, struct.pack("<III", 0, ev_id, ev_t))
                m.reg_write(A.UC_ARM_REG_R0, ev_p)
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))
            elif pc == evmgr_push:
                ev_p = m.reg_read(A.UC_ARM_REG_R1)
                _, ev_id, ev_t = struct.unpack("<III", bytes(m.mem_read(ev_p, 12)))
                pushed_events.append((ev_id, ev_t))
                m.reg_write(A.UC_ARM_REG_R0, 1)
                m.reg_write(A.UC_ARM_REG_PC, m.reg_read(A.UC_ARM_REG_LR))

        m.hook_add(uc.UC_HOOK_CODE, on_code)
        m.hook_add(uc.UC_HOOK_INTR, intr)
        m.hook_add(uc.UC_HOOK_MEM_UNMAPPED, unmapped)

        def run(entry, *args):
            for reg, val in zip((A.UC_ARM_REG_R0, A.UC_ARM_REG_R1), args):
                m.reg_write(reg, val)
            sp = stack - 0x100
            m.reg_write(A.UC_ARM_REG_SP, sp)
            m.reg_write(A.UC_ARM_REG_LR, stop | 1)
            m.reg_write(A.UC_ARM_REG_R4, 0x1234)
            m.reg_write(A.UC_ARM_REG_R10, 0x1234)
            m.emu_start(entry | 1, stop, count=200000)
            self.assertEqual(m.reg_read(A.UC_ARM_REG_SP), sp)
            self.assertEqual(m.reg_read(A.UC_ARM_REG_R4), 0x1234)
            self.assertEqual(m.reg_read(A.UC_ARM_REG_R10), 0x1234)
            return m.reg_read(A.UC_ARM_REG_R0)

        def read_state():
            raw = bytes(m.mem_read(base + hdr["code_size"], STATE_BYTES))
            f = struct.unpack_from("<14I", raw)
            keys = (
                "magic", "version", "enabled", "count", "inflight", "capacity",
                "last_action", "last_target", "last_x", "last_y", "last_err",
                "press_x", "press_y", "press_valid",
            )
            return dict(zip(keys, f)), raw

        def make_msg(mouse):
            m.mem_write(msg, bytes(0x14) + bytes([mouse]) + bytes(11))
            return msg

        def tap(x, y, dt_ms=300):
            state["now_ms"] += dt_ms
            state["pos"] = (x, y)
            run(hook_prs, system, make_msg(0))
            run(hook_rel, system, make_msg(0))

        def swipe(x0, y0, x1, y1, dt_ms=300):
            state["now_ms"] += dt_ms
            state["pos"] = (x0, y0)
            run(hook_prs, system, make_msg(0))
            state["pos"] = (x1, y1)
            run(hook_rel, system, make_msg(0))

        def sim_sony_fn_keys(start_slot, events, disabled=()):
            slot = start_slot
            for ev_id, ev_t in events:
                self.assertEqual(ev_t, 4)
                for _ in range(12):
                    if ev_id == KEY_RIGHT:
                        slot = 0 if slot == 11 else slot + 1
                    elif ev_id == KEY_LEFT:
                        slot = 11 if slot == 0 else slot - 1
                    elif ev_id == KEY_DOWN:
                        slot = 0 if slot == 11 else (slot + 6 if slot <= 5 else slot - 5)
                    elif ev_id == KEY_UP:
                        slot = 11 if slot == 0 else (slot - 6 if slot > 5 else slot + 5)
                    else:
                        raise AssertionError(f"unexpected Fn key {ev_id:#x}")
                    if slot not in disabled:
                        break
            return slot

        # 1. Pre-ON forwarding + Lifecycle ON
        self.assertEqual(run(hook_rel, system, make_msg(0)), 0x5A)
        run(base + hdr["on_off"], 1)
        st, _ = read_state()
        self.assertEqual((st["magic"], st["version"], st["enabled"]), (MT_FULL_MAGIC, MT_FULL_VERSION, 2))
        self.assertEqual(bytes(m.mem_read(base + hdr["code_size"] + STATE_BYTES, 64)), b"\xA5" * 64)

        # 2. Top tab-bar tap -> must call refresh_tabs (fixes icon desync!) + clear menu+0x1d8
        state["menu_active"] = True
        m.mem_write(menu_obj + 0x1D8, b"\x01")
        state["hit_wgts"] = {tab_wgt}
        calls.clear()
        tap(240, 36)
        self.assertEqual(state["tab_sel"], 3)
        self.assertEqual(bytes(m.mem_read(menu_obj + 0x1D8, 1)), b"\x00")
        self.assertIn(("binding", menu_obj), calls)
        self.assertIn(("refresh_tabs", menu_obj), calls)
        self.assertIn(("refresh", menu_obj, 0), calls)

        # 2b. Seamless top tab-bar fallback (even when is_hit misses small icon edge) -> tab 7 (Mods)
        state["hit_wgts"] = set()
        calls.clear()
        tap(590, 20)
        self.assertEqual(state["tab_sel"], 7)
        self.assertIn(("refresh_tabs", menu_obj), calls)

        # 3. 1-TAP DIRECT SELECT & ENTER ("一步到位") on unselected row 4 (index 3, y=280)
        state["row_sel"] = 1
        m.mem_write(menu_obj + 0x1F8, struct.pack("<I", 0))
        calls.clear()
        pushed_events.clear()
        tap(200, 280)
        self.assertEqual(state["row_sel"], 4)
        self.assertIn(("binding", menu_obj), calls)
        self.assertIn(("refresh", menu_obj, 0), calls)
        self.assertNotIn(("refresh_tabs", menu_obj), calls)  # fast row-only refresh!
        self.assertEqual(pushed_events, [(KEY_ENTER, 4)])  # a7C ENTER = 0x15010042 (NOT 0x15010052!)

        # 3b. Anti-bounce cooldown (180ms) + cross-state press/release bleed guard (prevents Movie1 Row 0 -> Popup 4K bounce!)
        state["popup_open"] = True
        pushed_events.clear()
        calls.clear()
        tap(200, 130, dt_ms=50)  # 50ms after ROW_ENTER -> must be dropped by 180ms cooldown!
        self.assertEqual(pushed_events, [])
        self.assertEqual([c for c in calls if c[0] == "popup_set_row"], [])

        # Cross-state bleed: press in MAIN, popup opens before release -> must be dropped!
        state["now_ms"] += 300
        state["popup_open"] = False
        state["pos"] = (200, 130)
        run(hook_prs, system, make_msg(0))
        state["popup_open"] = True
        pushed_events.clear()
        run(hook_rel, system, make_msg(0))
        self.assertEqual(pushed_events, [])
        state["popup_open"] = False

        # 4. Bottom-right MENU back icon -> pushes a7C MENU (0x150100f2)
        pushed_events.clear()
        tap(585, 452)
        self.assertEqual(pushed_events, [(KEY_MENU, 4)])

        # 5. Level-2 popup (PAS_MenuListPopup) with SUBCLASS CmnViewSettingNode (e.g. AspectRatio / ImageSize / HighISONR)!
        # Prove rd32(pnode,0) != base MT_VT_SETTING_NODE works AND dynamic popup_get_count() is used instead of raw pnode+8!
        m.mem_write(popup_node + 0x00, struct.pack("<I", vt_node + 0x3130))  # subclass vtable!
        m.mem_write(popup_node + 0x08, struct.pack("<I", 99))  # stale raw field must be ignored!
        state["popup_count"] = 4
        m.mem_write(popup_base + 0x6480, b"\x04")  # vis_cnt = 4
        state["popup_open"] = True
        calls.clear()
        swipe(320, 340, 320, 220)  # dy = -120 -> 2x popup_down
        self.assertEqual([c[0] for c in calls if c[0] == "popup_down"], ["popup_down", "popup_down"])

        # 5a. Exact widget hit on subclass popup row 2 -> sets popup row 2, menu+0x1fc=2, view+0x16c=2, pushes native ENTER!
        calls.clear()
        pushed_events.clear()
        state["hit_wgts"] = {popup_base + 0x1070 + 2 * 0x398}
        tap(320, 240)
        self.assertIn(("popup_set_row", 2), calls)
        self.assertEqual(struct.unpack_from("<I", bytes(m.mem_read(menu_obj + 0x1FC, 4)))[0], 2)
        self.assertEqual(struct.unpack_from("<I", bytes(m.mem_read(setting_view + 0x16C, 4)))[0], 2)
        self.assertEqual(pushed_events, [(KEY_ENTER, 4)])

        # 5b. Wide seamless full-row fallback (blank right side of row 1 at x=480, y=165 when is_hit misses!)
        calls.clear()
        pushed_events.clear()
        state["hit_wgts"] = set()
        tap(480, 165)
        self.assertIn(("popup_set_row", 1), calls)
        self.assertEqual(struct.unpack_from("<I", bytes(m.mem_read(menu_obj + 0x1FC, 4)))[0], 1)
        self.assertEqual(struct.unpack_from("<I", bytes(m.mem_read(setting_view + 0x16C, 4)))[0], 1)
        self.assertEqual(pushed_events, [(KEY_ENTER, 4)])

        # 5c. Bottom-right MENU back icon inside popup (x=530, y=430) -> cancels via a7C MENU 0x150100f2!
        pushed_events.clear()
        tap(530, 430)
        self.assertEqual(pushed_events, [(KEY_MENU, 4)])

        # 5d. Tap outside popup panel (x=30, y=240) -> cancels via a7C MENU 0x150100f2!
        pushed_events.clear()
        tap(30, 240)
        self.assertEqual(pushed_events, [(KEY_MENU, 4)])

        # 6. Fn function menu (ViewFnMenu, zero viewUnified4.so relocation!)
        state["menu_active"] = False
        state["popup_open"] = False
        state["fn_open"] = True

        # 6a. Tap Fn slot 9 (id 0x17a2a545 -- proves --no-reloc under non-zero CautionConfig bias!) from slot 0
        # Exact Sony BFS reaches 9 in <= 3 keys (e.g. LEFT, LEFT, LEFT -> 11, 10, 9)!
        m.mem_write(fn_view + 0x17C, struct.pack("<I", 0))
        state["hit_wgts"] = {fn_btn_wgts[9]}
        pushed_events.clear()
        tap(360, 290)
        self.assertLessEqual(len(pushed_events), 3)
        self.assertEqual(sim_sony_fn_keys(0, pushed_events), 9)

        # 6a2. Rapid bounce 40ms later in Fn must be dropped by 180ms cooldown (no double-stack jump!)
        pushed_events.clear()
        tap(360, 290, dt_ms=40)
        self.assertEqual(pushed_events, [])

        # 6b. Row 1 -> Row 0 same column (slot 9 -> slot 3): MUST be 1x UP (NOT DOWN which lands on 4!)
        m.mem_write(fn_view + 0x17C, struct.pack("<I", 9))
        state["hit_wgts"] = {fn_btn_wgts[3]}
        pushed_events.clear()
        tap(360, 220)
        self.assertEqual(pushed_events, [(KEY_UP, 4)])
        self.assertEqual(sim_sony_fn_keys(9, pushed_events), 3)

        # 6b2. Tap Fn slot 5 from slot 0 -> exact Sony BFS lands on 5 in 2 keys (NOT 1x LEFT which landed on 11!)
        m.mem_write(fn_view + 0x17C, struct.pack("<I", 0))
        state["hit_wgts"] = {fn_btn_wgts[5]}
        pushed_events.clear()
        tap(580, 220)
        self.assertEqual(len(pushed_events), 2)
        self.assertEqual(sim_sony_fn_keys(0, pushed_events), 5)

        # 6b3. Seamless +/-14px gap-probe fallback: finger lands 10px outside slot 4 widget box -> still hits slot 4!
        m.mem_write(fn_view + 0x17C, struct.pack("<I", 0))
        state["hit_wgts"] = set()
        state["hit_boxes"] = {fn_btn_wgts[4]: (430.0, 200.0, 510.0, 260.0)}
        pushed_events.clear()
        tap(420, 230)  # 10px left of box x0=430 -> probe (x+14=434, 230) hits slot 4!
        self.assertEqual(sim_sony_fn_keys(0, pushed_events), 4)
        state["hit_boxes"] = {}

        # 6c. Tap already-selected Fn slot 0 -> ENTER (0x15010042)
        state["hit_wgts"] = {fn_btn_wgts[0]}
        pushed_events.clear()
        tap(60, 220)
        self.assertEqual(pushed_events, [(KEY_ENTER, 4)])

        # 6d. Bottom select belt swipe left (dx=-120) -> 2x WHEEL_CW (0x15010092)
        state["hit_wgts"] = {fn_belt_wgt}
        pushed_events.clear()
        swipe(420, 400, 300, 400)
        self.assertEqual(pushed_events, [(KEY_WHEEL_CW, 4), (KEY_WHEEL_CW, 4)])

        # 6e. Bottom belt left-third tap -> WHEEL_CCW; center tap -> ENTER; top liveview tap -> MENU
        pushed_events.clear()
        tap(120, 400)
        self.assertEqual(pushed_events, [(KEY_WHEEL_CCW, 4)])
        pushed_events.clear()
        tap(320, 400)
        self.assertEqual(pushed_events, [(KEY_ENTER, 4)])
        state["hit_wgts"] = set()
        pushed_events.clear()
        tap(320, 60)
        self.assertEqual(pushed_events, [(KEY_MENU, 4)])

        # 7. Lifecycle OFF
        run(base + hdr["off_off"], 0)
        st, _ = read_state()
        self.assertEqual((st["magic"], st["enabled"]), (0, 0))

    def test_unicorn_reference_and_relocated_layouts(self):
        self._run_unicorn_suite(
            0x40000000,
            0x956F0,
            {"libObj.so": 0, "viewUnified2.so": 0, "CautionConfig.so": 0},
        )
        self._run_unicorn_suite(
            0x48123000,
            0x28AC8,
            {
                "libObj.so": 0x00120000,
                "viewUnified2.so": -0x00240000,
                "CautionConfig.so": 0x00330000,
            },
        )


if __name__ == "__main__":
    unittest.main()
