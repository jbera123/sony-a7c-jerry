#!/usr/bin/env python3
"""One-session deploy of the extra SMOD mods and custom shutter sounds (sony-a7c-jerry, own code).

Generalises tools/a7c_shutter_test_deploy.py: runs the normal locked RAM deploy
(release/beta-stage1-ram/deploy_a7c_beta.py, unchanged) and, in the same USB session,
uploads each --mod file right after the locked payloads (before mlv2 install) to
/tmp_bt/mods/<file name>. Every upload is read back byte for byte by the deployer's own
upload function and must pass its /tmp_bt allowlist. Nothing is written outside /tmp_bt
(RAM); power-off (battery out) undoes everything. LUT upload is skipped, except with --all,
which keeps the normal Deploy's luts/ upload (after health PASS; a LUT failure never fails it).

Custom shutter sounds (--sound, --sounds-dir) go to /tmp_bt/mods/ss_custom1..3.bin, the files
Shutter Sound's "Custom 1..3" options read. A .wav is converted on the fly with
tools/a7c_sound_to_adf.py (default settings: 300 ms max); a .bin is checked and sent as it is.

  python tools/a7c_mod_test_deploy.py --all                       # every prebuilt mod + sounds/ folder
  python tools/a7c_mod_test_deploy.py --mod ScreenColor.mod [--mod ShutterSound.mod] [--sound click.wav]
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
PREBUILT_GLOB = "src/mods/*/prebuilt/*.mod"
SOUNDS_DIR = ROOT / "sounds"
MAX_MOD = 64 * 1024
MAX_SOUND = 0x7300          # shutter buffer capacity on FW 2.00 (the mod checks it again)
MAX_SOUNDS = 3              # Shutter Sound offers Custom 1..3
DEFAULT_LOGS = ["shutter_sound.log", "screen_color.log"]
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


def load_converter():
    p = ROOT / "tools" / "a7c_sound_to_adf.py"
    spec = importlib.util.spec_from_file_location("a7c_sound_to_adf", p)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sound_bytes(p: Path) -> bytes:
    if p.suffix.lower() == ".wav":
        try:
            b = load_converter().convert_file(str(p))
        except Exception as e:      # ValueError from convert, wave.Error for compressed/bad WAVs
            raise SystemExit(f"{p}: cannot convert ({type(e).__name__}: {e}); use a plain PCM WAV")
        print(f"[mod-test] converted {p.name}: {len(b)} B ({len(b) / 24:.0f} ms at 24 kHz)")
    elif p.suffix.lower() == ".bin":
        b = p.read_bytes()
    else:
        raise SystemExit(f"{p}: custom sounds must be .wav or .bin")
    if not b or len(b) % 32 or len(b) > MAX_SOUND:
        raise SystemExit(f"{p}: {len(b)} B; must be a non-empty multiple of 32 and <= {MAX_SOUND}")
    # Same USB readback hang as for mods: pad a 512-multiple with one silent 32-byte block.
    if len(b) % 512 == 0:
        if len(b) + 32 > MAX_SOUND:
            raise SystemExit(f"{p}: size is a multiple of 512 and cannot be padded; shorten it")
        b += bytes(32)
    return b


def collect_sounds(files: list[Path], dirs: list[Path]) -> list[Path]:
    out = list(files)
    for d in dirs:
        if not d.is_dir():
            raise SystemExit(f"{d}: not a folder")
        found = sorted((q for q in d.iterdir() if q.is_file() and q.suffix.lower() in (".wav", ".bin")),
                       key=lambda q: q.name.lower())
        out += found
    if len(out) > MAX_SOUNDS:
        names = ", ".join(q.name for q in out)
        raise SystemExit(f"at most {MAX_SOUNDS} custom sounds (Custom 1..3), got {len(out)}: {names}")
    return out


def read_sounds(paths: list[Path]) -> list[tuple[str, bytes]]:
    return [(f"/tmp_bt/mods/ss_custom{i}.bin", sound_bytes(p)) for i, p in enumerate(paths, 1)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mod", type=Path, action="append", default=[])
    ap.add_argument("--all", action="store_true",
                    help=f"add every prebuilt mod ({PREBUILT_GLOB}) and, if present, the sounds/ folder")
    ap.add_argument("--sound", type=Path, action="append", default=[],
                    help="custom shutter sound (.wav or .bin), in order Custom 1, 2, 3")
    ap.add_argument("--sounds-dir", type=Path, action="append", default=[],
                    help="folder of .wav/.bin sounds, taken in name order after any --sound")
    ap.add_argument("--no-luts", action="store_true", help="with --all: skip the luts/ upload")
    ap.add_argument("--dry-run", action="store_true",
                    help="check and convert everything, print the upload list, do not touch the camera")
    ap.add_argument("--status", action="store_true",
                    help="read-only session: deployer status plus the --show-log files")
    ap.add_argument("--show-log", action="append", default=[],
                    help="log name in /tmp_bt/mods to print in --status (default: shutter_sound.log, screen_color.log)")
    ap.add_argument("--usb-backend", choices=("libusb0", "libusb1", "auto"), default="libusb1")
    ap.add_argument("--log", type=Path, default=None)
    a = ap.parse_args()

    dep = load_deployer()
    if a.status:
        logs = a.show_log or DEFAULT_LOGS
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

    mods = list(a.mod)
    sound_dirs = list(a.sounds_dir)
    if a.all:
        have = {p.name for p in mods}
        mods += [p for p in sorted(ROOT.glob(PREBUILT_GLOB)) if p.name not in have]
        if not a.sounds_dir and SOUNDS_DIR.is_dir():
            sound_dirs.append(SOUNDS_DIR)
    if not mods:
        raise SystemExit("--mod or --all is required (or use --status)")
    sounds = collect_sounds(a.sound, sound_dirs)
    if sounds and not any(p.name == "ShutterSound.mod" for p in mods):
        print("[mod-test] note: custom sounds are used by ShutterSound.mod, which is not in this deploy")
    locked = list(dep.load_and_verify_payloads())
    locked_names = {Path(spec.camera_dest).name for spec, _ in locked}
    extras = read_mods(mods, locked_names) + read_sounds(sounds)
    for dest, _ in extras:
        dep.validate_ram_dest(dest)               # the deployer's own allowlist, unchanged
    payload_total = sum(len(d) for _, d in locked)
    extra_total = sum(len(d) for _, d in extras)
    if payload_total + extra_total > dep.MAX_TOTAL_RAM_BYTES:
        raise SystemExit(f"payloads {payload_total} + extras {extra_total} B exceed {dep.MAX_TOTAL_RAM_BYTES} B")
    for dest, d in extras:
        print(f"[mod-test] will upload {dest} ({len(d)} B, sha256 {hashlib.sha256(d).hexdigest()[:16]})")
    if a.dry_run:
        print("[mod-test] dry run: camera not touched.")
        return 0

    orig_load = dep.load_and_verify_payloads
    extra_specs = [
        (dep.PayloadSpec(rel_src="(mod-test extra)", camera_dest=dest, mode="644",
                         expected_bytes=len(d), expected_sha256=hashlib.sha256(d).hexdigest()), d)
        for dest, d in extras
    ]

    def load_with_extras(*args, **kw):
        return list(orig_load(*args, **kw)) + extra_specs

    dep.load_and_verify_payloads = load_with_extras
    if a.all and not a.no_luts:
        print("[mod-test] luts/ upload as in a normal Deploy; extras upload with the locked payloads.",
              flush=True)
    else:
        dep.build_lut_bundle = lambda *args, **kw: None     # no LUT push this session
        print("[mod-test] LUT upload skipped; extras upload with the locked payloads.", flush=True)
    print("[mod-test] If the session hangs after 'health PASS' (terminal disable on macOS),"
          " Ctrl+C is safe: everything is already installed.", flush=True)
    name = "a7c-deploy-all.json" if a.all else "a7c-mod-test-deploy.json"
    log = a.log or (DEPLOYER.parent / "beta_logs" / name)
    return dep.run_session("deploy", a.usb_backend, log)


if __name__ == "__main__":
    raise SystemExit(main())
