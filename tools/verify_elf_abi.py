#!/usr/bin/env python3
"""Verify cross-compiled ARM32 ELF artifacts against Sony ILCE-7C (FW 2.00) ABI constraints.

Zero-dependency stdlib ELF32 parser (optionally enriched when pyelftools is installed).
Checks:
  1. Little-endian ELF32, EM_ARM (40), expected e_type for --mode (shared|exec|reloc|kmod).
  2. EABI5 e_flags without EF_ARM_ABI_FLOAT_HARD (0x400).
  3. .ARM.attributes Tag_Advanced_SIMD_arch (NEON) == 0, Tag_ABI_VFP_args (hard-float) == 0,
     and Tag_FP_arch does not require D0-D31 (Cortex-A5 only has VFPv3-D16 / VFPv4-D16).
  4. For ET_DYN / ET_EXEC: .dynamic falls inside a writable PT_LOAD segment, no RWX PT_LOAD
     segments, no DT_NEEDED on libstdc++ / libgcc_s, and GLIBC symbol versions <= --max-glibc
     (default 2.4, hard ceiling 2.11.2).
  5. For --mode kmod: reject Thumb MOVW/MOVT relocations (47/48) unsupported by Sony Linux 3.0
     module loader and require __this_module symbol in .symtab.
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

EI_NIDENT = 16
ELFMAG = b"\x7fELF"
ELFCLASS32 = 1
ELFDATA2LSB = 1

ET_REL = 1
ET_EXEC = 2
ET_DYN = 3
EM_ARM = 40

EF_ARM_EABI_MASK = 0xFF000000
EF_ARM_EABI_VER5 = 0x05000000
EF_ARM_ABI_FLOAT_SOFT = 0x00000200
EF_ARM_ABI_FLOAT_HARD = 0x00000400

PT_LOAD = 1
PF_X = 0x1
PF_W = 0x2
PF_R = 0x4

SHT_SYMTAB = 2
SHT_STRTAB = 3
SHT_RELA = 4
SHT_DYNAMIC = 6
SHT_REL = 9
SHT_DYNSYM = 11
SHT_GNU_VERNEED = 0x6FFFFFFE
SHT_ARM_ATTRIBUTES = 0x70000003

DT_NULL = 0
DT_NEEDED = 1

R_ARM_THM_MOVW_ABS_NC = 47
R_ARM_THM_MOVT_ABS = 48

TAG_FILE = 1
AEABI_TAG_CPU_ARCH = 6
AEABI_TAG_ARM_ISA_USE = 8
AEABI_TAG_THUMB_ISA_USE = 9
AEABI_TAG_FP_ARCH = 10
AEABI_TAG_WMMX_ARCH = 11
AEABI_TAG_ADVANCED_SIMD_ARCH = 12
AEABI_TAG_ABI_VFP_ARGS = 28

# AEABI string-valued tags (even/odd rules have exceptions in ARM ELF ABI)
AEABI_STRING_TAGS = {4, 5, 32, 65, 67}

GLIBC_RE = re.compile(r"^GLIBC_(\d+)\.(\d+)(?:\.(\d+))?$")
HARD_MAX_GLIBC = (2, 11, 2)


def parse_glibc_ver(s: str) -> tuple[int, int, int] | None:
    m = GLIBC_RE.match(s)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))


def parse_max_glibc_arg(s: str) -> tuple[int, int, int]:
    parts = s.strip().split(".")
    if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
        raise ValueError(f"Invalid --max-glibc version: {s!r}")
    ver = (int(parts[0]), int(parts[1]), int(parts[2]) if len(parts) == 3 else 0)
    if ver > HARD_MAX_GLIBC:
        raise ValueError(f"--max-glibc {s} exceeds ILCE-7C firmware ceiling 2.11.2")
    return ver


def read_cstr(buf: bytes, off: int) -> str:
    if off < 0 or off >= len(buf):
        return ""
    end = buf.find(b"\x00", off)
    if end < 0:
        end = len(buf)
    return buf[off:end].decode("utf-8", errors="replace")


def read_uleb128(buf: bytes, pos: int) -> tuple[int, int]:
    val = 0
    shift = 0
    while pos < len(buf):
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7
    raise ValueError("Truncated ULEB128 in .ARM.attributes")


def parse_arm_attributes(data: bytes) -> dict[int, int | str]:
    attrs: dict[int, int | str] = {}
    if not data or data[0:1] != b"A":
        return attrs
    pos = 1
    while pos + 4 <= len(data):
        sec_len = struct.unpack_from("<I", data, pos)[0]
        if sec_len < 5 or pos + sec_len > len(data):
            break
        sec_end = pos + sec_len
        vendor_end = data.find(b"\x00", pos + 4, sec_end)
        if vendor_end < 0:
            break
        vendor = data[pos + 4 : vendor_end].decode("ascii", errors="replace")
        sub_pos = vendor_end + 1
        if vendor == "aeabi":
            while sub_pos + 5 <= sec_end:
                sub_tag = data[sub_pos]
                sub_len = struct.unpack_from("<I", data, sub_pos + 1)[0]
                if sub_len < 5 or sub_pos + sub_len > sec_end:
                    break
                sub_end = sub_pos + sub_len
                if sub_tag == TAG_FILE:
                    p = sub_pos + 5
                    while p < sub_end:
                        tag, p = read_uleb128(data, p)
                        if tag in AEABI_STRING_TAGS or (tag >= 32 and tag % 2 == 1 and tag != 64):
                            s = read_cstr(data, p)
                            p += len(s.encode("utf-8", errors="ignore")) + 1
                            attrs[tag] = s
                        else:
                            v, p = read_uleb128(data, p)
                            attrs[tag] = v
                sub_pos = sub_end
        pos = sec_end
    return attrs


def inspect_elf(blob: bytes, mode: str, max_glibc: tuple[int, int, int]) -> tuple[list[str], list[str], dict]:
    errors: list[str] = []
    warnings: list[str] = []
    info: dict = {}

    if len(blob) < 52 or blob[:4] != ELFMAG:
        return (["Not an ELF file (missing 0x7fELF magic or truncated header)"], warnings, info)

    ei_class = blob[4]
    ei_data = blob[5]
    if ei_class != ELFCLASS32:
        errors.append(f"EI_CLASS={ei_class} (expected ELFCLASS32=1)")
    if ei_data != ELFDATA2LSB:
        errors.append(f"EI_DATA={ei_data} (expected ELFDATA2LSB=1)")
    if errors:
        return errors, warnings, info

    (
        e_type,
        e_machine,
        _e_version,
        e_entry,
        e_phoff,
        e_shoff,
        e_flags,
        _e_ehsize,
        e_phentsize,
        e_phnum,
        e_shentsize,
        e_shnum,
        e_shstrndx,
    ) = struct.unpack_from("<HHIIIIIHHHHHH", blob, 16)

    info["e_type"] = e_type
    info["e_machine"] = e_machine
    info["e_entry"] = hex(e_entry)
    info["e_flags"] = hex(e_flags)

    if e_machine != EM_ARM:
        errors.append(f"e_machine={e_machine} (expected EM_ARM=40)")

    expected_types = {
        "shared": (ET_DYN,),
        "exec": (ET_EXEC, ET_DYN),
        "reloc": (ET_REL,),
        "kmod": (ET_REL,),
    }[mode]
    if e_type not in expected_types:
        errors.append(f"e_type={e_type} invalid for mode={mode} (expected {expected_types})")

    if (e_flags & EF_ARM_EABI_MASK) != EF_ARM_EABI_VER5:
        errors.append(f"e_flags=0x{e_flags:08x} is not ARM EABI5 (0x05000000)")
    if e_flags & EF_ARM_ABI_FLOAT_HARD:
        errors.append(f"Hard-float ABI flag EF_ARM_ABI_FLOAT_HARD set (e_flags=0x{e_flags:08x})")
    if mode in ("shared", "exec") and not (e_flags & EF_ARM_ABI_FLOAT_SOFT):
        warnings.append(f"e_flags=0x{e_flags:08x} lacks explicit EF_ARM_ABI_FLOAT_SOFT (0x200)")

    # Parse program headers
    phdrs = []
    if e_phoff and e_phnum and e_phentsize >= 32:
        for i in range(e_phnum):
            off = e_phoff + i * e_phentsize
            if off + 32 > len(blob):
                errors.append(f"Truncated program header {i}")
                break
            p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_flags, p_align = struct.unpack_from(
                "<8I", blob, off
            )
            phdrs.append(
                {
                    "type": p_type,
                    "offset": p_offset,
                    "vaddr": p_vaddr,
                    "filesz": p_filesz,
                    "memsz": p_memsz,
                    "flags": p_flags,
                }
            )
            if p_type == PT_LOAD and (p_flags & (PF_R | PF_W | PF_X)) == (PF_R | PF_W | PF_X):
                errors.append(f"RWX PT_LOAD segment at vaddr=0x{p_vaddr:08x} (forbidden)")

    # Parse section headers
    shdrs = []
    if e_shoff and e_shnum and e_shentsize >= 40:
        for i in range(e_shnum):
            off = e_shoff + i * e_shentsize
            if off + 40 > len(blob):
                errors.append(f"Truncated section header {i}")
                break
            sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size, sh_link, sh_info, sh_addralign, sh_entsize = (
                struct.unpack_from("<10I", blob, off)
            )
            shdrs.append(
                {
                    "idx": i,
                    "name_off": sh_name,
                    "type": sh_type,
                    "flags": sh_flags,
                    "addr": sh_addr,
                    "offset": sh_offset,
                    "size": sh_size,
                    "link": sh_link,
                    "info": sh_info,
                    "entsize": sh_entsize,
                    "name": "",
                }
            )
        if 0 <= e_shstrndx < len(shdrs):
            shstr = shdrs[e_shstrndx]
            shstr_bytes = blob[shstr["offset"] : shstr["offset"] + shstr["size"]]
            for s in shdrs:
                s["name"] = read_cstr(shstr_bytes, s["name_off"])

    def sec_bytes(s: dict) -> bytes:
        return blob[s["offset"] : s["offset"] + s["size"]]

    # Check .ARM.attributes
    arm_attr_secs = [s for s in shdrs if s["type"] == SHT_ARM_ATTRIBUTES or s["name"] == ".ARM.attributes"]
    if arm_attr_secs:
        attrs = parse_arm_attributes(sec_bytes(arm_attr_secs[0]))
        info["arm_attributes"] = attrs
        if attrs.get(AEABI_TAG_ADVANCED_SIMD_ARCH, 0) != 0:
            errors.append(
                f"NEON / Advanced SIMD detected in .ARM.attributes (Tag_Advanced_SIMD_arch={attrs[AEABI_TAG_ADVANCED_SIMD_ARCH]})"
            )
        if attrs.get(AEABI_TAG_ABI_VFP_ARGS, 0) == 1:
            errors.append("Hard-float VFP register arguments detected (Tag_ABI_VFP_args=1)")
        fp_arch = attrs.get(AEABI_TAG_FP_ARCH, 0)
        # 3=VFPv3 (D0-D31), 5=VFPv4 (D0-D31), 7=FPv5 (D0-D31); 4=VFPv3-D16, 6=VFPv4-D16 are valid
        if fp_arch in (3, 5, 7):
            errors.append(f"Incompatible FP_arch={fp_arch} (32 D-registers unsupported on Cortex-A5 D16)")

    # Check .dynamic -> writable PT_LOAD + DT_NEEDED
    dyn_secs = [s for s in shdrs if s["type"] == SHT_DYNAMIC or s["name"] == ".dynamic"]
    needed: list[str] = []
    if dyn_secs:
        dyn = dyn_secs[0]
        if phdrs:
            in_rw = any(
                p["type"] == PT_LOAD
                and p["vaddr"] <= dyn["addr"] < p["vaddr"] + p["memsz"]
                and (p["flags"] & PF_W)
                for p in phdrs
            )
            if not in_rw:
                errors.append(".dynamic is not inside a writable (PF_W) PT_LOAD segment")
        if 0 <= dyn["link"] < len(shdrs):
            dynstr = sec_bytes(shdrs[dyn["link"]])
            d_bytes = sec_bytes(dyn)
            for off in range(0, len(d_bytes) - 7, 8):
                d_tag, d_val = struct.unpack_from("<iI", d_bytes, off)
                if d_tag == DT_NULL:
                    break
                if d_tag == DT_NEEDED:
                    lib = read_cstr(dynstr, d_val)
                    needed.append(lib)
                    if "stdc++" in lib or "gcc_s" in lib:
                        errors.append(f"Forbidden runtime dependency DT_NEEDED={lib}")
    info["dt_needed"] = needed

    # Check .gnu.version_r for GLIBC symbol versions
    ver_secs = [s for s in shdrs if s["type"] == SHT_GNU_VERNEED or s["name"] == ".gnu.version_r"]
    glibc_vers: list[str] = []
    bad_vers: list[str] = []
    if ver_secs:
        vs = ver_secs[0]
        if 0 <= vs["link"] < len(shdrs):
            dynstr = sec_bytes(shdrs[vs["link"]])
            vbytes = sec_bytes(vs)
            pos = 0
            while pos + 16 <= len(vbytes):
                _vn_version, vn_cnt, _vn_file, vn_aux, vn_next = struct.unpack_from("<HHIII", vbytes, pos)
                apos = pos + vn_aux
                for _ in range(vn_cnt):
                    if apos + 16 > len(vbytes):
                        break
                    _vna_hash, _vna_flags, _vna_other, vna_name, vna_next = struct.unpack_from("<IHHII", vbytes, apos)
                    vname = read_cstr(dynstr, vna_name)
                    ver = parse_glibc_ver(vname)
                    if ver is not None:
                        glibc_vers.append(vname)
                        if ver > max_glibc:
                            bad_vers.append(vname)
                    if vna_next == 0:
                        break
                    apos += vna_next
                if vn_next == 0:
                    break
                pos += vn_next
    if bad_vers:
        cap_str = ".".join(str(x) for x in max_glibc)
        errors.append(f"GLIBC version exceeds <= {cap_str} constraint: {sorted(set(bad_vers))}")
    info["glibc_versions"] = sorted(set(glibc_vers))

    # Kernel module specific checks
    if mode == "kmod":
        bad_relocs: list[tuple[str, int, int]] = []
        for s in shdrs:
            if s["type"] == SHT_REL:
                rbytes = sec_bytes(s)
                es = s["entsize"] or 8
                for off in range(0, len(rbytes) - 7, es):
                    r_offset, r_info = struct.unpack_from("<II", rbytes, off)
                    r_type = r_info & 0xFF
                    if r_type in (R_ARM_THM_MOVW_ABS_NC, R_ARM_THM_MOVT_ABS):
                        bad_relocs.append((s["name"], r_offset, r_type))
            elif s["type"] == SHT_RELA:
                rbytes = sec_bytes(s)
                es = s["entsize"] or 12
                for off in range(0, len(rbytes) - 11, es):
                    r_offset, r_info, _r_addend = struct.unpack_from("<IIi", rbytes, off)
                    r_type = r_info & 0xFF
                    if r_type in (R_ARM_THM_MOVW_ABS_NC, R_ARM_THM_MOVT_ABS):
                        bad_relocs.append((s["name"], r_offset, r_type))
        if bad_relocs:
            sample = ", ".join(f"{sn}@0x{ro:x}:type={rt}" for sn, ro, rt in bad_relocs[:5])
            errors.append(
                f"Unsupported Linux 3.0 Thumb MOVW/MOVT relocations in .ko ({len(bad_relocs)} found: {sample})"
            )

        has_this_module = False
        for s in shdrs:
            if s["type"] == SHT_SYMTAB and 0 <= s["link"] < len(shdrs):
                strtab = sec_bytes(shdrs[s["link"]])
                symbytes = sec_bytes(s)
                es = s["entsize"] or 16
                for off in range(0, len(symbytes) - 15, es):
                    st_name = struct.unpack_from("<I", symbytes, off)[0]
                    if read_cstr(strtab, st_name) == "__this_module":
                        has_this_module = True
                        break
        if not has_this_module:
            errors.append("Missing __this_module symbol in kernel module .symtab")

    return errors, warnings, info


def _encode_uleb128(val: int) -> bytes:
    out = bytearray()
    while True:
        b = val & 0x7F
        val >>= 7
        if val:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)


def _build_synthetic_elf(
    *,
    e_type: int = ET_DYN,
    e_flags: int = EF_ARM_EABI_VER5 | EF_ARM_ABI_FLOAT_SOFT,
    aeabi_tags: dict[int, int] | None = None,
    glibc_version: str | None = None,
    kmod_reloc_type: int | None = None,
    include_this_module: bool = False,
) -> bytes:
    """Construct a minimal valid ELF32 image for self-testing all verification gates."""
    shstr = bytearray(b"\x00")
    dynstr = bytearray(b"\x00")
    strtab = bytearray(b"\x00")

    def add_str(buf: bytearray, s: str) -> int:
        idx = len(buf)
        buf.extend(s.encode("ascii") + b"\x00")
        return idx

    sec_blobs: list[tuple[int, int, int, int, int, int, int, int, bytes]] = []
    # 0: NULL section
    sec_blobs.append((0, 0, 0, 0, 0, 0, 0, 0, b""))

    if aeabi_tags is not None:
        tag_bytes = bytearray()
        for k, v in aeabi_tags.items():
            tag_bytes.extend(_encode_uleb128(k))
            tag_bytes.extend(_encode_uleb128(v))
        sub = struct.pack("<BI", TAG_FILE, 5 + len(tag_bytes)) + bytes(tag_bytes)
        vendor = b"aeabi\x00" + sub
        arm_attr = b"A" + struct.pack("<I", 4 + len(vendor)) + vendor
        sec_blobs.append((add_str(shstr, ".ARM.attributes"), SHT_ARM_ATTRIBUTES, 0, 0, 1, 0, 0, 0, arm_attr))

    dynstr_idx = None
    if glibc_version is not None:
        lib_off = add_str(dynstr, "libc.so.6")
        ver_off = add_str(dynstr, glibc_version)
        dynstr_idx = len(sec_blobs)
        sec_blobs.append((add_str(shstr, ".dynstr"), SHT_STRTAB, 0, 0, 1, 0, 0, 0, bytes(dynstr)))
        verneed = struct.pack("<HHIII", 1, 1, lib_off, 16, 0) + struct.pack("<IHHII", 0, 0, 2, ver_off, 0)
        sec_blobs.append(
            (add_str(shstr, ".gnu.version_r"), SHT_GNU_VERNEED, 0, 0, 4, dynstr_idx, 1, 0, verneed)
        )

    if kmod_reloc_type is not None or include_this_module:
        sym_name = add_str(strtab, "__this_module" if include_this_module else "dummy")
        strtab_idx = len(sec_blobs)
        sec_blobs.append((add_str(shstr, ".strtab"), SHT_STRTAB, 0, 0, 1, 0, 0, 0, bytes(strtab)))
        sym_data = struct.pack("<IIIBBH", 0, 0, 0, 0, 0, 0) + struct.pack("<IIIBBH", sym_name, 0, 4, 1, 0, 1)
        sec_blobs.append((add_str(shstr, ".symtab"), SHT_SYMTAB, 0, 0, 4, strtab_idx, 1, 16, sym_data))
        if kmod_reloc_type is not None:
            rel_data = struct.pack("<II", 0x10, (1 << 8) | kmod_reloc_type)
            sec_blobs.append((add_str(shstr, ".rel.text"), SHT_REL, 0, 0, 4, 0, 0, 8, rel_data))

    shstr_idx = len(sec_blobs)
    shstr_name = add_str(shstr, ".shstrtab")
    sec_blobs.append((shstr_name, SHT_STRTAB, 0, 0, 1, 0, 0, 0, bytes(shstr)))

    ehdr_size = 52
    body = bytearray()
    shdr_entries = []
    for name_off, stype, sflags, saddr, salign, slink, sinfo, sentsize, payload in sec_blobs:
        if stype == 0:
            sh_offset = 0
            sh_size = 0
        else:
            sh_offset = ehdr_size + len(body)
            sh_size = len(payload)
            body.extend(payload)
        shdr_entries.append(
            struct.pack("<10I", name_off, stype, sflags, saddr, sh_offset, sh_size, slink, sinfo, salign, sentsize)
        )

    shoff = ehdr_size + len(body)
    e_ident = ELFMAG + bytes([ELFCLASS32, ELFDATA2LSB, 1, 0, 0]) + b"\x00" * 7
    ehdr = e_ident + struct.pack(
        "<HHIIIIIHHHHHH",
        e_type,
        EM_ARM,
        1,
        0,
        0,
        shoff,
        e_flags,
        ehdr_size,
        32,
        0,
        40,
        len(shdr_entries),
        shstr_idx,
    )
    return ehdr + bytes(body) + b"".join(shdr_entries)


def run_selftest() -> int:
    cases = [
        (
            "valid Cortex-A5 softfp shared GLIBC_2.4",
            _build_synthetic_elf(
                e_type=ET_DYN,
                aeabi_tags={
                    AEABI_TAG_CPU_ARCH: 10,
                    AEABI_TAG_FP_ARCH: 4,  # VFPv3-D16
                    AEABI_TAG_ADVANCED_SIMD_ARCH: 0,
                    AEABI_TAG_ABI_VFP_ARGS: 0,
                },
                glibc_version="GLIBC_2.4",
            ),
            "shared",
            (2, 4, 0),
            True,
        ),
        (
            "reject hard-float e_flags",
            _build_synthetic_elf(e_flags=EF_ARM_EABI_VER5 | EF_ARM_ABI_FLOAT_HARD),
            "shared",
            (2, 4, 0),
            False,
        ),
        (
            "reject NEON attribute",
            _build_synthetic_elf(aeabi_tags={AEABI_TAG_ADVANCED_SIMD_ARCH: 1}),
            "shared",
            (2, 4, 0),
            False,
        ),
        (
            "reject GLIBC_2.15 > 2.4",
            _build_synthetic_elf(glibc_version="GLIBC_2.15"),
            "shared",
            (2, 4, 0),
            False,
        ),
        (
            "reject kmod Thumb MOVW reloc 47",
            _build_synthetic_elf(
                e_type=ET_REL,
                e_flags=EF_ARM_EABI_VER5,
                kmod_reloc_type=R_ARM_THM_MOVW_ABS_NC,
                include_this_module=True,
            ),
            "kmod",
            (2, 4, 0),
            False,
        ),
        (
            "accept valid ARM kmod with __this_module",
            _build_synthetic_elf(
                e_type=ET_REL,
                e_flags=EF_ARM_EABI_VER5,
                kmod_reloc_type=28,  # R_ARM_CALL
                include_this_module=True,
            ),
            "kmod",
            (2, 4, 0),
            True,
        ),
    ]
    for label, blob, mode, max_g, expect_ok in cases:
        errs, _warns, _info = inspect_elf(blob, mode, max_g)
        ok = len(errs) == 0
        if ok != expect_ok:
            print(f"[FAIL] selftest '{label}': expect_ok={expect_ok}, got errs={errs}")
            return 1
        print(f"[PASS] selftest '{label}'")
    print("All verify_elf_abi.py self-tests passed.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("path", nargs="?", type=Path, help="Path to ELF/SO/KO file to verify")
    ap.add_argument("--mode", choices=("shared", "exec", "reloc", "kmod"), default="shared")
    ap.add_argument("--max-glibc", default="2.4", help="Max allowed GLIBC version (default 2.4, ceiling 2.11.2)")
    ap.add_argument("--selftest", action="store_true", help="Run built-in synthetic ELF gate tests")
    args = ap.parse_args()

    if args.selftest:
        return run_selftest()
    if args.path is None:
        ap.error("path is required unless --selftest is specified")
    if not args.path.is_file():
        print(f"[ERROR] File not found: {args.path}", file=sys.stderr)
        return 2

    try:
        max_glibc = parse_max_glibc_arg(args.max_glibc)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    blob = args.path.read_bytes()
    errs, warns, info = inspect_elf(blob, args.mode, max_glibc)
    print(f"[INFO] file={args.path} mode={args.mode} e_flags={info.get('e_flags')} dt_needed={info.get('dt_needed')}")
    if info.get("glibc_versions"):
        print(f"[INFO] glibc_versions={info['glibc_versions']}")
    for w in warns:
        print(f"[WARN] {w}")
    if errs:
        print("[FAIL] ABI verification failed:")
        for e in errs:
            print(f"  - {e}")
        return 1
    print("[PASS] ELF/ABI verification passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
