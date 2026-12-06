# sony-a7c-jerry: RAM-only Mods tab for Sony a7C (FW 2.00)

> Based on [waisiwei17/sony-a7c-open-plugin](https://github.com/waisiwei17/sony-a7c-open-plugin) (a copy, not a GitHub fork).
> License: PolyForm Noncommercial 1.0.0 (non-commercial only; keep `LICENSE`, `NOTICE`).

| I want to... / 我想... | Go to / 前往 |
|---|---|
| Use it (human) / 使用 | [HOW_TO_USE.md](HOW_TO_USE.md) |
| Deploy as an AI agent / AI 代理部署 | Sections 1 to 6 below |
| Understand how it works / 原理 | [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md), [docs/ROADMAP.md](docs/ROADMAP.md) |
| See credits and upstream repos / 致谢与上游仓库 | [Acknowledgements](#acknowledgements--致谢和上游仓库) |
| Upstream README (Chinese) / 上游中文 README | [README_UPSTREAM.zh-CN.md](README_UPSTREAM.zh-CN.md) |

This README is written for AI agents that deploy it for a user.

## 1. What it does (facts, do not re-verify)
- Loads a **Mods** menu tab into the running camera app (`im.elf`): touch for all menus, plus 18 film looks / LUT tuning / SD-card LUT import.
- **RAM only.** Files go to `/tmp_bt` (1 MiB tmpfs). Hooks live in process memory. Nothing is written to flash.
  Power-off loses everything, so deploy again after every boot. Battery out 30 s = stock camera.
- Works through Sony's USB service mode (Sony-PMCA-RE, vendored in `release/beta-stage1-ram/vendor_usb/`). No firmware update, no Sony app.
- Tested on a real ILCE-7C FW 2.00 from Windows 11 with **libusbK + `--usb-backend libusb1`**.
  Upstream docs say libusb-win32 / libusb0. On this fork's test PC that route failed, so use libusbK.

## 2. Hard requirements: check them, and stop if any one fails
| Requirement | How to check |
|---|---|
| Camera is ILCE-7C (first gen) | Ask the user |
| Firmware exactly 2.00 (`/version.txt` = `39119_05.2021111501`) | The tool checks this twice and aborts otherwise. Never bypass the check |
| Windows host, Python 3.10+ on PATH | `python --version` |
| Bluetooth ON, Airplane Mode OFF in the camera (otherwise `/tmp_bt` is not mounted) | Ask the user. Mode `check-only` verifies it |
| USB Connection = Mass Storage, direct cable | Ask the user |
| libusbK driver bound to **054C:0D29** and **054C:0336** (Zadig, one time) | Mode `check-only` succeeds |

## 3. Safety rules for agents
1. **Get the user's confirmation before every camera command** (`check-only`, `status`, `deploy`).
   They need the camera on and plugged in, and cannot touch it while a command runs.
2. Run **one** USB session at a time. Never run two deployer processes at once.
3. **Never run `deploy` twice on the same boot** after a failure. Ask the user to pull the battery for 30 s, power on, then retry.
4. Never edit the payloads, `MANIFEST.sha256`, the firmware lock, the command allowlists, or the `/tmp_bt` destination checks.
   Never write to `/etc`, `/tmp` (that is persistent flash on the a7C), `/setting` or `/usr`.
   Never add `/etc/ld.so.preload` or anything else that autostarts.
5. Do not install drivers yourself. Zadig is a GUI tool and needs admin. Guide the user through it (section 5).

## 4. Commands (non-interactive; use these, not the .bat)
`redeploy_a7c.bat` is the human menu. It contains `pause` and `choice`, so an agent will hang on it. Call Python directly:

```powershell
cd release\beta-stage1-ram
# one time: create the venv
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONUTF8 = "1"
# offline self-test (no camera)
.venv\Scripts\python.exe -I -B deploy_a7c_beta.py --mode verify-local
# read-only camera check
.venv\Scripts\python.exe -u -I -B deploy_a7c_beta.py --mode check-only --usb-backend libusb1
# load the Mods tab (writes only to camera RAM)
.venv\Scripts\python.exe -u -I -B deploy_a7c_beta.py --mode deploy --usb-backend libusb1
# upload luts/*.cube to camera RAM. CAUTION: on 2026-12-06 the Mods tab was gone after this second
# session on the same boot (cause unknown). Prefer `deploy`, which uploads the LUTs in the same session.
.venv\Scripts\python.exe -u -I -B deploy_a7c_beta.py --mode luts --usb-backend libusb1
# read-only: is the plugin running?
.venv\Scripts\python.exe -u -I -B deploy_a7c_beta.py --mode status --usb-backend libusb1
```
- Always pass `--usb-backend libusb1`. The default `libusb0` is upstream's route.
- Camera modes take 30 to 90 s. Use a timeout of at least 180 s.
- Each camera run writes a JSON audit log to `release/beta-stage1-ram/beta_logs/a7c-beta-<mode>-<time>.json`.
  It is written on failure too, with an `"error"` key. Read it to diagnose.
- After a deploy, the camera usually leaves USB service mode by itself. The user unplugs USB, then opens MENU → last tab (**Mods**).
  Colour looks only render with USB unplugged.

## 5. Normal agent flow
1. `verify-local` must print `[PASS] Offline payload SHA-256`.
2. Confirm section 2 with the user. On the first time on this PC, run the Zadig flow:
   1. User: Zadig → Options → List All Devices → the device with ID `054C 0D29` → **libusbK** → Install.
   2. Run `check-only`. It may fail once: the camera switches to `054C 0336`, which has no driver yet.
   3. User: Zadig → `054C 0336` → **libusbK** → Install.
3. Run `check-only`. Success prints `/version.txt verified twice`, `Preflight PASS`, and `[PASS] Stage 1 Beta check-only complete.`
4. The user power-cycles the camera if it was deployed or failed earlier on this boot. Then run `deploy`.
5. Success needs all of these lines: `INSTALL_RC=0`, `MLV2_RESULT=0`, `Post-deploy health PASS`, `[PASS] Stage 1 Beta deploy complete.`
6. Ask the user to unplug USB and confirm the **Mods** tab appears.

## 6. Error → action
| Output contains | Meaning | Action |
|---|---|---|
| `No Sony camera found in Mass Storage (054C:0D29) or Service Mode (054C:0336)` | No device, or no driver bound | Check the cable, USB Connection = Mass Storage and the camera is on. Redo Zadig for both IDs with **libusbK** |
| `/tmp_bt is NOT mounted as rw tmpfs` | Bluetooth is off | User: Bluetooth ON, Airplane OFF, wait 5 s, retry |
| `FIRMWARE LOCK MISMATCH` | Firmware is not 2.00 | Stop. Unsupported. Do not modify the lock |
| `Unexpected persistent hook present` | `/etc/ld.so.preload` or `/setting/zvc` exists (another tool installed autostart) | Stop. Tell the user; this deployer refuses on purpose |
| `Expected exactly 1 im.elf PID` | Garbled terminal reply, or the camera app restarted | User power-cycles (battery out 30 s), retry once |
| `mlv2 v2 hooks already installed; skipping install.` | Already deployed this boot | OK. The Mods tab should already be there |
| `im.elf PID changed during deploy` after `INSTALL_RC=0` | Usually a false alarm. The fork retries 5× first | User unplugs and checks for Mods. Do not re-run on this boot |
| `Unexpected im.elf hook/cave state (fail-closed)` | Unknown leftover state | Battery out 30 s, then retry. If it repeats, stop |
| `Timed out waiting for shell frame` / I/O error | USB session dropped | Battery out 30 s, replug, retry once |

To give the camera back to Windows as a normal USB drive: Device Manager → libusbK devices → uninstall the ILCE-7C with "delete driver" → replug.

## 7. Repo map
| Path | What |
|---|---|
| `redeploy_a7c.bat` | Human menu: 1 Check, 2 Verify, 3 Deploy, 4 Status, 5 LUTs. Saves `redeploy_last.log` |
| `release/beta-stage1-ram/deploy_a7c_beta.py` | The deployer (all modes) |
| `release/beta-stage1-ram/payloads/` + `MANIFEST.sha256` | 7 locked payloads, about 144 KiB. Never edit |
| `release/beta-stage1-ram/a7c_pack_lut_bundle.py`, `docs/LUT_IMPORT_GUIDE.md` | Convert `.cube` LUTs into SD-card `/ZVC/*.bin` |
| `luts/` | `.cube` files (max 18). `deploy` and `--mode luts` pack them and upload to camera RAM `/tmp_bt/ZVC/JERRY.BIN`, which LookPicker scans before the SD card. No SD write. `lut_to_sd.py` = optional SD-card writer (card reader / MTP) |
| `tests/test_stage1_ram_deploy.py` | Offline tests (`python -m unittest tests.test_stage1_ram_deploy`). `test_local_artifacts_match_locked_manifest` needs the gitignored `.lab/builds` and errors without it |
| `docs/HOW_IT_WORKS.md` | How the whole thing works: USB service mode, locked deploy, mlv2 loader and Mods tab, each mod, safety model |
| `docs/ROADMAP.md` | Future work and how to optimize: deploy fixes, Shutter Sound, screen colour, looks/touch, rules learned |
| `docs/SHUTTER_SOUND.md`, `src/mods/shutter_sound/` | Shutter Sound mod: pick a shutter sound (incl. your own WAVs via `tools/a7c_sound_to_adf.py`) and play it on every shot. Deploy with `tools/a7c_shutter_test_deploy.py` |
| `docs/SCREEN_COLOR.md`, `src/mods/screen_color/` | Screen Color mod: tint the screen (Warm/Cool/Green/Magenta, 5–50 %) through the display colour matrix, RAM only. Camera test pending. Deploy with `tools/a7c_mod_test_deploy.py --mod …` |
| `docs/MAC_EMULATOR_HANDOVER.md` | Running `qemu-a7c` on a Mac: camera dump, Ubuntu VM route, open questions. Start here for emulator work |
| `docs/JERRY_COMBINED_NOTES.md` | How the injection works: mlv2 loader, hooks, zvc_fl4 LUT syscalls |
| `docs/JERRY_NO_PC_OPTIONS.md` | SD-card autostart (stage 2.3) analysis. Writes flash, untested on a camera. Not for normal use |
| `AGENTS.md`, `DEPLOY_FOR_AGENT.md` | Upstream engineering rules and deploy guide (Chinese). Section 1 of this README overrides their USB driver choice |
| `src/`, `boot/`, `tools/` | Upstream sources and dev tools (cross-compile, QEMU, stage 2). Not needed to deploy |

## 8. Fork changes vs upstream
- `redeploy_a7c.bat` menu, plus a UTF-8 run log.
- `requirements.txt` lists all the imports the vendored USB layer needs.
- The post-deploy `pidof` check retries instead of failing on one empty answer.
- The im.elf PID is read as `IMPID=<pid>=END` so terminal noise can't corrupt it.
- The audit log is also saved on failure.
- LUT packs from `luts/` are uploaded to `/tmp_bt/ZVC` (allowlist extended by exactly that one directory).

## Acknowledgements / 致谢和上游仓库
This project builds on public work by others. Full details (what we took, license, reference-only vs code): [docs/ACKNOWLEDGEMENTS.md](docs/ACKNOWLEDGEMENTS.md).
本项目建立在他人的公开成果之上，详细说明（用了什么、许可、仅参考或含代码）见 [docs/ACKNOWLEDGEMENTS.md](docs/ACKNOWLEDGEMENTS.md)。

- [waisiwei17/sony-a7c-open-plugin](https://github.com/waisiwei17/sony-a7c-open-plugin): base of this repo / 本仓库的基础
- [ivica00/bionz-x-research](https://github.com/ivica00/bionz-x-research): SMOD v2, `mlv2`, `qemu-a7c` (MIT)
- [harrisonzhenghanyu-web/a7c-look-picker](https://github.com/harrisonzhenghanyu-web/a7c-look-picker): `zvc_fl4.ko`, live looks
- [Tenderness-YU/a7c-look](https://github.com/Tenderness-YU/a7c-look): shutter sound and hook ideas, reference only (GPL-3.0)
- [PCIEARIA/A6400-Extra-Menu](https://github.com/PCIEARIA/A6400-Extra-Menu): display colour matrix, reference only
- [huannanfeng/a7c-203-look-kit](https://github.com/huannanfeng/a7c-203-look-kit): autostart safety ideas, reference only
- Others (ZV-E10-Custom-LUT, zv-e10-toolkit, Sony-PMCA-RE, ZVE10-Plugin): [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)

## Contributors / 贡献者
- [@waisiwei17](https://github.com/waisiwei17): original plugin author / 原插件作者
- [@jbera123](https://github.com/jbera123) (Jerry): maintainer and on-camera tester / 维护者与真机测试
- Claude (Anthropic): AI pair for Shutter Sound, Screen Color, emulator work and docs / AI 协作
