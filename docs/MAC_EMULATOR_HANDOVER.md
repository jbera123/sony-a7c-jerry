# Handover: run the a7C emulator (`qemu-a7c`) on a Mac

Status: **not started on a Mac.** Nothing in this file has been run on macOS yet. The upstream author ran the same emulator under WSL2 on Windows ([`QEMU_DEV_SETUP.md`](QEMU_DEV_SETUP.md), Chinese, the full reference). The Windows PC used for this fork can't run it, because CPU virtualisation (SVM) is off in its BIOS.
This file covers what's different on a Mac, what you need from the camera, and the open questions the emulator should answer.

## 1. What the emulator is for
- `qemu-a7c` (`-M sony-a7c`, GPL-2.0, from `ivica00/bionz-x-research/emulators/qemu-a7c`) boots the real a7C FW 2.00 kernel and `im.elf` from a dump of your own camera.
- A web panel gives you the LCD as a PNG and key taps.
- It's for **developing and testing mods** without risking the camera: mlv2 injection, the Mods tab, MenuTouchFull, LookPicker UI, and loading the `zvc_fl4.ko` kernel module.
- It **can't** test real colour output (no sensor/ISP), lens, or the real LCD frame rate. Final checks still happen on the camera, RAM-only.
- You don't need it for everyday use (deploy, LUT upload). That's `redeploy_a7c.bat` on Windows; see [`HOW_TO_USE.md`](../HOW_TO_USE.md).

## 2. Inputs you need (none are in git)
| Input | Where from | Notes |
|---|---|---|
| Camera flash dump, ~1.86 GiB | `tools/a7c_stage0.py backup`, read-only, 10–15 min over USB | **Private**: holds the camera serial number, Wi-Fi/BT pairing keys and calibration. Never commit, upload or share it. `.lab/` is gitignored |
| QEMU inputs `fw/` + `img/a7c_emmc.img` | `tools/a7c_stage0.py extract-bins`, offline | Built from the dump |
| `refs/` upstream repos at pinned commits | `git clone`, see QEMU_DEV_SETUP.md step 1 | gitignored, read-only |

### Taking the dump
Easiest on the **Windows PC** that already deploys: the libusbK drivers are installed there. Camera on, Mass Storage, Bluetooth on, then:
```powershell
cd <repo>
python -m venv .venv
.venv\Scripts\python.exe -m pip install pyelftools unicorn capstone pillow pyusb libusb-package pycryptodomex
.venv\Scripts\python.exe -B tools/a7c_stage0.py preflight --usb-backend libusb1
.venv\Scripts\python.exe -B tools/a7c_stage0.py backup --out-dir .lab/dumps/a7c-fw200-stock --passes 2 --usb-backend libusb1
.venv\Scripts\python.exe -B tools/a7c_stage0.py extract-bins --dump .lab/dumps/a7c-fw200-stock --bins-out .lab/bins --qemu-out .lab/qemu/extracted
```
- `--usb-backend libusb1` is **required** here. The tool defaults to `libusb0`, which failed on this PC (see README section 1).
- Run nothing else on USB at the same time.
- Afterwards: switch off, unplug, battery out 30 s.
- Copy `.lab/qemu/extracted/` (and the dump, if wanted) to the Mac by a private route: USB stick or AirDrop, never a cloud share link.

Taking the dump **on the Mac** directly might also work, but it's untested. There's no Zadig: run `brew install libusb`, then pass `--usb-backend libusb1` with `LIBUSB_PATH=$(brew --prefix libusb)/lib/libusb-1.0.dylib`.
macOS may claim the camera as a USB disk first. If `preflight` can't open the device, eject the camera volume in Finder and retry, or fall back to the Windows PC.

## 3. Mac route (recommended): Ubuntu VM, then follow the upstream steps
The upstream build scripts assume Linux (apt packages, `setup-qemu.sh`, `arm-linux-gnueabi` cross compiler). The least-surprise route is a Linux VM that stands in for WSL2:

1. Install **OrbStack** or **Lima** (UTM also works). Create an **Ubuntu 24.04** machine.
   - Apple Silicon: an arm64 VM is fine for building and running QEMU.
     If `gcc-arm-linux-gnueabi` (softfp, *not* `gnueabihf`) is missing from arm64 apt, create an amd64 VM instead (OrbStack: `orb create --arch amd64 ubuntu:24.04 a7c`). It runs under Rosetta, slower but works.
2. In the VM, do QEMU_DEV_SETUP.md **step 3** (apt packages) and **step 4** (build `qemu-system-arm` 10.1.0 + `sony-a7c` patch).
   - Build in a VM-native folder such as `~/a7c-emulator`. **The QEMU build path must not contain spaces or colons.** This repo's Windows path (`claude others`) has a space.
   - If `patch` reports `misordered hunks` on `hw/sd/sd.c`, use the `git init` + `git apply` route (option B in step 4).
3. Copy `.lab/qemu/extracted/fw/*` to `~/a7c-emulator/fw/` and `img/a7c_emmc.img` to `~/a7c-emulator/img/`.
4. Step 5: `python3 tools/a7c_panel.py --card none --no-loader --port 8642 --env A7C_FRESH=1`. Open `http://localhost:8642` in the Mac browser (OrbStack/Lima forward localhost ports).
   - Don't touch `console.sock` until the guest has run ~115 s and the LCD shows `NO CARD`.
   - Press dial `2` (P mode), then `m` (MENU), before the ~185 s auto power-off.
   - Save a golden snapshot: `python3 tools/mon.py out/monitor.sock 'savevm stage0_settled'`.
   - Kill leftover `qemu-system-arm` processes when finished.
5. Step 6: build `src/mlv2`, `src/mods/menu_touch_full` and `src/mods/look_picker` with their `build_a7c.sh`, run `tools/verify_elf_abi.py` on every output, then load them with `a7c_panel.py --loader ... --mod ...`.

Native macOS build (QEMU via Homebrew deps, no VM): possible in principle, but the patch and `setup-qemu.sh` are untested there and there's no packaged softfp ARM cross compiler. Only try it if the VM route fails.

## 4. Rules (summary of `AGENTS.md`, which wins)
- RAM-only on the real camera. Never write `/usr`, `/etc`, `/tmp` (persistent flash on the a7C), or `/setting`. No autostart.
- `/tmp_bt/mlv2/qemu-flush-cpu01` is a **QEMU-only** marker. Never let it reach a real camera.
- Builds: `-mcpu=cortex-a5 -mfpu=vfpv3-d16 -mfloat-abi=softfp`, no NEON, glibc ≤ 2.4, and they must pass `tools/verify_elf_abi.py`.
- `tools/a7c_fw200_layout.py` is the only source for offsets. Upstream `mlv2.h` has two PLT offsets wrong by 0x40.
- Get the user's OK before any camera action. One USB session at a time.

## 5. Open questions to work on in the emulator
1. **Mods tab gone after a second USB service-mode session (seen 2026-12-06).** Deploy succeeded (`INSTALL_RC=0`, hooks at `045c9b3d,045c9b8d,045c9b9d`). A later `--mode luts` session on the same boot uploaded `/tmp_bt/ZVC/JERRY.BIN` fine (deploy files and `zvc_fl4` still present). After that, the user saw no Mods tab.
   - Suspect: re-entering service mode, or leaving it, rebuilds the menu or drops the hook state.
   - The emulator panel talks over the serial console, not USB, so it probably can't reproduce the USB part directly.
   - Useful checks: on the camera, a read-only `mlv2_guard check` after a second session. In QEMU, check whether reopening the menu after the `im.elf` USB-mode path keeps tab 7.
   - Until this is solved: one deploy per boot, which also uploads the LUTs. Don't use bat option 5.
2. **LUT hot-add from `/tmp_bt/ZVC`**: upstream reports a QEMU pass for `/tmp_bt/ZVC/test_cn3.bin` import (HANDOFF.md, stage 2.3). Not yet confirmed on the camera with this fork's `JERRY.BIN` (ZVLOOK01, packed from `luts/*.cube`).
3. **Shutter sound**: no RAM mod exists. Research target: find the sound-select code in `im.elf` / `libObj.so` and try a hook in the emulator first.
4. Stage 2.3 boot shell (`src/boot/`) needs a QEMU re-check after the `SD_O_LARGEFILE` change. It writes flash and is **not** for normal use. See `JERRY_NO_PC_OPTIONS.md`.

## 6. Where things are
- Fork: https://github.com/jbera123/sony-a7c-jerry (public). Deploy fixes and LUT upload: README section 8.
- Deep references (Chinese): `docs/QEMU_DEV_SETUP.md` (setup), `docs/HANDOFF.md` (stage history and QEMU tips), `docs/AGENT_GUIDE.md`.
- English summaries: `docs/JERRY_COMBINED_NOTES.md`, `docs/JERRY_QUICK_SUMMARY.md`.
- Last good camera deploy logs (Windows PC): `release/beta-stage1-ram/beta_logs/a7c-beta-deploy-20261206-000003.json` and `a7c-beta-luts-20261206-001437.json`. They are gitignored and live only on that PC.
