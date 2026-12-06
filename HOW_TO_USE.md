# Sony a7C Mods tab: how to use (Windows)

Adds a **Mods** tab to the a7C menu: touch control for all menus, and 18 film looks with live tuning and SD-card LUT import.
It runs in camera **RAM only**. Nothing is written to the camera's flash. Pull the battery for 30 s and the camera is stock again.

Based on [waisiwei17/sony-a7c-open-plugin](https://github.com/waisiwei17/sony-a7c-open-plugin) (PolyForm Noncommercial 1.0.0).
This fork adds a one-click Windows menu (`redeploy_a7c.bat`) and some deploy fixes.
**Non-commercial use only.** Keep `LICENSE` and `NOTICE` if you pass it on.

> Unofficial. Not from Sony. Use at your own risk. Sony offers no recovery tool for the a7C if something ever goes wrong.

## You need
- Sony **a7C (ILCE-7C, first generation)** on firmware **exactly 2.00**. The tool checks this and refuses anything else.
  Check it in MENU → Setup → Version.
- A Windows PC with **Python 3.10 or newer**. Install it from python.org and tick "Add python.exe to PATH".
- A USB cable plugged directly into the PC, with no hub.
- Internet the first time only. The bat downloads its Python packages once.

## One-time setup
1. **Download** this repo: green **Code** button → **Download ZIP**, then unzip it anywhere.
   Keep the folder together, because the bat needs the `release` folder next to it.
   For a desktop icon, right-click `redeploy_a7c.bat` → Send to → Desktop (create shortcut).
2. **Camera settings:**
   - MENU → Network → Bluetooth Settings → Bluetooth Function = **On**. The plugin's RAM disk only exists while Bluetooth is on.
   - Airplane Mode = **Off**.
   - MENU → USB Connection = **Mass Storage**.
3. **USB driver with Zadig** (one time; get it from zadig.akeo.ie):
   1. Camera on, plug in USB.
   2. In Zadig, tick Options → **List All Devices**. Pick the device with USB ID **054C 0D29**, choose **libusbK**, then click Replace/Install Driver.
   3. Double-click `redeploy_a7c.bat` and press **1** (Check). The camera switches to a second USB mode.
      This first Check can fail, because that second mode has no driver yet. That's expected.
   4. In Zadig, pick the device with ID **054C 0336**, choose **libusbK**, then click Install.
   5. Press **1** again. It should end with **OK**.

   While the libusbK driver is installed, the camera no longer shows up as a USB drive on this PC.
   To undo it: Device Manager → libusbK devices → right-click the camera → Uninstall device → tick "remove driver" → replug.

## Every time you turn the camera on
The Mods tab is lost at every power-off, so load it again each time:

1. Camera **freshly booted**. If it was deployed before, or the last try failed: battery out 30 s, then power on.
2. Bluetooth **On**, then plug in USB.
3. Double-click `redeploy_a7c.bat` and press **3** (Deploy). Don't touch the camera for about 1 minute.
4. When it says **OK**: unplug USB → MENU → last tab on the right, **Mods**.

Colour looks only show with USB unplugged.

## Menu options
| Key | What it does | Touches the camera? |
|---|---|---|
| 1 Check | Connects, confirms FW 2.00 and that everything is ready | Reads only |
| 2 Verify | Self-test of the files on the PC | No |
| 3 Deploy | Loads the Mods tab into camera RAM | RAM only |
| 4 Status | Is the plugin running right now? | Reads only |
| 5 LUTs | Packs every `.cube` file in `luts\` and uploads it to the camera (RAM, `JERRY.BIN`) | RAM only. SD card untouched |
| 6 All | Deploy (3) plus the extra mods (Shutter Sound, Screen Color) and up to 3 custom shutter sounds from `sounds\`. Use it **instead of** 3, not after | RAM only |

## If it fails
- Every camera run saves its output to `redeploy_last.log`, next to the bat.
- "No Sony camera found": check the Zadig step (both IDs), the cable, and that USB Connection = Mass Storage.
- "/tmp_bt is NOT mounted": turn Bluetooth On and Airplane Mode Off, wait a few seconds, then retry.
- "FIRMWARE LOCK MISMATCH": your camera is not on 2.00. This tool won't run.
- If it fails half-way: battery out 30 s, power on, deploy again. Never run Deploy twice on the same boot.

## Custom LUTs
No card reader and no camera setting changes: LUTs go over the same USB link, into camera RAM.
1. Put up to 18 `.cube` files in the `luts` folder. Two test looks are included: `Mono_Green`, `Warm_Fade`.
   The file name becomes the look's name on the camera.
2. **Deploy (3) uploads them automatically.** Option **5** re-uploads them on the same boot,
   but in one test the Mods tab disappeared afterwards. Until that's fixed: change `luts\`, power-cycle, then Deploy.
3. Unplug USB → MENU → Mods → Look Picker → **Import** tab (RIGHT = rescan) → `JERRY.BIN` → OK.

They are gone at power-off like the Mods tab; the next Deploy uploads them again.
While `JERRY.BIN` is loaded, the Import tab shows it instead of packs on the SD card.
Advanced: `releaseeta-stage1-ram\lut_to_sd.py` can still write a pack onto the SD card itself (card reader, or MTP mode).

Format details: [`docs/LUT_IMPORT_GUIDE.md`](docs/LUT_IMPORT_GUIDE.md). It covers converting a `.cube` file into the camera's format on the SD card at `/ZVC/`.

## Shutter sound (optional)
A Mods-tab entry that plays a shutter sound of your choice on every shot, including up to three of
your own WAV files. It uses its own deploy command instead of option 3. See
[docs/SHUTTER_SOUND.md](docs/SHUTTER_SOUND.md) for the steps and how to convert your own sounds.

## Screen color (optional, camera test pending)
A Mods-tab entry that tints the screen Warm, Cool, Green or Magenta (5 to 50 %), live while you
pick. RAM only. It uses its own deploy command instead of option 3. See
[docs/SCREEN_COLOR.md](docs/SCREEN_COLOR.md).
