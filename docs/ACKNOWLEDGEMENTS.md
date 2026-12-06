# Acknowledgements and upstream repositories / 致谢和上游仓库

This project stands on other people's public work. This page says **what we took from each project** and under which terms, so credit stays accurate.
本项目建立在许多前人的公开成果之上。本页逐一说明**我们从每个项目里用了什么**，以及对应的许可条件，确保署名准确。

The full license texts and commit snapshots are in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) and [NOTICE](../NOTICE). The per-mod `NOTICE` files under `src/mods/*/` list the details for each mod.
完整许可证文本与参考快照见 [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) 和 [NOTICE](../NOTICE)；各模块的细节见 `src/mods/*/NOTICE`。

Legend / 说明: **Code** = code is in this repo under the upstream's terms. **Reference** = we only read it for ideas and facts; no code was copied.
**Code** = 代码按原许可包含在本仓库；**Reference** = 仅参考其思路和事实，未拷贝代码。

## 1. Direct base / 直接基础

| Project / 项目 | License / 许可 | Use / 用途 | What we took / 我们用了什么 |
|---|---|---|---|
| [waisiwei17/sony-a7c-open-plugin](https://github.com/waisiwei17/sony-a7c-open-plugin) | PolyForm Noncommercial 1.0.0 | Code | This repo started as a copy of it (not a GitHub fork). The USB deployer, locked payloads, Mods tab, MenuTouchFull and LookPicker come from it. 本仓库以它为起点（复制，并非 GitHub fork）。USB 部署器、锁定载荷、Mods 标签页、MenuTouchFull 和 LookPicker 均来自该项目。 |
| [ivica00/bionz-x-research](https://github.com/ivica00/bionz-x-research) | MIT | Code | SMOD v2 module ABI, the `mlv2` loader design and the `qemu-a7c` emulator we use for offline tests. SMOD v2 模块接口、`mlv2` 加载器设计，以及离线测试用的 `qemu-a7c` 模拟器。 |
| [harrisonzhenghanyu-web/a7c-look-picker](https://github.com/harrisonzhenghanyu-web/a7c-look-picker) | PolyForm Noncommercial 1.0.0 (its `vendor/` files: MIT) | Code (vendor files) + ideas | The `zvc_fl4.ko` kernel module and the first a7C FW 2.00 proof that live looks work. Lesson that touch hit boxes must be about 2x the drawn box. `zvc_fl4.ko` 内核模块，以及在 α7C FW 2.00 上验证实时色彩可行；触控热区应约为绘制框 2 倍的经验。 |

## 2. Reference only, no code copied / 仅参考，未拷贝代码

| Project / 项目 | License / 许可 | What we learned / 参考内容 | Where it shows up / 对应位置 |
|---|---|---|---|
| [Tenderness-YU/a7c-look](https://github.com/Tenderness-YU/a7c-look) | GPL-3.0 | FW 2.03 work. The shutter-sound trigger idea (exposure-start message, system-sound play command, 24 kHz sound format) and hooking `libObj.so` GOT slots as a heartbeat. We re-checked every address on FW 2.00 and wrote our own code. FW 2.03 项目：快门声触发思路（曝光开始消息、系统声音播放命令、24 kHz 音频格式）及用 `libObj.so` GOT 槽做心跳。所有地址均在 FW 2.00 上重新核对，代码为自己编写。 | Shutter Sound, Screen Color heartbeat. [`src/mods/shutter_sound/NOTICE`](../src/mods/shutter_sound/NOTICE), [`src/mods/screen_color/NOTICE`](../src/mods/screen_color/NOTICE) |
| [PCIEARIA/A6400-Extra-Menu](https://github.com/PCIEARIA/A6400-Extra-Menu) | PolyForm Noncommercial 1.0.0 | The display colour matrix register layout (3x3, 11-bit coefficients, 512 = 1.0) first described for the A6400, which led us to the same fields on the a7C. It also gave ideas for the planned Cine 10-bit work. A6400 上最早描述的显示色彩矩阵寄存器布局，我们据此在 a7C 上找到相同字段；也为计划中的 Cine 10-bit 提供思路。 | Screen Color. [`docs/SCREEN_COLOR.md`](SCREEN_COLOR.md) |
| [huannanfeng/a7c-203-look-kit](https://github.com/huannanfeng/a7c-203-look-kit) | not stated, no source seen / 未声明，未见源码 | FW 2.03 autostart kit. Only the safety-fuse idea (a disable-hook flag file, a "blocked" flag after a crash) for a possible future autostart. FW 2.03 自启动套件，仅参考其安全保险丝思路（禁用标志文件、崩溃后封锁标志），供将来可能的自启动使用。 | [`docs/ROADMAP.md`](ROADMAP.md) |

## 3. Other third-party components / 其他第三方组件

`dino2048/ZV-E10-Custom-LUT`, `dino2048/zv-e10-toolkit`, `ma1co/Sony-PMCA-RE` and `nolan2628/ZVE10-Plugin` are credited in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md), including license and what is vendored.
其余上游（`ZV-E10-Custom-LUT`、`zv-e10-toolkit`、`Sony-PMCA-RE`、`ZVE10-Plugin`）的致谢、许可与引入范围见 [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)。

## 4. License note / 许可说明

This repository is PolyForm Noncommercial 1.0.0 (see [LICENSE](../LICENSE) and [NOTICE](../NOTICE)). Reference-only projects with other licenses (GPL-3.0) were not copied, so their terms do not apply to our code. If you think a credit is missing or wrong, please open an issue.
本仓库采用 PolyForm Noncommercial 1.0.0。仅参考的项目（如 GPL-3.0）未拷贝代码，其条款不适用于本仓库代码。如发现署名遗漏或有误，欢迎提 issue。

## 5. Contributors / 贡献者

| Who / 谁 | Role / 贡献 |
|---|---|
| [@waisiwei17](https://github.com/waisiwei17) | Original author of the plugin this repo is based on / 本仓库所基于插件的原作者 |
| [@jbera123](https://github.com/jbera123) (Jerry) | Maintainer, on-camera testing, direction / 维护者、真机测试与方向 |
| Claude (Anthropic) | AI pair: Shutter Sound, Screen Color, emulator work, docs / AI 协作：快门声、屏幕色彩、模拟器与文档 |
