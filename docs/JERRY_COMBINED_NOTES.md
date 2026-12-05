# a7C custom-code: combined technical notes (Jerry fork)

Purpose: one place that explains how the a7C (ILCE-7C) RAM/boot plugins work, how the repos I've looked at differ,
and what actually happened on Jerry's camera. Written so a future Claude session can continue without re-reading
everything. Fork of waisiwei17/sony-a7c-open-plugin (PolyForm Noncommercial 1.0.0, see LICENSE/NOTICE: keep notices,
personal non-commercial use only). Repo is private on purpose (it contains Sony-derived binaries).

**Evidence labels:** [SEEN] = observed on this PC/camera in this project. [DOC] = repo author's documentation, not
independently verified. [READ] = I read the code/doc text myself. [GUESS] = my inference.

---

## 1. Big picture

All of these projects do the same three things on a stock a7C:

1. **Get a root shell** on the camera over USB (Sony's undocumented "service mode", protocol in ma1co/Sony-PMCA-RE).
2. **Put code into the running camera app** (`im.elf`, PID ~162) without touching firmware files.
3. **Draw a UI and drive a kernel module** (`zvc_fl4.ko`) that applies a 3D LUT ("look") in the image pipeline.

They differ in (2) how code gets in, and in persistence (RAM only vs flash boot hook).

### 1.1 USB / service mode (shared by every repo)
- Camera in USB Mass Storage mode shows as `054C:0D29`. A vendor request ("StartSenser") makes it re-enumerate as
  `054C:0336` (service/"Senser" device). Then a challenge-response authentication (PMCA-RE `authenticate()`).
- After auth: (a) **terminal**: BusyBox `ash` over bulk endpoints, (b) **FileControl** (function 0xFF01): read files
  such as `/version.txt`, upload files to the camera.
- Terminal commands are wrapped in begin/done markers and parsed from the output stream.
- When the host process ends, the camera leaves USB mode and drops back (screen leaves the "Accessing" screen).
- Windows: needs a libusb-style driver on BOTH IDs (Zadig). See section 6 for what worked.
- ZV-E10 toolkit docs say the terminal route is the "2.02 route" and 2.03 uses a "Jiritsu" backend [DOC]; the a7C 2.03
  kit also refers to Jiritsu [DOC]. I did not test any a7C 2.03.

### 1.2 Camera facts that matter [DOC unless marked]
- CPU 4x Cortex-A5 (ARMv7, **no NEON**), kernel `3.0.27_nl-rt106` [SEEN], glibc 2.11 (build with GLIBC <= 2.4 symbols).
- `im.elf` = main camera app, ASLR on, ~190-196 threads [SEEN 196], PID 162 stable across boots.
- Writable places: `/tmp_bt` = **1 MiB RAM tmpfs**, only mounted while **Bluetooth is on** (libBTUtils mounts it) [DOC].
  `/tmp` and `/etc` are **persistent flash** (same partition `nflasha10`). `/setting` persistent.
- BusyBox is stripped: no sha256sum/xxd/head/tail/printf; `dd` has no `conv=notrunc`.
- Version string: FW 2.00 = `39119_05.2021111501` [SEEN via deployer check]; FW 2.03 = `39119_08.2026013101` [DOC].

---

## 2. How code gets in: two techniques

### A. "dlopen stub" injection (a7c-look-picker, a7c-203-look-kit) [READ README/docs]
- Origin: PCIEARIA/A6400-Extra-Menu.
- A tiny payload (416 B on 2.00, 688 B on 2.03) is written into an unused code cave inside `im.elf` via `/proc/162/mem`.
  One hook is patched so it jumps to the payload:
  - 2.00: the `dlopen` stub inside `libObj` (12 original bytes replaced).
  - 2.03: a 4-byte `bl` in `WidgetSystem::postMouseRelease` (`ff f7 42 ff` -> `79 f3 5a da`).
- First screen tap triggers the hook -> payload resolves libdl base at runtime, calls `dlopen` on the overlay `.so`
  (`/tmp_bt/a7c-look-ui2.so` on 2.00), then `dlsym` -> `a7c_look_attach_v1(...)`.
- The overlay draws with Sony widget calls and writes the chosen look to the kernel module via an inline `svc #0`.
- Hardcoded addresses (2.00): cave `0x0f07b708`, state `0x0406a920`, hook `0x06632a88`, dlopen `0x04019bb1`,
  dlsym `0x04019c49`. (2.03: libObj base `0x063bd000`, hook VA `0x69D551C`, cave `0x754E9D4`, dlopen +0xbb1, dlsym +0xc49.)
- Wrong firmware = wrong addresses = can corrupt the UI process. Both repos say so.
- **Persistence**: yes, via boot hook (section 4).

### B. mlv2 / SMOD v2 loader (open-plugin; originally ivica00/bionz-x-research) [READ source headers]
- `mlv2_guard` (13 KB userspace ELF) **ptrace-freezes all `im.elf` threads**, checks that no thread's PC is inside a
  patched window, writes a shim into a cave in `libtestcmd.so`, and repoints **three view hooks** in
  `viewUnified2.so` (`set_root`, `refresh`, `open_item`). Writes are read back; rolls back on error.
- The **shim** (tiny) loads `core.bin` from `/tmp_bt/mlv2/` into mmap'd RWX memory. Core can be hot-swapped.
- The **core** builds a fake 7th menu tab "Mods" inside Sony's menu tree and scans `/tmp_bt/mods/*.mod`.
- `.mod` files are SMOD v2: position-independent code + `RLC1` relocation table (kind 0 = libtestcmd.so,
  kind 1 = viewUnified2.so) so ASLR doesn't matter. Packed by `src/mlv2/pack_smod.py`.
- Request file `ML2Q` carries the shim/hook addresses; guard adds per-library base differences (reference layout is
  the A6400, the a7C values are corrected: SET_TEXT 0x181c84, SET_MODE 0x188b7c, REF_OP_NEW 0x001084d1 Thumb bit).
- Mods are menu-driven: the user taps "Look Picker"/"Menu Touch Full" inside the Mods tab. No screen-tap "ignition".
- **Persistence**: none in stage 1. Stage 2.3 boot shell exists in source (QEMU-tested only) [DOC].

### Kernel module `zvc_fl4.ko` (both A and B)
- 14,252 B, MIT, derived from dino2048/ZV-E10-Custom-LUT. Same file (sha256 `cc8bc5de...`) in look-picker and
  open-plugin. 2.03 kit ships `zvc_fl4_203.ko` (same size, symbols fixed for 2.03).
- Interface = syscalls: `0x7E5C` FD_LOAD (LUT packet), `0x7E5D` FD_APPLY (slot + 6 tune axes + strength 10-100%),
  `0x7E5E` FD_CATALOG (18-slot catalog). `FD_APPLY` register layout: bits [4:0] contrast, [9:5] saturation,
  [14:10] highlight, [19:15] shadow, [23:20] fade, [27:24] strength, [31:28] must be 0.
- Loaded with `insmod` (open-plugin and the 203 kit split the word as `a=ins;b=mod;$a$b` to dodge the toolkit's
  command filter in the 203 kit; open-plugin's own deployer calls `insmod` inside its allowlist) [READ].
- Colour changes only show with USB unplugged (service mode suspends live view).

---

## 3. The repos side by side

| | a7c-look-picker (harrisonzhenghanyu-web) | a7c-203-look-kit (huannanfeng) | sony-a7c-open-plugin (waisiwei17) |
|---|---|---|---|
| FW | 2.00 only | 2.03 only | 2.00 only |
| Technique | A (dlopen stub) | A (postMouseRelease hook) | B (mlv2 Mods tab) |
| UI trigger | tap once, then hold MENU 2 s | same + needs BT on | MENU -> Mods tab -> item |
| Features | 18 looks, 7/page | 18 looks + strength slider | 18 looks, 6-axis tune, A/B, SD LUT import, full touch menus, Fn grid |
| Persistence | **yes**, writes `/etc` hook + `/setting/zvc` | yes (needs self-built hook lib) | stage 1 none; stage 2.3 boot shell (untested on camera) |
| Writes flash | yes | yes | stage 1 no (RAM only) |
| Installer | `install.py` | manual shell commands / AI prompt | `deploy_a7c_beta.py` (allowlist, read-back) |
| Brick recovery | none | none | none (RAM only so battery pull restores) |
| Source for the UI | `src/` C | **no source** (binaries only) | full C source + tests + QEMU harness |
| Age (as seen 2026-12) | 5 days, 32 stars | 2 days, 4 stars | 2 days, ~10 stars |
| License | PolyForm NC | MIT (original parts) | PolyForm NC |

Upstream chain: Sony-PMCA-RE (USB) -> zv-e10-toolkit (terminal/Windows fixes) -> A6400-Extra-Menu (dlopen idea) ->
a7c-look-picker (a7C port) -> a7c-203-look-kit (2.03 port); bionz-x-research (mlv2 + qemu-a7c) -> open-plugin.
Research-only repos seen: binbin0227/a7c-shutter-sound-research (FW 2.00 audio), soralis0912/sony-a7c-feature-research
(2.03 service-mode / fwtool notes), qn06142/zv-e10-re.

Key design differences that matter to us:
- **Look-picker/203-kit write to flash** (hook in `/etc`, scripts in `/setting`) and say there is no recovery path.
  The open-plugin stage 1 never does, which is why we used it.
- **Open-plugin's Mods tab approach is menu-native** (survives UI redraws, no tap ignition) but needs the larger
  mlv2 stack. Look-picker is smaller (~9 KB overlay) but hooks fewer, more fragile places.
- Look-picker's boot-hook bug (A7C-000): the stock hook looked for `/tmp/autoexec.sh`, but `/tmp` mounts after the
  processes that could trigger it; fixed by pointing to `/etc/autoexec.sh` [DOC]. The 203 kit still uses
  `/tmp/autoexec.sh` and `/tmp/a7c-autoexec.so` [READ] - it may hit that same race [GUESS].

---

## 4. Persistence (autostart) options
- look-picker: `/etc/ld.so.preload` -> `/etc/a6400-autoexec.so` (45,428 B patched Sony-lib copy, sha256 `160971ca...`)
  -> `/etc/autoexec.sh` -> `/setting/zvc/zvc-boot.sh` (insmod, load catalog, swap loader). Waits ~37 s after boot.
  Reported once: whole UI froze when touched during the swap.
- 203 kit: build `a7c-autoexec.so` from your own `/usr/lib/libAK8975.so` with `tools/build_autoexec_a7c.py`.
- open-plugin stage 2.3: `a7c_preload.so` (4.9 KB) + `a7c_bootd.elf` (14.8 KB) + SD `/mods/` hot update, `boot.guard`
  strike counter, kill switches (`/tmp/A7C_OFF`, SD `A7C_OFF`). QEMU cases A/B/C/D green; **not tested on a camera** [DOC].
- Undo for any `ld.so.preload` hook: empty the file (`: > /etc/ld.so.preload`). Do not delete the `.so` files in `/etc`.

---

## 5. Safety rules distilled from all the repos
1. Exactly FW 2.00 (or 2.03 for that kit). The deployer reads `/version.txt` twice and aborts on mismatch [SEEN].
2. Never write `/usr`, `/system`, `nflasha*`. Prefer RAM-only (`/tmp_bt`).
3. Never run two USB sessions at once. After errors: unplug, **pull the battery**, don't hammer retries.
4. `/tmp_bt` needs Bluetooth ON [DOC]; deployer checks that it is tmpfs rw [SEEN pass].
5. Don't touch MENU/screen in the first ~60 s after a boot if a boot hook is installed.
6. `qemu-flush-cpu01` marker file is QEMU-only; never create it on a real camera.
7. Sony-derived binaries and any flash dump (serial number, Wi-Fi/BT keys) must not be shared or committed.

---

## 6. What happened on Jerry's camera (setup log) [SEEN]

PC: Windows 11, Python 3.13, Ryzen 7 3700X, virtualization (SVM) OFF in BIOS, WSL not installed.

1. Camera updated to FW 2.00 by user. Version string confirmed only by deployer: `39119_05.2021111501`.
2. `a7c-look-picker` flow (toolkit `senserShellCommand` + immediate `writeTerminal`): connected and authenticated in
   service mode, then **first terminal write failed** every time ("device does not recognize the command" on
   libusb-win32; "Input/Output Error" on libusbK). Tried different USB port, battery reset, framing patch, PC Remote
   mode ID (`054C:0D2B`, not pursued). Never got a shell this way. Camera drops out of USB after each failed session.
3. `open-plugin` deployer with **libusbK on both IDs and `--usb-backend libusb1`**: `check-only` PASSED: FileControl read
   of `/version.txt` (twice), kernel 3.0.27_nl-rt106, `/tmp_bt` tmpfs, im.elf PID 162.
   Differences from step 2 that might matter [GUESS]: it reads `/version.txt` via FileControl before enabling the
   terminal; it raises the USB timeout to 90 s; it sleeps 0.8 s and drains after `setTerminalEnable`; libusbK+libusb1.
   I did not isolate which one fixed it.
4. `deploy`: 7 files into `/tmp_bt`, FREEZE threads=196, INSTALLED shim + 3 hooks, RESUME result=0, `INSTALL_RC=0`,
   `MLV2_RESULT=0 changed=1`. Then the deployer's post-check raised `im.elf PID changed during deploy! before=162,
   after=[]` (the deployer's own consistency check; probably confused by the freeze/resume or terminal noise, not a
   real crash). **After unplugging: Mods tab present and the plugin works.** Sample size: 1 run.
5. Missing from upstream: `requirements.txt` listed 3 packages, but `vendor_usb` also imports AxmlParserPY, asn1crypto,
   PyYAML, tlslite-ng, six (certifi, comtypes, pywin32 on Windows). Fixed in this fork.
6. Drivers: libusbK is now bound to `054C:0D29` and `054C:0336`. To restore the camera as a normal USB drive:
   Device Manager -> libusbK devices -> ILCE-7C -> Uninstall device + tick "remove driver" -> replug (same for
   0336 under "Show hidden devices").

### Redeploy procedure after any power-off (what `redeploy_a7c.bat` automates)
1. Battery in, camera ON, **Bluetooth ON**, USB Connection = Mass Storage, cable straight into a rear USB port.
2. If it was deployed this boot: battery out 30 s first (otherwise "hooks already installed").
3. Run `redeploy_a7c.bat` (modes: `verify` offline, `check` read-only, default deploy). ~30-90 s.
4. Unplug USB. MENU -> Mods tab -> Menu Touch Full / Look Picker.
5. If the deploy ends with the `PID changed` error: unplug and look at the camera before doing anything else.

---

## 7. Open questions / not verified
- Which of the differences in section 6 step 3 fixed the terminal. Needs a controlled test (costs battery pulls).
- Whether the false "PID changed" error is reproducible, and a one-line fix (don't treat empty `pidof` right after
  resume as failure). Not changed in this fork yet because the deployer is hash/lock-sensitive and I haven't read all
  of it.
- Whether stage 2.3 boot shell works on a real camera (would remove the per-boot PC step, but writes flash).
- The emulator (`qemu-a7c`) needs: WSL2 (BIOS SVM on), a 1.86 GiB read-only dump of the camera flash (contains
  serial number/keys, keep local), ~20 min build. Not started. It covers roughly 85-90% of plugin testing, not real
  colour output.
- 2.03: no support in open-plugin; the 203 kit has no source. A port means re-deriving addresses per firmware.

## 8. File map of this fork (only what matters)
- `redeploy_a7c.bat` - Jerry's launcher (added).
- `release/beta-stage1-ram/` - deployer + 7 hash-locked payloads + `vendor_usb` (requirements fixed).
- `src/mlv2`, `src/mods/*`, `src/boot` - C sources. `tools/a7c_fw200_layout.py` = single source of truth for addresses.
- `docs/AGENT_GUIDE.md`, `docs/HANDOFF.md`, `docs/QEMU_DEV_SETUP.md` - upstream docs (Chinese), the best deep references.
- `docs/JERRY_QUICK_SUMMARY.md` - one-page version for the owner.
