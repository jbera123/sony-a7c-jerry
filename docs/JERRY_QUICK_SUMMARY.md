# a7C quick summary (for Jerry)

## What you have
Your a7C (FW 2.00) runs a **RAM-only plugin**: a new **Mods** tab in the MENU with
- **Menu Touch Full**: touch control for all menus and the Fn grid
- **Look Picker**: 18 film looks, strength, 6 tuning sliders, A/B compare, SD-card LUT import

Nothing is written to the camera's flash. Battery out 30 s = back to stock.
It disappears on every power-off, so you redeploy from the PC each time.

## Redeploy (every power-off)
1. Camera ON, **Bluetooth ON**, USB Connection = **Mass Storage**, plug into a rear USB port.
2. Double-click **`redeploy_a7c.bat`** (it asks before touching the camera). ~1 minute.
3. Unplug USB. MENU -> Mods tab (far right).

Other modes: `redeploy_a7c.bat verify` (offline), `redeploy_a7c.bat check` (read-only look at the camera).
If it was already deployed this boot, pull the battery for 30 s first.
If the log ends with "im.elf PID changed" but the Mods tab is there, it worked (false alarm seen once; a retry fix is in, unconfirmed on camera).

## The repos, in one line each
| Repo | What it is | Verdict |
|---|---|---|
| **sony-a7c-open-plugin** (this fork) | RAM-only, Mods tab, most features, full source | **In use. Works.** |
| a7c-look-picker | Look picker only, writes a boot hook to flash | Never connected on your PC; no brick recovery |
| a7c-203-look-kit | Same idea for FW 2.03, no source, manual steps | Only if you move to 2.03 |
| bionz-x-research | Where the Mods loader and the emulator come from | Reference |
| zv-e10-toolkit / Sony-PMCA-RE | The USB service-mode layer everything uses | Plumbing |

## Why the first tool failed and the second worked
Same USB route, but the first tool failed on its first command every time. The second connected fine using
**libusbK drivers** and a different command order. I don't know which change fixed it.

## Things to know
- Exactly FW 2.00 only. Other versions are refused (or would break).
- Colour changes only show **with USB unplugged**.
- No official recovery if you ever write flash, which is why RAM-only is the safe choice.
- The USB drivers are changed (libusbK). To get the camera back as a normal USB drive: Device Manager ->
  libusbK devices -> uninstall ILCE-7C with "remove driver" -> replug.

## Possible next steps
- **Autostart** (no PC every boot): upstream "stage 2.3" boot shell exists but is untested on a real camera
  and writes flash. I would not do this yet.
- **Emulator**: needs BIOS SVM on + WSL2 + a 1.86 GiB dump of your camera. Only worth it for changing the code.
- The false "PID changed" error is fixed in code (retries). Passed offline tests; still to confirm on the camera.

Full details: `docs/JERRY_COMBINED_NOTES.md`.
