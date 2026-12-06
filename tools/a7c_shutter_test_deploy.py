#!/usr/bin/env python3
"""One-session camera test for the Shutter Sound mod (sony-a7c-jerry, own code).

Runs the normal locked RAM deploy (release/beta-stage1-ram/deploy_a7c_beta.py, unchanged)
and, in the same USB session, uploads right after the locked payloads (before mlv2 install):
  /tmp_bt/mods/ShutterSound.mod     the picker mod
  /tmp_bt/mods/ss_custom1..3.bin    up to three custom sounds (optional)
Every upload is read back byte for byte by the deployer's own upload function and must pass
its /tmp_bt allowlist. Nothing is written outside /tmp_bt (RAM); power-off undoes everything.

  python tools/a7c_shutter_test_deploy.py --mod ShutterSound.mod [--sound tone.bin ...] --usb-backend libusb1
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPLOYER = ROOT / "release" / "beta-stage1-ram" / "deploy_a7c_beta.py"
MAX_SOUND = 0x7300          # shutter buffer capacity seen on FW 2.00
MAX_MOD = 64 * 1024


def load_deployer():
    spec = importlib.util.spec_from_file_location("deploy_a7c_beta", DEPLOYER)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["deploy_a7c_beta"] = mod
    spec.loader.exec_module(mod)
    return mod


def read_extras(mod_path: Path, sounds: list[Path]) -> list[tuple[str, bytes]]:
    data = mod_path.read_bytes()
    if data[:4] != b"SMOD" or len(data) > MAX_MOD:
        raise SystemExit(f"{mod_path} is not an SMOD file or is too big")
    # A file whose size is a whole number of 512-byte USB packets made the deployer's readback
    # time out on the camera (2026-12-06, 4608 B). Refuse such a mod; pad such a sound instead.
    if len(data) % 512 == 0:
        raise SystemExit(f"{mod_path}: {len(data)} B is a multiple of 512 (USB readback hangs); rebuild it")
    extras = [("/tmp_bt/mods/ShutterSound.mod", data)]
    if len(sounds) > 3:
        raise SystemExit("at most 3 custom sounds")
    for i, p in enumerate(sounds, 1):
        b = p.read_bytes()
        if not b or len(b) % 32 or len(b) > MAX_SOUND:
            raise SystemExit(f"{p}: {len(b)} bytes; must be a non-empty multiple of 32 and <= {MAX_SOUND}")
        if len(b) % 512 == 0:
            b += bytes(32) if len(b) + 32 <= MAX_SOUND else b""
            if len(b) % 512 == 0:
                raise SystemExit(f"{p}: size is a multiple of 512 and cannot be padded")
        extras.append((f"/tmp_bt/mods/ss_custom{i}.bin", b))
    return extras


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mod", type=Path)
    ap.add_argument("--status", action="store_true",
                    help="read-only session: deployer status plus /tmp_bt/mods/shutter_sound.log")
    ap.add_argument("--sound", type=Path, action="append", default=[])
    ap.add_argument("--usb-backend", choices=("libusb0", "libusb1", "auto"), default="libusb1")
    ap.add_argument("--log", type=Path, default=None)
    a = ap.parse_args()

    dep = load_deployer()
    if a.status:
        # Read-only: the deployer's own "status" mode, with the Shutter Sound log added to the
        # look_picker_log read. Still goes through the deployer's read-only command filter.
        orig_ro = dep.exec_readonly_shell

        def ro(dev, tag, cmd, *args, **kw):
            if tag == "look_picker_log":
                cmd += " ; echo SS_LOG_BEGIN ; busybox cat /tmp_bt/mods/shutter_sound.log 2>&1 ; echo SS_LOG_END"
            res = orig_ro(dev, tag, cmd, *args, **kw)
            if tag == "look_picker_log":
                print(res.get("output", ""), flush=True)
            return res

        dep.exec_readonly_shell = ro
        log = a.log or (DEPLOYER.parent / "beta_logs" / "a7c-shutter-status.json")
        return dep.run_session("status", a.usb_backend, log)
    if a.mod is None:
        raise SystemExit("--mod is required (or use --status)")
    extras = read_extras(a.mod, a.sound)
    for dest, _ in extras:
        dep.validate_ram_dest(dest)               # the deployer's own allowlist, unchanged
    payload_total = sum(len(d) for _, d in dep.load_and_verify_payloads())
    extra_total = sum(len(d) for _, d in extras)
    if payload_total + extra_total > dep.MAX_TOTAL_RAM_BYTES:
        raise SystemExit(f"payloads {payload_total} + extras {extra_total} B exceed {dep.MAX_TOTAL_RAM_BYTES} B")
    for dest, d in extras:
        print(f"[shutter-test] will upload {dest} ({len(d)} B, sha256 {hashlib.sha256(d).hexdigest()[:16]})")

    # The extras go up in the deployer's own proven upload loop, right after the 7
    # locked payloads (same /tmp_bt/mods dir as MenuTouchFull), before mlv2 install. The locked
    # manifest and its checks are untouched: we only append to the list it returns, so the
    # deployer's payloads[2]/payloads[4] FNV checks still see the locked files. LUTs are skipped.
    orig_load = dep.load_and_verify_payloads
    extra_specs = [
        (dep.PayloadSpec(rel_src="(shutter-test extra)", camera_dest=dest, mode="644",
                         expected_bytes=len(d), expected_sha256=hashlib.sha256(d).hexdigest()), d)
        for dest, d in extras
    ]

    def load_with_extras(*args, **kw):
        return list(orig_load(*args, **kw)) + extra_specs

    dep.load_and_verify_payloads = load_with_extras
    dep.build_lut_bundle = lambda *args, **kw: None     # no LUT push this session
    print("[shutter-test] LUT upload skipped; extras upload with the locked payloads.", flush=True)
    print("[shutter-test] If the session hangs after 'health PASS' (terminal disable on macOS),"
          " Ctrl+C is safe: everything is already installed.", flush=True)
    log = a.log or (DEPLOYER.parent / "beta_logs" / "a7c-shutter-test-deploy.json")
    return dep.run_session("deploy", a.usb_backend, log)


if __name__ == "__main__":
    raise SystemExit(main())
