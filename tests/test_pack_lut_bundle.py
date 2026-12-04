"""Offline unit tests for tools/a7c_pack_lut_bundle.py (ZVLOOK01 packer & .cube converter)."""
from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import a7c_pack_lut_bundle as packer  # noqa: E402

BUNDLES_DIR = ROOT / "refs" / "ZV-E10-Custom-LUT" / "looks" / "bundles"


def make_identity_cube(size: int = 9) -> str:
    lines = ['TITLE "Test Identity"', f"LUT_3D_SIZE {size}", "DOMAIN_MIN 0.0 0.0 0.0", "DOMAIN_MAX 1.0 1.0 1.0"]
    for b in range(size):
        for g in range(size):
            for r in range(size):
                lines.append(f"{r / (size - 1):.6f} {g / (size - 1):.6f} {b / (size - 1):.6f}")
    return "\n".join(lines) + "\n"


def make_warm_contrast_cube(size: int = 9) -> str:
    lines = ['TITLE "Warm Contrast"', f"LUT_3D_SIZE {size}"]
    for b in range(size):
        for g in range(size):
            for r in range(size):
                rf = r / (size - 1)
                gf = g / (size - 1)
                bf = b / (size - 1)
                # Slight S-curve + warm tint
                ro = min(1.0, max(0.0, rf * 1.05))
                go = min(1.0, max(0.0, gf * 0.98))
                bo = min(1.0, max(0.0, bf * 0.88))
                lines.append(f"{ro:.6f} {go:.6f} {bo:.6f}")
    return "\n".join(lines) + "\n"


class TestPackLutBundle(unittest.TestCase):
    def test_inspect_upstream_bundles(self) -> None:
        d18 = packer.inspect_bundle((BUNDLES_DIR / "default-18.bin").read_bytes())
        self.assertEqual(d18["count"], 18)
        self.assertEqual(d18["file_crc32"], 0x5C6715FF)

        f12 = packer.inspect_bundle((BUNDLES_DIR / "fuji-rfcex-12.bin").read_bytes())
        self.assertEqual(f12["count"], 12)
        self.assertEqual(f12["file_crc32"], 0xF53DFEC8)

    def test_pack_single_and_chinese_remix_and_cube_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            id_cube = tmp / "identity.cube"
            warm_cube = tmp / "warm.cube"
            id_cube.write_text(make_identity_cube(), encoding="utf-8")
            warm_cube.write_text(make_warm_contrast_cube(), encoding="utf-8")

            id_recipe = packer.convert_cube_to_recipe(id_cube, look_id="test-id", name="原厂直通")
            self.assertEqual(id_recipe["gamma96"], list(packer.STOCK_GAMMA96))
            self.assertFalse(id_recipe["grid_enabled"])

            warm_json = tmp / "warm.zvelook"
            rc = packer.main(["convert-cube", "-i", str(warm_cube), "-o", str(warm_json), "--id", "warm-01", "--name", "暖调胶片"])
            self.assertEqual(rc, 0)
            loaded_warm = json.loads(warm_json.read_text(encoding="utf-8"))
            self.assertEqual(loaded_warm["name"], "暖调胶片")

            # Pack 1-look bundle
            out_one = tmp / "one.bin"
            self.assertEqual(packer.main(["pack", "-o", str(out_one), str(warm_json)]), 0)
            info_one = packer.inspect_bundle(out_one.read_bytes())
            self.assertEqual(info_one["count"], 1)
            self.assertEqual(info_one["looks"][0]["name"], "暖调胶片")

            # Pack 3-look remix (default-18 slots + .cube with Chinese override)
            out_three = tmp / "mix3.bin"
            d18_path = BUNDLES_DIR / "default-18.bin"
            rc = packer.main(
                [
                    "pack",
                    "-o",
                    str(out_three),
                    f"{d18_path}#13:鲜艳 Velvia",
                    f"{d18_path}#17:理光正片",
                    f"{warm_cube}:自定义暖色",
                ]
            )
            self.assertEqual(rc, 0)
            info_three = packer.inspect_bundle(out_three.read_bytes())
            self.assertEqual(info_three["count"], 3)
            self.assertEqual([x["name"] for x in info_three["looks"]], ["鲜艳 Velvia", "理光正片", "自定义暖色"])

            # Corrupt CRC fails closed
            bad = bytearray(out_three.read_bytes())
            bad[120] ^= 0x55
            with self.assertRaises(ValueError):
                packer.inspect_bundle(bytes(bad))

    def test_pack_rejects_duplicate_ids_and_over_18_slots(self) -> None:
        d18_path = BUNDLES_DIR / "default-18.bin"
        r13 = packer.load_input_spec(f"{d18_path}#13")
        with self.assertRaises(ValueError):
            packer.pack_bundle([r13, r13])

        d18 = packer.inspect_bundle(d18_path.read_bytes())["looks"]
        extra = dict(d18[0], id="extra-19")
        with self.assertRaises(ValueError):
            packer.pack_bundle(d18 + [extra])


if __name__ == "__main__":
    unittest.main()
