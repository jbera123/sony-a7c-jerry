# Roadmap: future work and how to optimize (2026-12-06)

What works today on ILCE-7C FW 2.00, all RAM only: the Mods tab (MenuTouchFull, LookPicker with
18 looks), and the Shutter Sound mod (see [SHUTTER_SOUND.md](SHUTTER_SOUND.md)). This list is for
anyone who wants to pick up the next piece. Each item says what is known and where to start.

## 1. Deploy and loader (highest value: every user hits these)

- **Mods tab disappears after a second USB session on the same boot.** Seen once after `--mode luts`
  (2026-12-06); the cause is unknown. Until it's fixed, the rule is one session per boot. Start by
  capturing `/tmp_bt/mods/mod_loader.log` and `/proc/<im.elf>/maps` before and after a read-only
  `status` session, in the emulator first.
- **USB readback hangs on 512-byte multiples.** In `release/beta-stage1-ram/vendor_usb/pmca/usb/sony.py`,
  `sendSenserPacket` expects an extra short read after a chunk that is a multiple of `SenserMinSize`.
  A file of exactly n×512 bytes times out (a 4608-byte mod did). Today the shutter helper works around
  it by refusing such sizes. The real fix belongs in the reader: handle the zero-length packet. It
  needs a camera test and is upstream code, so propose it there too.
- **Session hangs at the end on macOS** in `setTerminalEnable(False)`, a bulk read with no timeout.
  Ctrl+C is safe. Fix: a short timeout or a try/except around that call, only after health PASS.
- **Power switch does not clear RAM.** "Off/on" is a standby: a re-deploy fails with
  `FD_CATALOG begin failed rc=-16` because `zvc_fl4` is still loaded and marked permanent. Better:
  detect this in preflight (look for `zvc_fl4` in `/proc/modules` and `/tmp_bt/mlv2`) and either
  skip straight to a "Mods already loaded" message or only upload the new mods.
- **One deploy for everything.** Shutter Sound currently needs its own helper
  (`tools/a7c_shutter_test_deploy.py`). Fold extra mods and sounds into the normal deploy and the
  `redeploy_a7c.bat` menu. That means a new locked manifest entry, which is a release decision for
  the repo owner; agents must not edit `MANIFEST.sha256` on their own.
- **Tests and CI.** The only workflow is the tag release. A small CI job could run the offline tests
  that don't need `.lab/`: the stage0 and deploy guardrail tests, the converter, the helper's size
  rules, and a build of the mods with `arm-linux-gnueabi-gcc`, checked against the prebuilt sha256.

## 2. Shutter Sound

See "Future work" in [SHUTTER_SOUND.md](SHUTTER_SOUND.md#future-work). Short version:
- Volume (Low/Mid/High) and an on/off row.
- Respect Silent Shooting.
- Load sounds from the SD card, so no USB is needed for your own sounds.
- Confirm the 24 kHz rate by ear.
- Make it firmware-version independent.

## 3. Screen colour (LCD / EVF), in progress in a separate branch

- v1 (the Panel Color step through the VDF message `0x0059000E`) works mechanically but only gives a
  small visible change on the EVF. The firmware has no runtime LCD colour control on that path.
- v2 is being built: the display pipeline's 3×3 colour matrix at phys `0xF3445300`. It has nine
  signed 11-bit coefficients (512 = 1.0) plus an enable bit, and the same layout as the A6400
  (reference: PCIEARIA/A6400-Extra-Menu `display_cal.c`, PolyForm NC, used as reference only). It is
  a pure hardware register, with no flash involved. The firmware rewrites it on mode changes, so
  the mod must re-apply it periodically. Next steps: presets and per-screen tuning, and a preview
  while picking.
- **Never** write the factory panel calibration (av-cam `ADJ_CMD_AVBB_PANELEVF_*`, Backup blocks
  0x5f/0x60). Those calls write flash and can miscalibrate a screen permanently.

## 4. Looks and touch (ideas from sibling projects)

- **Wider touch hit zones.** Fingers scatter about 65 px, so make hit boxes about 2× the drawn box
  (lesson from a7c-look-picker).
- **Per-look tuning.** Contrast, saturation, highlight, shadow, fade and strength per look are
  already in LookPicker's state. Expose them per look and keep them across the session.
- **Reload looks without a reboot.** The kernel module supports a catalog reload. Tenderness-YU/a7c-look
  uses `write(0x7E5E, old_digest, 0x200+count)`. That would let the LUT upload work on the same boot.
- Watch out: never touch `/tmp/jiritsu` (the a7c-look authors report that a watchdog reboots the
  camera). On FW 2.00 `/tmp` is flash anyway.

## 5. Bigger, riskier items (not recommended yet)

- **Autostart from the SD card or flash** (stage 2.3). It writes flash and is tested only in QEMU.
  If it is ever done, copy the safety fuses others use: a disable-hook flag file, and a "blocked" flag
  after a crash.
- **Other firmware versions** (2.01 to 2.03). Every fixed offset (libObj GOT slots, viewUnified2
  hooks, av-cam addresses) must be re-derived. Mods that look up symbols at run time instead of using
  fixed offsets port more easily.

## How to optimize (general rules learned so far)

- **Emulator first.** Every mod here was proven in qemu-a7c before it touched the camera: hooks,
  menus, crash checks. See [MAC_EMULATOR_HANDOVER.md](MAC_EMULATOR_HANDOVER.md). Things the emulator
  can't show: audio, real exposures, and screen colour.
- **Find, don't hardcode.** Data that moves between boots (the sound table, mapping bases) is found by
  signature plus a content check. Check GOT slots against `dlsym` and the library ranges in
  `/proc/self/maps` before writing them. Another mod may have split a library's text mapping with
  an `rwxp` page.
- **Keep hooks tiny.** Hooks only set a flag and tail-call the original. The real work runs on a
  heartbeat, so no thread ever waits inside mod code, and turning the mod OFF just restores the slots.
- **Log to `/tmp_bt/mods/<mod>.log`** with short tags. Write counters on OFF, so one read-only
  `--status` session explains a failure.
- **Mind the 1 MiB `/tmp_bt` tmpfs**, and the 256 KiB deploy cap.
- **Reproducible builds.** Mods are built with `-fpie`, with no absolute relocations, and checked by
  the build scripts. Publish the sha256 of each prebuilt so users can verify it.
