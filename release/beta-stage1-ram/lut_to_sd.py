#!/usr/bin/env python3
"""Jerry fork: pack every .cube in <repo>/luts into one ZVLOOK01 bundle on the SD card (/ZVC/).

Used by redeploy_a7c.bat option 5. PC-side only: never touches the camera over USB.
Usage: lut_to_sd.py [--drive F] [--luts DIR] [--name JERRY] [--yes] [--dry-run]
"""
from __future__ import annotations

import argparse
import ctypes
import os
import shutil
import string
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import a7c_pack_lut_bundle as packer  # noqa: E402

DEFAULT_LUTS = HERE.parents[1] / "luts"
MAX_LOOKS = 18
DRIVE_REMOVABLE = 2


def removable_drives() -> list[str]:
    if os.name != "nt":
        return []
    out = []
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    for i, letter in enumerate(string.ascii_uppercase):
        if mask & (1 << i) and ctypes.windll.kernel32.GetDriveTypeW(f"{letter}:\\") == DRIVE_REMOVABLE:
            out.append(letter)
    return out


def camera_cards() -> list[str]:
    """Removable drives that look like a camera card (DCIM or PRIVATE folder)."""
    cards = []
    for d in removable_drives():
        root = Path(f"{d}:\\")
        try:
            if (root / "DCIM").is_dir() or (root / "PRIVATE").is_dir():
                cards.append(d)
        except OSError:
            pass
    return cards


def ask(prompt: str) -> str:
    try:
        return input(prompt)
    except EOFError:
        return ""


def copy_via_mtp(blob: bytes, name: str, yes: bool) -> int:
    """Copy the bundle to the camera's card through Windows MTP (mtp_copy.ps1)."""
    print("[lut] No card reader card found; using the camera over USB (MTP).")
    print("      Camera: MENU > USB Connection = MTP, then plug in USB.")
    if not yes and ask(f"[lut] Copy {name}.BIN to the camera card over USB? [y/N] ").strip().lower() not in ("y", "yes"):
        print("[lut] Cancelled. Nothing written.")
        return 1
    tmpdir = Path(tempfile.mkdtemp(prefix="a7c_lut_"))
    try:
        src = tmpdir / f"{name}.BIN"
        src.write_bytes(blob)
        ps = [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(HERE / "mtp_copy.ps1"), "-Source", str(src), "-Folder", "ZVC",
        ]
        rc = subprocess.run(ps).returncode
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    if rc != 0:
        print(f"[lut] MTP copy failed (code {rc}). Fallback: SD card in a card reader.")
        return 1
    print("[lut] Next: set USB Connection back to Mass Storage, deploy (option 3), unplug USB,")
    print(f"      MENU > Mods > Look Picker > [Import] tab > pick {name}.BIN > OK.")
    return 0


def build_bundle(luts_dir: Path) -> bytes | None:
    """Convert luts_dir/*.cube (first 18, alphabetical) into one validated ZVLOOK01 bundle.
    Returns None when there are no .cube files. Raises ValueError naming the bad file."""
    cubes = sorted(p for p in Path(luts_dir).glob("*.cube") if p.is_file())
    if not cubes:
        return None
    if len(cubes) > MAX_LOOKS:
        print(f"[lut] {len(cubes)} .cube files found; using the first {MAX_LOOKS} (alphabetical).", flush=True)
        cubes = cubes[:MAX_LOOKS]
    print(f"[lut] Converting {len(cubes)} LUT(s) from {luts_dir}:", flush=True)
    recipes = []
    for i, p in enumerate(cubes, 1):
        try:
            rec = packer.load_input_spec(str(p))
        except Exception as exc:
            raise ValueError(f"bad LUT file {p.name}: {exc}") from exc
        recipes.append(rec)
        print(f"  {i:02d}  {rec['name']}", flush=True)
    blob = packer.pack_bundle(recipes)
    info = packer.inspect_bundle(blob)  # strict self-check
    print(f"[lut] Bundle OK: {info['count']} look(s), {len(blob)} bytes, crc32={info['file_crc32']:#010x}", flush=True)
    return blob


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--drive", default="", help="SD card drive letter, e.g. F (default: auto-detect)")
    ap.add_argument("--luts", type=Path, default=DEFAULT_LUTS, help="folder with .cube files")
    ap.add_argument("--name", default="JERRY", help="bundle file name, 8 letters max (default JERRY)")
    ap.add_argument("--yes", action="store_true", help="do not ask before writing to the card")
    ap.add_argument("--dry-run", action="store_true", help="pack into memory and validate, write nothing")
    ap.add_argument("--via", choices=("auto", "card", "mtp"), default="auto",
                    help="card = SD in PC reader; mtp = camera on USB with USB Connection=MTP; "
                         "auto = card reader if found, else MTP")
    args = ap.parse_args(argv)

    name = "".join(c for c in args.name.upper() if c.isalnum())[:8] or "JERRY"
    try:
        blob = build_bundle(args.luts)
    except ValueError as exc:
        print(f"[lut] FAILED: {exc}")
        return 1
    if blob is None:
        print(f"[lut] No .cube files in {args.luts}. Put your LUTs there and run again.")
        return 1

    if args.dry_run:
        print("[lut] Dry run: nothing written.")
        return 0

    drive = args.drive.strip().rstrip(":\\").upper()
    if args.via == "mtp" or (args.via == "auto" and not drive and not camera_cards()):
        return copy_via_mtp(blob, name, args.yes)
    if not drive:
        cards = camera_cards()
        if len(cards) == 1:
            drive = cards[0]
        else:
            found = ", ".join(f"{c}:" for c in cards) or "none"
            print(f"[lut] Camera SD cards found: {found}.")
            drive = ask("[lut] Type the SD card drive letter (e.g. F), or Enter to cancel: ").strip().rstrip(":\\").upper()
            if not drive:
                print("[lut] Cancelled.")
                return 1
    if len(drive) != 1 or drive not in string.ascii_uppercase:
        print(f"[lut] Bad drive letter {drive!r}.")
        return 1
    root = Path(f"{drive}:\\")
    if not root.is_dir():
        print(f"[lut] Drive {drive}: not found.")
        return 1
    if drive not in removable_drives():
        print(f"[lut] {drive}: is not a removable drive. Refusing (pick the SD card).")
        return 1

    dest = root / "ZVC" / f"{name}.BIN"
    action = "Overwrite" if dest.exists() else "Write"
    if not args.yes:
        ans = ask(f"[lut] {action} {dest} ? [y/N] ").strip().lower()
        if ans not in ("y", "yes"):
            print("[lut] Cancelled. Nothing written.")
            return 1
    dest.parent.mkdir(exist_ok=True)
    dest.write_bytes(blob)
    if dest.read_bytes() != blob:
        print(f"[lut] Readback mismatch on {dest}. Card problem?")
        return 1
    print(f"[lut] Wrote {dest} and read it back OK.")
    print("[lut] Next: card into camera, deploy (option 3), unplug USB,")
    print("      MENU > Mods > Look Picker > [Import] tab > pick " + f"{name}.BIN > OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
