"""Offline unit tests for Stage 1.4 pure-RAM (/tmp_bt) deploy safety guardrails."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import a7c_stage1_ram_deploy as dep  # noqa: E402


class TestStage1RamDeployGuardrails(unittest.TestCase):
    def test_local_artifacts_match_locked_manifest(self) -> None:
        loaded = dep.load_and_verify_local_artifacts(ROOT)
        self.assertEqual(len(loaded), 7)
        total = sum(len(data) for _, data in loaded)
        self.assertEqual(total, 147232)
        self.assertLess(total, dep.MAX_TOTAL_RAM_BYTES)

    def test_ram_dest_allowlist_blocks_persistent_paths(self) -> None:
        for good in (
            "/tmp_bt/mlv2_guard",
            "/tmp_bt/mlv2/core.bin",
            "/tmp_bt/mods/LookPicker.mod",
            "/tmp_bt/zvc_fl4.ko",
        ):
            dep.validate_ram_dest(good)

        for bad in (
            "/tmp/mlv2_guard",
            "/setting/zvc/zvc-boot.sh",
            "/etc/ld.so.preload",
            "/usr/lib/viewUnified2.so",
            "/tmp_bt/../tmp/pwn",
            "/tmp_bt/sub/nested/file",
        ):
            with self.assertRaises(ValueError, msg=f"Should reject {bad}"):
                dep.validate_ram_dest(bad)

    def test_ram_command_guardrail_blocks_unsafe_commands(self) -> None:
        dep.validate_ram_command("busybox mkdir -p /tmp_bt/mlv2 /tmp_bt/mods")
        dep.validate_ram_command("/tmp_bt/mlv2_guard install /tmp_bt/mlv2.req > /tmp_bt/mlv2_install.log 2>&1")
        for bad in (
            "cp /tmp_bt/a /tmp/a",
            "echo x > /etc/ld.so.preload",
            "mount -o remount,rw /usr",
            "dd if=/dev/mem of=/tmp_bt/x bs=4096 count=1",
            "cat /dev/stream",
            "touch /tmp_bt/mlv2/qemu-flush-cpu01",
            "mkdir -p /setting/zvc",
            "rmmod zvc_fl4",
        ):
            with self.assertRaises(ValueError, msg=f"Should block {bad}"):
                dep.validate_ram_command(bad)

    def test_camera_preflight_validation(self) -> None:
        ok_pre = {
            "proc_version": {"output": "Linux version 3.0.27_nl-rt106+ (gcc)"},
            "proc_mounts": {"output": "none /tmp_bt tmpfs rw,sync,dirsync,noatime,size=1024k 0 0\n"},
            "preload_check": {"output": "ls: /etc/ld.so.preload: No such file or directory\nls: /setting/zvc: No such file or directory\n"},
            "im_pid": {"output": "162\n"},
            "im_maps": {
                "output": (
                    "045c7000-045ca000 r-xp 00000000 fc:0f 54785 /usr/lib/libtestcmd.so\n"
                    "06015000-0736b000 r-xp 00000000 fc:0f 54721 /usr/lib/libObj.so\n"
                    "1605d000-16b42000 r-xp 00000000 fc:0f 54859 /usr/lib/viewUnified2.so\n"
                )
            },
        }
        self.assertEqual(dep.validate_camera_preflight(ok_pre), {"im_pid": "162"})

        bad_mounts = dict(ok_pre, proc_mounts={"output": "/dev/nflasha10 /tmp vfat rw 0 0\n"})
        with self.assertRaises(RuntimeError) as ctx:
            dep.validate_camera_preflight(bad_mounts)
        self.assertIn("[ACTION_NEEDED]", str(ctx.exception))
        self.assertIn("Bluetooth", str(ctx.exception))

        import importlib.util

        beta_path = ROOT / "release" / "beta-stage1-ram" / "deploy_a7c_beta.py"
        spec = importlib.util.spec_from_file_location("deploy_a7c_beta", beta_path)
        assert spec is not None and spec.loader is not None
        beta_mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = beta_mod
        spec.loader.exec_module(beta_mod)
        with self.assertRaises(RuntimeError) as beta_ctx:
            beta_mod.validate_camera_preflight(bad_mounts)
        self.assertIn("[ACTION_NEEDED]", str(beta_ctx.exception))
        self.assertIn("Bluetooth", str(beta_ctx.exception))

        bad_preload = dict(ok_pre, preload_check={"output": "-rw-r--r-- 1 0 0 20 /etc/ld.so.preload\n"})
        with self.assertRaises(RuntimeError):
            dep.validate_camera_preflight(bad_preload)


class TestPostDeployPidRetry(unittest.TestCase):
    """Jerry fork: `wait_for_im_pid` tolerates empty/timeout answers, fails closed on a different PID."""

    @classmethod
    def setUpClass(cls) -> None:
        import importlib.util

        beta_path = ROOT / "release" / "beta-stage1-ram" / "deploy_a7c_beta.py"
        spec = importlib.util.spec_from_file_location("deploy_a7c_beta_retry", beta_path)
        assert spec is not None and spec.loader is not None
        cls.mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = cls.mod
        spec.loader.exec_module(cls.mod)

    def _run(self, answers):
        calls = []
        it = iter(answers)

        def fake_exec(dev, tag, cmd):
            calls.append(tag)
            a = next(it)
            if isinstance(a, Exception):
                raise a
            return {"output": a}

        sleeps = []
        pids, res = self.mod.wait_for_im_pid(
            None, "162", exec_fn=fake_exec, attempts=5, delay_s=2.0, sleep_fn=sleeps.append
        )
        return pids, res, len(calls), sleeps

    def test_first_answer_ok_no_retry(self) -> None:
        pids, _, n, sleeps = self._run(["162\n"])
        self.assertEqual(pids, ["162"])
        self.assertEqual((n, sleeps), (1, []))

    def test_empty_then_ok_retries(self) -> None:
        pids, _, n, sleeps = self._run(["\n", "garbage [ 1.0] mmc\n", "162\n"])
        self.assertEqual(pids, ["162"])
        self.assertEqual(n, 3)
        self.assertEqual(sleeps, [2.0, 2.0])

    def test_timeout_then_ok(self) -> None:
        pids, _, n, _ = self._run([TimeoutError("no frame"), "162\n"])
        self.assertEqual(pids, ["162"])
        self.assertEqual(n, 2)

    def test_different_pid_stops_immediately(self) -> None:
        pids, _, n, sleeps = self._run(["777\n", "162\n"])
        self.assertEqual(pids, ["777"])  # caller compares with [im_pid] and fails closed
        self.assertEqual((n, sleeps), (1, []))

    def test_never_answers_returns_empty(self) -> None:
        pids, _, n, sleeps = self._run(["", "", "", "", ""])
        self.assertEqual(pids, [])
        self.assertEqual(n, 5)
        self.assertEqual(len(sleeps), 5)


class TestImPidParsing(unittest.TestCase):
    """Jerry fork: marker-framed `pidof` survives terminal noise seen on the real camera."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = TestPostDeployPidRetry.mod if hasattr(TestPostDeployPidRetry, "mod") else None
        if cls.mod is None:
            TestPostDeployPidRetry.setUpClass()
            cls.mod = TestPostDeployPidRetry.mod

    def test_real_camera_noise(self) -> None:
        noisy = 'a7c_rc"\n\n__A7C_BEGIN_im_pid_1__\n\nrsync,noatimeIMPID=162=END\n\r'
        self.assertEqual(self.mod.parse_im_pids(noisy), ["162"])

    def test_old_glued_output_without_marker_is_rejected(self) -> None:
        self.assertEqual(self.mod.parse_im_pids("rsync,noatime162\n"), [])

    def test_echoed_command_line_not_mistaken(self) -> None:
        self.assertEqual(self.mod.parse_im_pids('echo "IMPID=$(pidof im.elf)=END"\n'), [])

    def test_empty_marker_and_plain(self) -> None:
        self.assertEqual(self.mod.parse_im_pids("IMPID==END\n"), [])
        self.assertEqual(self.mod.parse_im_pids("162\n"), ["162"])

    def test_read_im_pids_retries_garbled(self) -> None:
        answers = iter(["IMPID=1", "IMPID=162=END"])
        sleeps = []
        pids, _ = self.mod.read_im_pids(
            None, "im_pid", exec_fn=lambda d, t, c: {"output": next(answers)}, sleep_fn=sleeps.append
        )
        self.assertEqual((pids, len(sleeps)), (["162"], 1))


class TestLutRamUpload(unittest.TestCase):
    """Jerry fork: LUT packs go to /tmp_bt/ZVC (RAM) only."""

    @classmethod
    def setUpClass(cls) -> None:
        if not hasattr(TestPostDeployPidRetry, "mod"):
            TestPostDeployPidRetry.setUpClass()
        cls.mod = TestPostDeployPidRetry.mod

    def test_zvc_dest_allowed_but_not_nested_or_escaping(self) -> None:
        self.mod.validate_ram_dest(self.mod.LUT_RAM_FILE)
        for bad in ("/tmp_bt/ZVC/a/b.bin", "/tmp_bt/ZVC/../mods/x", "/tmp/ZVC/JERRY.BIN", "/tmp_bt/zvcx/JERRY.BIN"):
            with self.assertRaises(ValueError, msg=bad):
                self.mod.validate_ram_dest(bad)

    def test_mkdir_command_passes_ram_guard(self) -> None:
        self.mod.validate_ram_command(f"busybox mkdir -p {self.mod.LUT_RAM_DIR}")

    def test_bundle_from_repo_luts(self) -> None:
        blob = self.mod.build_lut_bundle()
        self.assertIsNotNone(blob)
        self.assertEqual(blob[:8], b"ZVLOOK01")
        self.assertLessEqual(len(blob), self.mod.LUT_MAX_BYTES)

    def test_no_cubes_returns_none(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(self.mod.build_lut_bundle(Path(d)))


if __name__ == "__main__":
    unittest.main()
