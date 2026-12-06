#!/usr/bin/env python3
"""One-session camera test for extra SMOD mods (sony-a7c-jerry, own code).

Generalises tools/a7c_shutter_test_deploy.py: runs the normal locked RAM deploy
(release/beta-stage1-ram/deploy_a7c_beta.py, unchanged) and, in the same USB session,
uploads each --mod file right after the locked payloads (before mlv2 install) to
/tmp_bt/mods/<file name>. Every upload is read back byte for byte by the deployer's own
upload function and must pass its /tmp_bt allowlist. Nothing is written outside /tmp_bt
(RAM); power-off (battery out) undoes everything. LUT upload is skipped.

  python tools/a7c_mod_test_deploy.py --mod ScreenColor.mod [--mod ShutterSound.mod] --usb-backend libusb1
  python tools/a7c_mod_test_deploy.py --status [--show-log screen_color.log]   # read-only session
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPLOYER = ROOT / "release" / "beta-stage1-ram" / "deploy_a7c_beta.py"
MAX_MOD = 64 * 1024
NAME_RE = re.compile(r"^[A-Za-z0-9_]{1,32}\.mod$")
LOG_RE = re.compile(r"^[a-z0-9_]{1,32}\.log$")


def load_deployer():
    spec = importlib.util.spec_from_file_location("deploy_a7c_beta", DEPLOYER)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["deploy_a7c_beta"] = mod
    spec.loader.exec_module(mod)
    return mod


def read_mods(paths: list[Path], locked_names: set[str]) -> list[tuple[str, bytes]]:
    extras: list[tuple[str, bytes]] = []
    seen: set[str] = set()
    for p in paths:
        name = p.name
        if not NAME_RE.match(name):
            raise SystemExit(f"{p}: file name must match {NAME_RE.pattern}")
        if name in locked_names:
            raise SystemExit(f"{p}: {name} is one of the locked release payloads; not replacing it")
        if name in seen:
            raise SystemExit(f"{p}: {name} given twice")
        seen.add(name)
        data = p.read_bytes()
        if data[:4] != b"SMOD" or len(data) > MAX_MOD:
            raise SystemExit(f"{p} is not an SMOD file or is too big")
        # A file whose size is a whole number of 512-byte USB packets made the deployer's
        # readback time out on the camera (2026-12-06, 4608 B). Refuse such a mod.
        if len(data) % 512 == 0:
            raise SystemExit(f"{p}: {len(data)} B is a multiple of 512 (USB readback hangs); rebuild it")
        extras.append((f"/tmp_bt/mods/{name}", data))
    return extras


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mod", type=Path, action="append", default=[])
    ap.add_argument("--status", action="store_true",
                    help="read-only session: deployer status plus the --show-log files")
    ap.add_argument("--show-log", action="append", default=[],
                    help="log name in /tmp_bt/mods to print in --status (default: screen_color.log)")
    ap.add_argument("--usb-backend", choices=("libusb0", "libusb1", "auto"), default="libusb1")
    ap.add_argument("--log", type=Path, default=None)
    a = ap.parse_args()

    dep = load_deployer()
    if a.status:
        logs = a.show_log or ["screen_color.log"]
        for n in logs:
            if not LOG_RE.match(n):
                raise SystemExit(f"--show-log {n!r}: must match {LOG_RE.pattern}")
        orig_ro = dep.exec_readonly_shell

        def ro(dev, tag, cmd, *args, **kw):
            if tag == "look_picker_log":
                for n in logs:
                    cmd += f" ; echo LOG_BEGIN {n} ; busybox cat /tmp_bt/mods/{n} 2>&1 ; echo LOG_END"
            res = orig_ro(dev, tag, cmd, *args, **kw)
            if tag == "look_picker_log":
                print(res.get("output", ""), flush=True)
            return res

        dep.exec_readonly_shell = ro
        log = a.log or (DEPLOYER.parent / "beta_logs" / "a7c-mod-test-status.json")
        return dep.run_session("status", a.usb_backend, log)

    if not a.mod:
        raise SystemExit("--mod is required (or use --status)")
    locked = list(dep.load_and_verify_payloads())
    locked_names = {Path(spec.camera_dest).name for spec, _ in locked}
    extras = read_mods(a.mod, locked_names)
    for dest, _ in extras:
        dep.validate_ram_dest(dest)               # the deployer's own allowlist, unchanged
    payload_total = sum(len(d) for _, d in locked)
    extra_total = sum(len(d) for _, d in extras)
    if payload_total + extra_total > dep.MAX_TOTAL_RAM_BYTES:
        raise SystemExit(f"payloads {payload_total} + extras {extra_total} B exceed {dep.MAX_TOTAL_RAM_BYTES} B")
    for dest, d in extras:
        print(f"[mod-test] will upload {dest} ({len(d)} B, sha256 {hashlib.sha256(d).hexdigest()[:16]})")

    orig_load = dep.load_and_verify_payloads
    extra_specs = [
        (dep.PayloadSpec(rel_src="(mod-test extra)", camera_dest=dest, mode="644",
                         expected_bytes=len(d), expected_sha256=hashlib.sha256(d).hexdigest()), d)
        for dest, d in extras
    ]

    def load_with_extras(*args, **kw):
        return list(orig_load(*args, **kw)) + extra_specs

    dep.load_and_verify_payloads = load_with_extras
    dep.build_lut_bundle = lambda *args, **kw: None     # no LUT push this session
    print("[mod-test] LUT upload skipped; extras upload with the locked payloads.", flush=True)
    print("[mod-test] If the session hangs after 'health PASS' (terminal disable on macOS),"
          " Ctrl+C is safe: everything is already installed.", flush=True)
    log = a.log or (DEPLOYER.parent / "beta_logs" / "a7c-mod-test-deploy.json")
    return dep.run_session("deploy", a.usb_backend, log)


if __name__ == "__main__":
    raise SystemExit(main())
