# Deploy without a PC: options for the a7C (explored 2026-12-05)

Goal: after setup, power on the camera and get the Mods tab with no PC. Labels: [READ] = I read it in this repo,
[DOC] = authors' claim, [WEB] = search result only, [NONE] = looked, found nothing.

## 1. What "SD card as trigger" means in this repo (stage 2.3) [READ]
It is **not** PC-free from zero. It is: one PC install of a tiny boot shell into flash, then SD-card payloads on every boot.

One-time PC step (`tools/a7c_stage2_boot_shell.py --apply --confirm-persistent-boot-shell`, dry-run by default):
- write `/setting/a7c_boot/a7c_preload.so` (4.9 KB) and `a7c_bootd.elf` (14.8 KB)
- add ONE line `/setting/a7c_boot/a7c_preload.so` to `/etc/ld.so.preload`  (this is the flash/persistent write)

Every boot after that:
1. Linux loads the preload into every process. Its constructor does nothing unless: `/proc/self/exe == /usr/bin/im.elf`,
   uid 0, `/version.txt == 39119_05.2021111501`, and no kill switch (`/tmp/A7C_OFF`, `/setting/a7c_boot/disable`).
2. It forks `a7c_bootd.elf`, pinned to CPU0 (a Linux 3.0.27 timer quirk).
3. bootd waits for `/tmp_bt` to be a tmpfs (**needs Bluetooth ON**), then waits until `im.elf` has settled
   (>= 150 threads, stable 5 s, no D-state threads).
4. It scans the SD card. **No card / no payload = skip.** `SD:/A7C_OFF` = skip.
5. Otherwise: arm `boot.guard` (2 strikes then it disables itself), copy the payload from SD to `/tmp_bt`,
   run `mlv2_guard install`, load kernel module and mods. Same RAM-only result as our PC deploy.

SD card layout is built by `tools/a7c_prepare_sd.py` (`/mods/`, `/a7c_boot/`). Size limits in `a7c_boot_proto.h`
(total stage <= 700 KiB; our 7 files are 144 KiB).

Status: QEMU cases A/B/C/D pass [DOC]. **Never run on a real camera** [DOC, HANDOFF.md].

## 2. Other projects [WEB, thin]
- Search found articles on A7 IV / A6400 / A1 II community hacks that load code "from an SD card"; the A1 II report
  describes extensions loaded by "a persistent internal bootstrap" - i.e. the same pattern: something is installed
  first, the card carries the payload. None said how the first install happens without USB.
- No project found that runs code from an SD card on **stock** a7C firmware with nothing installed first [NONE].
- look-picker and the 2.03 kit autostart with the same `ld.so.preload` trick, but they re-inject from flash scripts,
  not from the card.

## 3. Can the first install avoid the PC?
Not with anything I found. The first foothold needs a way to run code or write `/etc` with no USB service session:
Sony's firmware update path is signed, and I found no card-triggered or menu-triggered entry on the a7C [NONE].
Finding one would be new vulnerability research, not integration work. I'd treat "zero PC ever" as not available.
"PC once, never again" is available.

## 4. Risks of the one-time install
- Writes flash (`/etc/ld.so.preload` is loaded into EVERY process). A bad or missing .so could break every program at
  boot. The preload is tiny and does nothing unless it is in `im.elf`, but this is untested on hardware.
- No verified brick recovery on the a7C (upstream says so repeatedly). A full read-only flash backup (1.86 GiB, ~15 min)
  protects the data, but there is no known way to write it back.
- Reversible only if the camera still boots: empty `/etc/ld.so.preload` over USB (service mode needs a boot first), or
  `SD:/A7C_OFF`, `/tmp/A7C_OFF`, 2-strike `boot.guard`.
- Camera restores from a hibernation image ("WBI") in some power-offs; hooks may need a battery-out cold boot to take effect.
- Needs BT on every boot for `/tmp_bt`.

## 5. Suggested route if we go for it
1. Keep PC redeploy (`redeploy_a7c.bat`) as the baseline; confirm the retry fix on the camera first.
2. Get the emulator running (needs BIOS SVM on, WSL2, flash dump) and run stage 2.3 cases A-D ourselves.
3. Read-only full flash backup.
4. Real camera: dry-run, then `--apply`, then cold boot with SD `A7C_OFF` present as a safety test, then a real payload.
5. Only if all pass, use it day to day.
