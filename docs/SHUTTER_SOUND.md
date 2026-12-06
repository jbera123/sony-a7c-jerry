# Shutter Sound mod (ILCE-7C FW 2.00)

**Status (2026-12-06): works on the camera.** With the mod ON, the chosen sound plays on every shot,
on top of the mechanical shutter. RAM only, like every mod here: a battery pull restores stock.

**Contents:** [Quick start](#quick-start) · [Add your own sound](#add-your-own-sound) ·
[Using it](#using-it) · [Troubleshooting](#troubleshooting) · [How it works](#why-a-trigger-is-needed)

## Quick start

**Easiest (Windows):** put up to three `.wav` files in the `sounds` folder (optional), double-click
`redeploy_a7c.bat` and press **6** (All). That one run loads the Mods tab, Shutter Sound, Screen
Color and your sounds (converted on the fly, in name order = Custom 1, 2, 3). Same rules as
Deploy: fresh boot, Bluetooth On, Mass Storage. macOS / command line, same thing:
`sudo .venv/bin/python -B tools/a7c_mod_test_deploy.py --all --usb-backend libusb1`
(add `--dry-run` first to check the files without the camera). The steps below do the same with
only this mod.

You need what the normal Mods-tab deploy needs (see [HOW_TO_USE.md](../HOW_TO_USE.md)): an
ILCE-7C on firmware **2.00**, the USB driver setup, and Python. The mod is prebuilt at
`src/mods/shutter_sound/prebuilt/ShutterSound.mod`, so you don't need a compiler.

1. **Fresh boot.** If the camera was deployed before this power-on, or a try failed, take the
   battery out for 30 s first. Switching it off and on is not enough, because RAM survives that.
2. Bluetooth **On**, USB Connection = **Mass Storage**, then plug in USB.
3. From the repository folder, run one command. It does the normal Mods-tab deploy and adds the
   Shutter Sound mod in the same session.

   Windows (uses the venv that `redeploy_a7c.bat` creates):
   ```
   release\beta-stage1-ram\.venv\Scripts\python.exe tools\a7c_shutter_test_deploy.py --mod src\mods\shutter_sound\prebuilt\ShutterSound.mod
   ```
   macOS (`sudo` is needed for USB; see docs/MAC_EMULATOR_HANDOVER.md for the venv):
   ```
   sudo .venv/bin/python -B tools/a7c_shutter_test_deploy.py --mod src/mods/shutter_sound/prebuilt/ShutterSound.mod
   ```
4. Wait for `Post-deploy health PASS`. If the window then sits there and doesn't return, press
   **Ctrl+C**: everything is already installed.
5. Unplug USB → MENU → **Mods** (last tab) → **Shutter Sound** → Mod Status **ON** → pick a Sound.

Don't run Deploy (or `redeploy_a7c.bat` option 3) a second time on the same boot. The deploy above
already includes the Mods tab.

## Add your own sound

You can load up to three of your own sounds per power-on. They show up as **Custom 1**, **Custom 2**
and **Custom 3**.

1. **Pick a sound.** Use a WAV file: 16-bit PCM is the safest, but 8, 24 and 32-bit integer and
   stereo files are fine. Short and punchy works best: a click or "ka-chunk" of 0.1 to 0.5 s.
   The camera holds at most about **1.2 s**. If you have an MP3 or M4A, export it to WAV first, for
   example with Audacity (File → Export → WAV, signed 16-bit).
2. **Convert it** to the camera's format (Python standard library only, any OS):
   ```
   python tools/a7c_sound_to_adf.py mysound.wav -o mysound.bin --preview mysound_check.wav
   ```
   - Listen to `mysound_check.wav`: it is what the camera will play (mono, 8-bit, 24 kHz). The
     24 kHz rate comes from earlier reverse engineering; if your sound plays noticeably higher or
     lower in pitch on the camera, please report it.
   - By default sounds are cut at **300 ms**. For longer sounds add `--max-ms 1200`. The maximum is
     29,440 bytes, about 1,226 ms.
   - Leading silence is trimmed so the sound starts on the press; use `--no-trim` to keep it.
   - Volume: the sound is normalised to -1 dBFS peak; make it quieter with e.g. `--gain-db -8`.
   - 8-bit audio hisses a little on quiet tails. A short fade (`--fade-ms 20`) helps.
3. **Deploy with your sounds**, on a fresh boot as in the quick start. Simplest: drop the `.wav`
   (or `.bin`) files into the `sounds` folder and use option **6** (All); they are converted with
   the default settings and taken in name order. For your own converter settings, convert first and
   put the `.bin` in `sounds` instead. Or add one `--sound` per file in Custom 1, 2, 3 order:
   ```
   ... tools/a7c_shutter_test_deploy.py --mod src/mods/shutter_sound/prebuilt/ShutterSound.mod --sound mysound.bin --sound other.bin
   ```
   The helper checks every file (size, whole 32-byte blocks) before touching the camera. Each upload
   is read back byte for byte.
4. On the camera: Mods → Shutter Sound → **Sound = Custom 1** and switch **Mod Status ON**. You can
   change the Sound while the mod is ON, and the next shot uses the new sound.

The sounds live in camera RAM (`/tmp_bt/mods/ss_customN.bin`) and are gone after power-off, like
the Mods tab. Keep your `.bin` files and pass them again on the next deploy.

**Sharing sounds:** only share sounds you have the right to share. A `.bin` made by the converter
works on any ILCE-7C on FW 2.00.

## Using it

Mods > Shutter Sound:

- **Mod Status:** ON installs the trigger and swaps in the chosen sound. OFF removes the trigger
  and puts the stock samples back.
- **Sound:** Stock, Sony alt 3, Sony alt 4 (unused sounds that ship with the firmware), or
  Custom 1 to 3 (`/tmp_bt/mods/ss_custom1.bin` .. `3.bin`). A missing custom file keeps the
  last sound.

Notes:
- The sound plays once for every exposure-start message, so a continuous burst plays it for each frame.
- Only single shots were tested by ear (2026-12-06). Silent Shooting, bursts and movie mode are
  untested; the sound may also play in Silent Shooting while the mod is ON. Switch the mod OFF
  when you need silence.
- "Stock" with the mod ON plays the camera's own electronic shutter sound on top of the mechanical one.

## Why a trigger is needed

The a7C has no Shutter Type setting: outside Silent Shooting it always uses the mechanical
shutter, so the firmware never plays its stored electronic shutter sound
(`Dslr_Emnt_Shutter_Sha.bin`, beep id 0x0002). Swapping that file alone makes no sound you
can hear (camera test, 2026-12-06). While the mod is ON it does two things:

1. It finds the sound service's row for the shutter sound in RTOS memory and copies the chosen
   samples into that row's buffer. This goes through `/dev/mem`. The row moves between boots, so
   it is found by signature and by a byte-for-byte match with the stock file.
2. It points two of libObj.so's GOT slots at its own code:
   - `MWF::ObjPin::Send` (0x013d0264) only sets a flag on the exposure-start message
     (0x200a/0x1026), then tail-calls the real function.
   - `osal_wai_sem_tmo` (0x013d0e04) is a frequent call used as a heartbeat. It takes the flag
     and posts "play beep 0x0002" to ObjSystemSound (`IssueCommandAsync`).

   Both slots are checked before they are written: libObj is found in `/proc/self/maps`, and the
   slots are compared with `dlsym` and the libosal_uipc.so text range. They are restored on OFF.

Log: `/tmp_bt/mods/shutter_sound.log`. OFF also writes counters (shots, Send calls, heartbeats) and
the last 16 messages seen.

## Troubleshooting

| What you see | What to do |
|---|---|
| `FD_CATALOG begin failed rc=-16` | The camera was already deployed this power-on. Battery out 30 s, then retry. |
| Window sits after `health PASS` | Normal on some PCs/Macs (USB terminal switch-off). Ctrl+C is safe. |
| Upload stops with a USB timeout, no Mods tab | Battery out 30 s and retry. If it repeats on the same file, check that its size isn't a multiple of 512 bytes (the helper normally catches this). |
| Mods tab there, but no sound on shots | Mod Status must be ON and USB unplugged. If it is still silent, switch the mod OFF (this writes counters to the log), then read `/tmp_bt/mods/shutter_sound.log` with `--status` (see below) and report it. |
| `ss_err_file` in the log | That Custom slot has no file: pass it with `--sound` on the next deploy. |
| Sound plays but cuts off | Your file was longer than `--max-ms` (300 ms by default). Convert again with a larger value. |
| `ss_sem_shared` in the log, no sound | Screen Color was switched ON before Shutter Sound. Turn Screen Color OFF, Shutter Sound OFF and ON, then Screen Color ON. |
| Camera freezes | Battery out 30 s. Nothing was written to flash. Please report it with the log, if you can get it. |

## Building and deploying

Only needed if you change the code; the prebuilt mod is in `src/mods/shutter_sound/prebuilt/`
(sha256 `38a1cfd0fa37ad3a03c25befeedfa36e57a4de8c30aa826ad1161b1ab474853d`, built by the script below
with arm-linux-gnueabi-gcc 13.3; the build is reproducible).

```
bash src/mods/shutter_sound/build_a7c.sh          # needs arm-linux-gnueabi-gcc; -> .lab/builds/shutter-sound-a7c/
sudo .venv/bin/python -B tools/a7c_shutter_test_deploy.py \
    --mod .lab/builds/shutter-sound-a7c/ShutterSound.mod --sound click.bin --usb-backend libusb1
```

The helper runs the normal locked deploy unchanged and uploads the mod and the sounds with the
locked payloads, before the install. The locked manifest is not edited, and LUTs are skipped in
this session. Notes from the camera test:

- Switching the camera off and on does not clear RAM. If you get `FD_CATALOG begin failed rc=-16`,
  take the battery out for 30 s first.
- On macOS the session can hang after "health PASS", in the USB terminal disable. Ctrl+C is safe
  at that point.
- A file whose size is a multiple of 512 bytes makes the deployer's read-back time out. The helper
  refuses such a mod and pads such a sound with 32 zero bytes.
- `--status` opens a read-only session that also prints `shutter_sound.log`.

Tested in the emulator (hooks on and off, forced plays) and on the camera (2026-12-06).

## Future work

In rough order of value:

1. **Volume control.** Samples are plain signed 8-bit, so scaling them (with clipping) before the copy
   gives Low/Mid/High levels. Add a second submenu item; the core already supports several.
2. **Respect Silent Shooting** (and an explicit "Play on shot: On/Off" row). Read the camera's silent
   setting before playing, so the mod never makes noise when the user asked for silence. Test
   bursts and movie mode too.
3. **Sounds from the SD card.** For example `/A7CMOD/SOUND/*.BIN`, read with the read-only FAT/exFAT
   reader LookPicker already uses. Then a menu picker lists the files, and custom sounds need no USB
   deploy. Never write to the card.
4. **Confirm the 24 kHz rate by ear** with a known tone (a 1 kHz test file is easy to make with the
   converter). Then drop the warning above.
5. **Measure latency.** Log the time from the exposure-start message to the play. If the
   `osal_wai_sem_tmo` heartbeat turns out to be slow on some screens, find a better place to play
   from. Don't play from inside `ObjPin::Send`: the a7c-look authors report a deadlock there.
6. **Firmware-version independence.** Find the two GOT slots at run time by walking libObj's `.rel.plt`
   for the symbol names, instead of using fixed FW 2.00 offsets. Then the same mod could work on
   2.01 to 2.03.
7. **Faster ON.** Each ON maps and scans 512 KiB of `/dev/mem` for the sound row. Cache the row address
   for the boot, since it only moves between boots, and only re-check it (`row_ok`) on later ONs.
8. **Separate sounds for continuous shooting.** The firmware has a burst sound (`10FPS_Kasha`, beep 3)
   and unused alternates. A second picker could swap that row and play it in burst modes.
9. **Ship with the normal deploy** once the owner adds it to the locked manifest (see ROADMAP.md).
10. **Small cleanups.**
    - Gate the diagnostics (the message ring and counters) behind a build flag.
    - Remove a tiny race when ON follows OFF while another thread is still inside a hook. ON
      re-zeroes the mod's memory, including the saved real function pointers; keep those in a page
      that is not re-zeroed.

