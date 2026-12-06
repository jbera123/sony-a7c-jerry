# How it works (sony-a7c-jerry, ILCE-7C FW 2.00)

A plain-language map of the whole project: how code gets onto a stock a7C, how the Mods tab appears,
and what each mod does inside the camera. For setup steps see [HOW_TO_USE.md](../HOW_TO_USE.md); for
what's next see [ROADMAP.md](ROADMAP.md). Deeper notes: [JERRY_COMBINED_NOTES.md](JERRY_COMBINED_NOTES.md).

## The one-line version

A PC talks to the camera over Sony's USB service mode, copies a few small files into a RAM disk
(`/tmp_bt`), and patches the running camera app (`im.elf`) in memory so that the menu gets an extra
**Mods** tab. Each entry in that tab is a small `.mod` file. Nothing is written to flash, so a battery
pull of 30 s returns the camera to stock, and you deploy again after each power-up.

```
PC (deploy_a7c_beta.py)
  │ USB service mode: authenticate, shell + file upload
  ▼
Camera RAM disk /tmp_bt (1 MiB, needs Bluetooth ON)
  ├─ mlv2_guard, mlv2.req, mlv2/core.bin ← the loader
  ├─ mods/   MenuTouchFull.mod, LookPicker.mod, ShutterSound.mod, ScreenColor.mod …
  └─ zvc_fl4.ko                           ← kernel module for looks (LUTs)
  │
  ▼
im.elf (the camera app) gets 3 menu hooks → Mods tab → each .mod's ON/OFF and submenu rows
```

## 1. Getting in: USB service mode

- In Mass Storage mode the camera is USB `054C:0D29`. A vendor request makes it re-appear as the
  service device `054C:0336`, followed by a challenge-response login (protocol from
  [ma1co/Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE)).
- After login there are two channels: a BusyBox shell, and a file channel to read and upload files.
- On Windows both IDs need the libusbK driver and the deployer runs with `--usb-backend libusb1`.
  On macOS the same works with `sudo`.

## 2. The deploy: locked, checked, RAM only

`release/beta-stage1-ram/deploy_a7c_beta.py` is deliberately strict:

1. Reads `/version.txt` twice and stops unless it is exactly FW 2.00 (`39119_05.2021111501`).
2. Checks that `/tmp_bt` is a writable RAM tmpfs (it only exists while Bluetooth is on). `/tmp` on this
   camera is flash, so it is never used.
3. Uploads only files whose size and sha256 are in `release/beta-stage1-ram/MANIFEST.sha256`, to paths on an
   allowlist under `/tmp_bt`, and reads every file back byte for byte.
4. Loads `zvc_fl4.ko`, then runs the loader (section 3) and checks its result.

Extra mods that are not in the locked release (Shutter Sound, Screen Color) go up with
`tools/a7c_mod_test_deploy.py --mod X.mod`. It runs the same deployer unchanged and adds the files
to the same session, under the same allowlist and read-back.

Rules learned the hard way: one USB session per boot (a second one has made the Mods tab vanish);
the power switch is only standby, so to deploy again pull the battery; a file that is an exact
multiple of 512 bytes hangs the USB read-back.

## 3. The loader: how the Mods tab appears (mlv2 / SMOD v2)

From [ivica00/bionz-x-research](https://github.com/ivica00/bionz-x-research), with a7C FW 2.00
addresses corrected in `tools/a7c_fw200_layout.py`:

- **guard** (`mlv2_guard`) pauses every thread of `im.elf` with ptrace, checks that no thread is
  inside the code it is about to change, writes a tiny **shim** into unused space in
  `libtestcmd.so`, and points three menu functions of `viewUnified2.so` (set root, refresh,
  open item) at it. Every write is read back, and it rolls back on error. Then it resumes the app.
- The **shim** maps `core.bin` from `/tmp_bt/mlv2/` into memory.
- The **core** adds a seventh menu tab, **Mods**, built from Sony's own menu widgets, and lists every
  `/tmp_bt/mods/*.mod`.
- A **`.mod`** (SMOD v2) is position-independent ARM code plus a small relocation table (`RLC1`)
  that tells the core which library each fixed address belongs to, so the random load addresses
  (ASLR) don't matter. It exports ON/OFF and, optionally, submenu rows such as "Tint" or "Sound".
  Mods are built with `src/mlv2/pack_smod.py` and each build script checks that the code has no
  absolute addresses.

## 4. The mods

| Mod | What you get | How it works inside |
| --- | --- | --- |
| **Menu Touch Full** | Touch for all menus and the Fn grid | Reads touch events and turns taps and swipes into the stock menu's own key codes (Enter, Menu) and focus moves, for the menu list, its popups and the Fn grid. |
| **Look Picker** | 18 film looks, strength, 6 tuning sliders, A/B, LUT import | A touch overlay drawn with Sony's widget system. It talks to the kernel module `zvc_fl4.ko` with three system calls: load a LUT (`0x7E5C`), apply slot + tuning (`0x7E5D`), load the 18-slot catalog (`0x7E5E`). The module applies a 3D LUT in the image pipeline. Derived from [ZV-E10-Custom-LUT](https://github.com/dino2048/ZV-E10-Custom-LUT). |
| **Shutter Sound** | Pick a shutter sound (Sony alternates or up to 3 of your own WAVs), played on every shot | Copies the chosen sound into the camera's shutter-sound buffer in RAM, then hooks the "exposure start" message (libObj `ObjPin::Send`, category `0x200a` id `0x1026`) through its GOT slot. On each shot the heartbeat (below) asks the camera's own sound service to play that sound. See [SHUTTER_SOUND.md](SHUTTER_SOUND.md). |
| **Screen Color** (camera test pending) | Tint the screen Warm, Cool, Green or Magenta, 5 to 50 %, live while picking | Scales the display chip's 3×3 colour matrix (hardware registers at `0xF3445300`) through `/dev/mem`, and re-applies it every 100 ms when the firmware writes its own values back. See [SCREEN_COLOR.md](SCREEN_COLOR.md). |

### Patterns every new mod uses

- **GOT hooks:** to react to something in the camera app, swap one pointer in libObj's GOT (its table
  of library function addresses) for the mod's function, which does a tiny bit of work and then
  calls the original. OFF swaps the pointer back, but only if it still points at this mod.
- **Heartbeat:** libObj's `osal_wai_sem_tmo` is called many times a second, so hooking it gives a mod
  a regular tick without starting a thread. Shutter Sound and Screen Color both use it (today:
  turn Shutter Sound ON first).
- **Find, don't hardcode:** things that move between boots (the sound table, library bases) are found
  at run time by signature and checked before use.
- **Log to `/tmp_bt/mods/<mod>.log`** with short tags, and read it with a read-only `--status`
  session.

## 5. Safety model

- **RAM only.** Every file lives in `/tmp_bt`. Hooks and register writes vanish on a battery pull.
  Nothing touches `/usr`, `/system`, `/setting/Backup.bin` or the flash partitions, and nothing installs
  an autostart.
- **Never the factory calibration.** Screen and sensor calibration go through `Backup_write`, which
  writes flash. Mods avoid those paths entirely.
- **Fail closed.** Wrong firmware version, wrong file hash, unexpected bytes at a hook address: stop
  and report, never force.
- **Emulator first.** Every mod runs in `qemu-a7c` (built from the owner's own camera dump) before it
  goes near the camera. The emulator can't show audio, real exposures or screen colour, so those
  need a camera test, and every camera step needs the owner's OK. See
  [MAC_EMULATOR_HANDOVER.md](MAC_EMULATOR_HANDOVER.md).
- Full rules: [AGENTS.md](../AGENTS.md).

## 6. Where things are

| Path | What |
| --- | --- |
| `release/beta-stage1-ram/` | Deployer, locked payloads, USB layer |
| `src/mlv2/` | Loader: guard, shim, core, `pack_smod.py` |
| `src/mods/<name>/` | One folder per mod: source, `build_a7c.sh`, `prebuilt/`, `NOTICE` |
| `tools/` | Layout checks, deploy helpers, sound converter |
| `tests/` | Offline tests (some need the private `.lab/` dump) |
| `docs/` | Guides per mod, roadmap, emulator, licences |
