# Shutter Sound mod (ILCE-7C FW 2.00)

**Status (2026-12-06): works on the camera.** With the mod ON, the chosen sound plays on every shot,
on top of the mechanical shutter. RAM only, like every mod here: a battery pull restores stock.

## Using it

Mods > Shutter Sound:

- **Mod Status:** ON installs the trigger and swaps in the chosen sound. OFF removes the trigger
  and puts the stock samples back.
- **Sound:** Stock, Sony alt 3, Sony alt 4 (unused sounds that ship with the firmware), or
  Custom 1 to 3 (`/tmp_bt/mods/ss_custom1.bin` .. `3.bin`). A missing custom file keeps the
  last sound.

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

## Custom sounds

```
python3 tools/a7c_sound_to_adf.py click.wav -o click.bin --preview click_preview.wav
```

This writes a headerless signed 8-bit mono PCM file at 24 kHz, padded to 32-byte blocks. It must
be 29,440 bytes (0x7300, about 1.2 s) or less.

## Building and deploying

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
