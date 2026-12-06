# Screen Color mod (ILCE-7C FW 2.00)

A Mods-tab entry that tints the camera's screen (Warm, Cool, Green or Magenta, 5 to 50 %). The
screen changes as soon as you pick a value, so the screen itself is the preview. Everything is in
RAM: it writes no file on the camera and nothing to flash, and a battery pull resets it.

**Status (2026-12-06):** works in the emulator (every register value read back as computed, OFF
restores stock, menu stays responsive). **Not yet confirmed on a camera:** the emulator does not
draw the colour, so whether the rear LCD and the EVF visibly change still needs a camera test.
Firmware: ILCE-7C FW 2.00 (39119_05.2021111501) only.

**Risk on the first camera run:** switching ON is the first time anything maps this register page
on an a7C. The address was found by static analysis of FW 2.00 and matches the A6400, but it has
not been read on a real a7C yet. If it were wrong, the worst expected outcome is a camera reboot
(nothing is written to flash, so a battery pull returns everything to stock).

## Quick start

1. Power the camera off, take the battery out for 30 s, and put it back. A plain power-off is only
   standby, and a second deploy in the same boot fails (`FD_CATALOG begin failed rc=-16`).
2. Put the camera in USB service mode as for the normal deploy ([HOW_TO_USE.md](../HOW_TO_USE.md)).
3. From the repository folder, run the deploy with the prebuilt mod (add `sudo` on macOS):

   ```
   python tools/a7c_mod_test_deploy.py --mod src/mods/screen_color/prebuilt/ScreenColor.mod --usb-backend libusb1
   ```

   You can add more `--mod` files, for example `--mod src/mods/shutter_sound/prebuilt/ShutterSound.mod`.
   This runs the normal locked deploy unchanged and uploads the extra mods in the same session.
4. Unplug USB. Open **Menu > Mods > Screen Color**, set **Mod Status** to ON, then pick **Tint**
   and **Strength**.

Prebuilt `src/mods/screen_color/prebuilt/ScreenColor.mod`: 3284 bytes, sha256
`d440ec70decebf23ceb9316f880dad25f85a24f9f99291a593f957df9c0678e1`.

## Using it

| Row | Values | What it does |
| --- | --- | --- |
| Mod Status | ON / OFF | ON saves the camera's own colour matrix and applies the tint. OFF puts the saved matrix back. |
| Tint | Warm, Cool, Green, Magenta | Warm lowers blue (and a little green), Cool lowers red (and a little green), Green lowers red and blue, Magenta lowers green. |
| Strength | 5 %, 10 %, 15 %, 25 % (default), 35 %, 50 % | How far the colour channels are lowered. |

The tint only ever lowers channels, so bright areas never clip. Changing a row while ON applies it
at once. With Shutter Sound too, **turn Shutter Sound ON first**, then Screen Color (see
"Troubleshooting").

## How it works

The camera's display processor (the "VPH" block of the CXD90045 chip) passes every frame for the
rear LCD through a 3×3 colour matrix before the panel. Each output channel is a weighted sum of the
input red, green and blue:

```
R' = m0·R + m1·G + m2·B
G' = m3·R + m4·G + m5·B
B' = m6·R + m7·G + m8·B
```

The nine weights are hardware registers in the register page at physical address `0xF3445000`:

| Offset | Bits [26:16] | Bits [10:0] |
| --- | --- | --- |
| `+0x300` | m0 | m1 |
| `+0x304` | m2 | m3 |
| `+0x308` | m4 | m5 |
| `+0x30C` | m6 | m7 |
| `+0x310` | (unused) | m8 |
| `+0x314` | bit 0 = matrix enable | |

Each weight is a signed 11-bit number where 512 means 1.0, so the identity matrix
(no change) is 512 on the diagonal and 0 elsewhere.

What the mod does:

1. **ON:** it maps that one page through `/dev/mem` (uncached, `O_SYNC`) and reads the six
   words. It refuses if the page reads as all ones (not the expected hardware). It keeps the words
   as "stock". If the enable bit is off, it starts from identity.
2. **Apply:** for each output row it computes a gain, `1024 − cut × strength / 1024`, and scales
   that row's three stock weights by it (for example Warm 25 % keeps red, lowers green by 8 % and blue
   by 25 %). It writes the six words and reads them back into the log.
3. **Keep it applied:** the firmware writes its own matrix again when the display mode changes
   (static analysis: the setters at av-cam `0x63a7148c..0x63a7150c`, called through `SetMatrix`
   `0x63de26fa` from the display set-up code at `0x63de0780`). So the mod hooks a function that
   the UI calls all the time, libObj's `osal_wai_sem_tmo` GOT slot (`0x013d0e04` from libObj's
   base). At most every 100 ms it checks the registers. If the firmware has put its own values back,
   the mod takes those as the new stock and re-applies the tint. The hook itself only checks a
   timer and calls the real function.
4. **OFF:** it removes the hook (only if the slot still points at it), writes the stock words back
   if the registers still hold the tint, logs its counters, and unmaps the page.

### Why this route, and what it does not touch

- An earlier version (v1, removed) used the firmware's own panel-colour step, VDF message
  `0x0059000E`, the same path as the menu's Finder Color Temp. On the camera it only changed the
  EVF, and only slightly: in av-cam that message becomes a single panel command `{0xB0, 0x40, step}`
  that the LCD ignores. FW 2.00 has no runtime LCD colour control of its own.
- The factory panel calibration (av-cam `ADJ_CMD_AVBB_PANELEVF_*`: VCOM, white balance, OLED
  CALDAC) lives in Backup blocks `0x5f`/`0x60` and is saved with `Backup_write`, which writes
  flash. Changing it could miscalibrate a screen permanently. This mod never touches it, Backup.bin
  or any file outside `/tmp_bt`.
- The colour matrix is a plain hardware register. A battery pull, a reboot or the firmware's own
  re-write sets it back.

### Where the idea came from

The register layout was first described for the Sony A6400 (same CXD90045 family) in the
DisplayCal mod of [PCIEARIA/A6400-Extra-Menu](https://github.com/PCIEARIA/A6400-Extra-Menu)
(`display_cal.c`, PolyForm Noncommercial). It was used as a reference only, and no code was
copied. The a7C FW 2.00 addresses above were found independently in the user's own firmware dump.
See `src/mods/screen_color/NOTICE`.

## Troubleshooting

Read the mod's log with a read-only session (it prints `/tmp_bt/mods/screen_color.log`):

```
python tools/a7c_mod_test_deploy.py --status --show-log screen_color.log --usb-backend libusb1
```

| Log tag | Meaning |
| --- | --- |
| `stock` (×6) | The camera's matrix words when you switched ON. |
| `on_tint_str`, `tint_str` | Tint (high byte) and strength (low byte) applied. |
| `rb` / `rb_DIFF` | Read-back of each word after a write. `rb_DIFF` means the hardware did not keep the value. |
| `hooked` / `no_heartbeat` | Re-apply heartbeat installed or not. Without it, the tint stays until the firmware's next re-write. |
| `off_w_rw` | On OFF: writes (high 16 bits) and firmware re-writes seen (low 16 bits). |
| `off_hb` | Heartbeat calls while ON. |
| `err -3` | The page read as all ones, so the mod did nothing. |
| `slot_changed` | Another mod hooked the same slot after Screen Color, so the hook was left in place. |

- **No `screen_color.log`:** the mod was never switched ON in this boot.
- **Shutter Sound stops playing, or logs `ss_hook_err 8`:** both mods use the same heartbeat
  slot. Screen Color chains to Shutter Sound's hook, but not the other way round. Turn Screen
  Color OFF, turn Shutter Sound ON, then turn Screen Color ON again.
- **The Mods tab is gone after a `--status` session:** a known issue with a second USB session in
  the same boot ([ROADMAP.md](ROADMAP.md)). Pull the battery and deploy again.

## Building and testing

- Build: `bash src/mods/screen_color/build_a7c.sh` (needs `arm-linux-gnueabi-gcc`, output in
  `.lab/builds/screen-color-a7c/`). The build is reproducible. It must match the prebuilt sha256
  above.
- Offline tests: `python -m pytest tests/test_screen_color_a7c.py`. They run the built mod under
  Unicorn against a fake register page and check every tint × strength against a Python reference,
  OFF restore, a non-identity stock matrix, a disabled matrix and an all-ones page. One test
  checks the firmware setters and needs the gitignored `.lab/bins/av-cam.bin` (skipped without it).
- Emulator (qemu-a7c, see [MAC_EMULATOR_HANDOVER.md](MAC_EMULATOR_HANDOVER.md)): the VPH page
  is a plain register file there, so the writes and the menu can be tested but the colour can't.

## Open questions and future work

- **Camera test:** does the LCD change? Does the EVF go through the same matrix? Which row is
  red, green and blue (assumed R, G, B)? Does the tint survive menu, playback, LCD/EVF switching
  and movie mode?
- **Per-screen tuning:** if the EVF uses a separate matrix or ignores this one, find its
  registers.
- **Finer control:** free R/G/B gains, or a saved custom white point, instead of four presets.
- **Shutter Sound order:** let either mod chain to the other, or share one heartbeat in the mod
  core.
- **Other firmware versions:** the GOT slot and the dlsym PLT entry are FW 2.00 offsets.
