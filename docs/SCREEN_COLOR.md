# Screen Color (ILCE-7C FW 2.00, RAM-only)

## v2: tint through the display colour matrix (current)

Mods > Screen Color: `Mod Status`, `Tint` (Warm, Cool, Green, Magenta), `Strength` (5 to 50 %).
The screen changes as soon as a value is picked.

How it works: the CXD90045 display processor (VPH, register page phys `0xF3445000`) has a 3x3 colour
matrix at `+0x300..+0x310` (nine signed 11-bit coefficients, 512 = 1.0) with an enable bit at
`+0x314` bit 0. Lead from the A6400 DisplayCal mod in PCIEARIA/A6400-Extra-Menu (PolyForm NC,
reference only, no code copied). Checked on the user's FW 2.00 dump: setters at av-cam
`0x63a7148c..0x63a7150c` write these fields; SetMatrix `0x63de26fa` is called from the VPH set-up
code `0x63de0780`, so the firmware rewrites the matrix on display mode changes.

The mod maps that page through `/dev/mem` (O_SYNC), keeps the firmware's matrix as stock, writes
stock with each output row scaled down (no clipping), and re-applies at most every 100 ms from a
heartbeat hook on libObj's `osal_wai_sem_tmo` GOT slot when the firmware has rewritten it. OFF
restores the stock words. Plain hardware registers: no Backup/flash path; a battery pull resets.

Order with Shutter Sound: turn Shutter Sound ON first. Screen Color chains to its hook. The other
way round, Shutter Sound's trigger refuses to hook (it logs ss_hook_err 8; nothing crashes).

Emulator (qemu-a7c, 2026-12-06): stock read as identity + enable; every tint and strength read back
as computed; OFF restored identity; heartbeat ~150 calls/s; chained with Shutter Sound ON/OFF both
ways cleanly. The emulator does not render the matrix, so the colour itself is untested.
Log: `/tmp_bt/mods/screen_color.log` (stock, rb = read-back, off_w_rw = writes/firmware rewrites).

Open: which row is R/G/B (assumed R, G, B), whether the EVF goes through the same matrix.

## v1 (superseded): VDF panel colour step


`src/mods/screen_color/` builds `ScreenColor.mod`, an SMOD v2 mod for the Mods tab that sets one
colour-temperature step on the rear LCD and the EVF, in RAM only. ILCE-7C FW 2.00 only.

Status: builds, and passes offline Unicorn tests with stubbed firmware calls
(`tests/test_screen_color_a7c.py`). **Not yet run in qemu-a7c or on a camera.**

## Using it

Mods > Screen Color opens a submenu with one row, **Color step**: `0 warmest`, `3 warmer`,
`6 EVF stock`, `9 cooler`, `12 cool`, `15 coolest`. Switching the mod ON reads the current LCD and
EVF steps, then sends the chosen step to both screens. Changing the row while ON re-sends it.
Switching OFF sends the saved steps back. A cold start always returns to stock.

Build: `bash src/mods/screen_color/build_a7c.sh` (output in `.lab/builds/screen-color-a7c/`).

## How the firmware does it (FW 2.00, static analysis of the user's dump)

| Layer | What happens | Address (FW 2.00) |
| --- | --- | --- |
| libObj.so, Finder Color Temp. | app param 0x2051 (-2..+2) + 6, select 2 (EVF) | `SequenceSetEvfColorTempCmd` 0xde005c |
| libObj.so, panel colour | `PARAMID_PANEL_COLOR` 1..16 - 1, select 1 (LCD) | `ExecCommandVdfDispSetPanelColor` 0xdd05d8 |
| libBizFw.so | `VdfCh::setPanelColor` sends VDF message 0x0059000E, 12 bytes: +8 select, +9 step | 0x379ed |
| libBizFw.so | `VdfCh::getPanelColor` reply: +8 LCD step, +9 EVF step | 0x37ad1 |
| av-cam.bin | `VdfDisplayCmdSetPanelColor`: step through a 16-entry table, then display-processor command `{0xB0, 0x40, step}` on channel 9; RAM state per display (select 1 LCD, 2 EVF, 3 both) | 0x63721030, 0x63a76aa8 |

No function on this path calls `Backup_write`. Only the stock menu saves its own setting to
Backup.bin, and this mod does not touch that setting.

The mod finds every libBizFw function with `dlsym(RTLD_DEFAULT, name)`, called through libObj's
`.plt` entry for dlsym (0x0010c60c, ARM, GOT slot 0x013d08d4). That PLT address is the only
firmware word in the mod, and the core relocates it with RLC1.

The factory calibration (`ADJ_CMD_AVBB_PANELEVF_*`: VCOM, white balance, OLED CALDAC) is a
separate block that saves with `Backup_write`. This mod never calls it.

## Open risks (check in the emulator first)

1. `getPanelColor` and `setPanelColor` send a message and wait for av-cam's reply. The core calls
   the mod on the Mods menu (UI) thread. If the reply is delivered through that thread, the call
   blocks and the UI freezes. RAM-only, so a battery pull recovers.
2. The step goes to the display processor straight away, whatever the select value. With select 3
   both stored values match, so this is consistent. On OFF with different saved LCD and EVF steps,
   the screen in use briefly shows the EVF value until the next LCD/EVF switch.
3. Stock code re-sends the colour on some events (EVF/LCD switch, Finder Color Temp. change, two
   fixed select-3/step-7 calls in ObjDisplay at 0xdc3ddc and 0xdca5d8). The mod does not reapply
   after those yet.
4. What each step looks like is unknown. The direction (lower = warmer) comes from Finder Color
   Temp. using steps 4..8 with -2 = warmer.

## Emulator result (qemu-a7c on the Mac, 2026-12-06)

- Mods > Screen Color shows `Mod Status` and `Color step`; Enter cycles the step.
- ON: `getPanelColor` rc 0, read LCD step 7 and EVF step 7; `setPanelColor` select 3 rc 0.
- All six steps (6, 9, 12, 15, 0, 3) sent with rc 0. Menu stayed responsive (risk 1 not seen).
- OFF restored select 3 step 7, rc 0. Editing the step while OFF sent nothing. ON again re-read 7/7.
- No file on /tmp, /etc, /setting, /system, /log, /lens or /cert changed during the test.
- Not covered: the emulator has no real display processor, so the colour itself and the av-cam side
  (where Backup_write would happen) are not exercised. The read-back 7/7 also differs from the
  "6 = EVF stock" label (Finder Color Temp. 0 + 6); the camera log will show the real value.

## Test plan

1. Done (see above). qemu-a7c: load the mod, switch ON and OFF, check the UI stays responsive, and check the guest
   log for the VDF message and no writes to `/setting`.
2. Camera, only with the user's OK: RAM-only deploy, try each step on the LCD and in the EVF,
   switch OFF, then cold start.
