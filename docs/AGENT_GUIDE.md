# AGENT_GUIDE.md — Sony α7C (ILCE-7C FW 2.00) AI 开发与逆向踩坑手册

> **用途**：本文件面向后续接手研究、二次开发或回归测试的开发者与 AI Agent，配合根目录 [`AGENTS.md`](../AGENTS.md)（生死安全红线）和 [`docs/HANDOFF.md`](HANDOFF.md)（实时进度快照）使用。读完这三份文件即可全面掌握全仓结构、已实证架构细节、真实踩坑根因与验证标准。
> **阅读顺序**：`AGENTS.md`（最高约束） → `docs/AGENT_GUIDE.md`（本文件：架构/实证/踩坑） → `docs/HANDOFF.md`（最新进度与基线）。
> **隐私红线**：严禁在本文件或任何入库文件中记录机身序列号、`/setting` 或 `/cert` 私人数据。
> **版权与防抄袭**：本项目归属 **[https://github.com/waisiwei17/sony-a7c-open-plugin](https://github.com/waisiwei17/sony-a7c-open-plugin)**（PolyForm Noncommercial 1.0.0），严禁任何形式商用；引用或参考本文档实证机制/代码均须在显眼位置注明来源并保留 `NOTICE`。

---

## 1. 一句话项目全景

本项目在 **Sony α7C 一代（`ILCE-7C`，严格锁定 FW `2.00` = `39119_05.2021111501`）** 上，在根目录 [`LICENSE`](../LICENSE)（PolyForm Noncommercial 1.0.0 + [`NOTICE`](../NOTICE)）授权与 `src/` 独立 Clean-Room MIT 源码边界内，构建了一套安全、模块化、可热加载、可一键熔断回退的机内插件体系：

- **底层底座（`src/mlv2/`）**：基于 SMOD v2 规范的纯 RAM 注入加载器，在索尼原厂主菜单中无侵入挂出第 7 页签 **`★ (Mods)`**。
- **模块 1（`src/mods/menu_touch_full/`）**：`MenuTouchFull.mod` v3.2 —— 原生菜单 + 1,500+ 子类居中黑框二级弹窗 + `Fn` 12 宫格精确全触屏交互。
- **模块 2（`src/mods/look_picker/`）**：`LookPicker.mod` v2.2.3 —— 封装 MIT `zvc_fl4.ko` 实时色彩管线的全中文「Live-View Glass Rail」悬浮玻璃侧栏 + 无 RWX 的 `zvc_ctl.elf`，实现 18 档内置 LUT + 6 轴硬件级纯内存微调 + SD 卡 `/ZVC/*.bin` 只读热导入（实机 A/B 复测全通 ✅，已修复 Issue #1 无 `/ZVC/` 穿透裸块设备冲突并发布 `v0.2.1-beta`）。
- **模块 3（`src/boot/`，阶段 2.3 QEMU 终验完成，真机待人工门禁）**：`-nostdlib` 两层极简引导壳（`a7c_preload.so` `4,876 B` + `a7c_bootd.elf` `14,836 B`）+ SD 卡 `/mods/` 热更新 + `boot.guard` 熔断保护 + `A7C_OFF` 一键旁路。
- **严格分工工作流**：
  - **开发 Agent**：负责逆向分析、代码实现、编译、单元测试与真机纯 RAM 部署（需用户人工确认门禁）；
  - **独立测试 Agent**：负责离线 ABI、Unicorn 回归与 `qemu-a7c` 整机隔离仿真（验收后必须删除 `emmc.qcow2` 并确保 `QEMU_CLEAN`）。

---

## 2. 仓库目录地图（什么东西在哪里）

| 路径 | 角色与说明 | 许可 / 状态 |
| --- | --- | --- |
| [`AGENTS.md`](../AGENTS.md) | **最高约束**：目标基线、四阶段边界、六条生死安全红线 | 工程规范 / 入库 |
| [`LICENSE`](../LICENSE) & [`NOTICE`](../NOTICE) | **整仓授权与防抄袭条款**：PolyForm NC 1.0.0 + 强制署名与禁止商用声明 | PolyForm NC 1.0.0 |
| [`DEPLOY_FOR_AGENT.md`](../DEPLOY_FOR_AGENT.md) | 面向所有 AI Agent 的零失误纯 RAM 部署指南（与 `release/` 内副本字节同步） | 文档 / 入库 |
| [`docs/AGENT_GUIDE.md`](AGENT_GUIDE.md) | **本文件**：架构地图、真机实证机制与核心踩坑汇总 | 文档 / 入库 |
| [`docs/LUT_IMPORT_GUIDE.md`](LUT_IMPORT_GUIDE.md) | SD 卡 `/ZVC/*.bin` 打包、`.cube` 转换与机内导入排错指南 | 文档 / 入库 |
| [`docs/HANDOFF.md`](HANDOFF.md) | 实时进度、最新产物 SHA-256 清单、实机/QEMU 验收记录与待办 | 文档 / 入库 |
| [`docs/UPSTREAM_LICENSES.md`](UPSTREAM_LICENSES.md) | 7 个上游仓库许可证隔离矩阵（严禁混编 PolyForm NC / GPL-3.0） | 文档 / 入库 |
| [`docs/QEMU_DEV_SETUP.md`](QEMU_DEV_SETUP.md) | 从零搭建 WSL2 + `qemu-a7c` 离线虚拟测试环境完整手册 | 文档 / 入库 |
| [`release/beta-stage1-ram/`](../release/beta-stage1-ram/) | **独立纯 RAM 测试分发包**（7 份已锁哈希载荷 `147,176 B` + `a7c_pack_lut_bundle.py` + `vendor_usb/`） | 仓库发布包 / 入库 |
| [`src/mlv2/`](../src/mlv2/) | SMOD v2 加载器：`mlv2_guard.c`、`shim.c`、`core.c`、`mlv2.h`、`mlv2_sys.h`、`pack_smod.py`、`build_a7c.sh` | Clean-Room MIT / 入库 |
| [`src/mods/menu_touch_full/`](../src/mods/menu_touch_full/) | `MenuTouchFull.mod` v3.2 源码、trampoline、参考布局与构建脚本 | Clean-Room MIT / 入库 |
| [`src/mods/look_picker/`](../src/mods/look_picker/) | `LookPicker.mod` v2.2.3、`zvc_sd.h`（3 层 SD 解析器）、`zvc_ctl.c`、`gen_looks_header.py`、`zvc_looks_data.h` | Clean-Room MIT / 入库 |
| [`src/boot/`](../src/boot/) | 阶段 2.3 `-nostdlib` 极简引导壳：`a7c_preload.c`、`a7c_bootd.c`、`a7c_sd_fs.h`、`a7c_boot_proto.h` | Clean-Room MIT / 入库 |
| [`tools/a7c_fw200_layout.py`](../tools/a7c_fw200_layout.py) | **唯一地址与哈希准绳**：锁死 4 核心二进制 SHA-256 与所有已验证偏移 | MIT / 入库 |
| [`tools/verify_elf_abi.py`](../tools/verify_elf_abi.py) | 零依赖 ELF/ABI 门禁（Cortex-A5 `softfp`、禁 NEON、默认 `GLIBC <= 2.4`、禁 RWX、`.ko` 禁 Thumb MOVW/MOVT） | MIT / 入库 |
| [`tools/a7c_stage1_ram_deploy.py`](../tools/a7c_stage1_ram_deploy.py) | **Fail-Closed 纯 RAM 真机部署器**（锁死 7 文件全 SHA-256 `147,176 B`、双遍版本锁、仅写 `/tmp_bt`） | MIT / 入库 |
| [`tools/a7c_pack_lut_bundle.py`](../tools/a7c_pack_lut_bundle.py) | `ZVLOOK01` LUT 合集打包器与 `.cube` 转换 CLI（`inspect` / `pack` / `convert-cube`） | MIT / 入库 |
| [`tools/a7c_prepare_sd.py`](../tools/a7c_prepare_sd.py) | 阶段 2.3 SD 卡 `/mods/`、`/a7c_boot/` 与 QEMU exFAT 测试镜像生成工具 | MIT / 入库 |
| [`tools/a7c_stage2_boot_shell.py`](../tools/a7c_stage2_boot_shell.py) | 阶段 2.3 极简引导壳管理器（默认 `--dry-run`，持久写入需双门禁显式确认） | MIT / 入库 |
| [`tools/a7c_wbi_inspect.py`](../tools/a7c_wbi_inspect.py) | `nflasha5` WBI 暖启动休眠镜像只读分析器 | MIT / 入库 |
| [`tests/`](../tests/) | **35 项**离线 + Unicorn ARMv7 真实仿真单元测试（当前 35/35 全绿） | MIT / 入库 |
| `refs/` | 7 个上游只读参考仓；其中 `refs/a7c-look-picker/vendor/zvc_fl4.ko` 为 **MIT** | `.gitignore` 忽略 |
| `.lab/` | 真机备份、提取二进制、构建产物、QEMU 脚本截图、真机审计日志与 WSL 虚拟盘 | `.gitignore` 忽略 |
| `.venv/` | Windows Python 隔离环境（`pyelftools`/`unicorn`/`capstone`/`pillow`/`pyusb`/`libusb-package`/`pycryptodomex`） | `.gitignore` 忽略 |

---

## 3. 核心架构与构建验收命令

```mermaid
flowchart LR
  Host["宿主机 a7c_stage1_ram_deploy.py<br/>(单线程 USB Service Mode)"]
  TmpBT["相机内存盘 /tmp_bt (1 MiB tmpfs)<br/>纯 RAM 7 载荷 = 147,176 B (143.7 KiB)"]
  Kmod["zvc_fl4.ko + zvc_ctl<br/>(18档内置目录 + FD_APPLY 0x7E5D)"]
  Guard["mlv2_guard_compact.elf (13,412 B)<br/>(ptrace 冻结 im.elf ~194线程 -> 打入 shim)"]
  Core["mlv2/core.bin (10,736 B)<br/>(第 7 页签 Mods + RLC1 ASLR 重定位)"]
  MTF["MenuTouchFull.mod v3.2 (5,104 B)<br/>(全菜单 + 1500子类弹窗 + Fn 12宫格)"]
  LP["LookPicker.mod v2.2.3 (62,988 B)<br/>(全中文 UI + 6轴微调 + 3层 SD /ZVC/ 热导入)"]
  SD["SD 卡 /ZVC/*.bin<br/>(libInfraFsys.so 实景只读 + 8.3 回退)"]

  Host -->|写入+逐字节读回| TmpBT
  TmpBT --> Kmod
  TmpBT --> Guard --> Core
  Core --> MTF
  Core --> LP
  LP -->|内联 svc #0 FD_APPLY / 目录热切| Kmod
  SD -->|CRC32 校验热导入| LP
```

### 3.1 常用构建、门禁与验收命令

```powershell
# 1. 在 WSL2 Ubuntu 24.04 (A7C-Ubuntu-24.04) 全量交叉编译所有模块（带 Cortex-A5 softfp ABI）
wsl -d A7C-Ubuntu-24.04 bash -lc "cd /mnt/e/AI/Antigravity/a7c && bash src/mlv2/build_a7c.sh && bash src/mods/menu_touch_full/build_a7c.sh && bash src/mods/look_picker/build_a7c.sh && bash src/boot/build_a7c_boot.sh"

# 2. 运行全套离线 + Unicorn ARMv7 仿真单元测试（当前 35 项）
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v

# 3. 验证独立纯 RAM 发布包完整 SHA-256 与依赖（不碰相机）
.\.venv\Scripts\python.exe -B release/beta-stage1-ram/deploy_a7c_beta.py --mode verify-local

# 4. 严格 ELF/ABI 门禁（默认 GLIBC <= 2.4、禁 NEON、禁 RWX）
.\.venv\Scripts\python.exe -B tools/verify_elf_abi.py --mode exec .lab/builds/mlv2-a7c/mlv2_guard_compact.elf
.\.venv\Scripts\python.exe -B tools/verify_elf_abi.py --mode exec .lab/builds/look-a7c/zvc_ctl.elf
.\.venv\Scripts\python.exe -B tools/verify_elf_abi.py --mode exec .lab/builds/boot-a7c/a7c_bootd.elf
.\.venv\Scripts\python.exe -B tools/verify_elf_abi.py --mode shared .lab/builds/boot-a7c/a7c_preload.so
.\.venv\Scripts\python.exe -B tools/verify_elf_abi.py --mode kmod refs/a7c-look-picker/vendor/zvc_fl4.ko

# 5. 真机纯 RAM 部署（必须先经用户人工确认门禁，单线程串行执行）
.\.venv\Scripts\python.exe -B tools/a7c_stage1_ram_deploy.py --mode deploy
```

---

## 4. 真机实证硬件与固件基础陷阱（必背，切忌踩旧坑）

### 4.1 内存、分区与 BusyBox 陷阱
1. **`/tmp` 不是内存盘，且 `/tmp_bt` 依赖蓝牙开启！**
   - 在 α7C 上 `/tmp` 与 `/etc` 共用持久 eMMC 分区 `nflasha10`；只有 `/tmp_bt` 是 `1024 KiB`（1 MiB）RAM `tmpfs`。纯 RAM 模式所有临时文件**只能放 `/tmp_bt`**，当前 7 份运行时产物总计 **`147,176 B`（`143.7 KiB` ≈ 14.0%）**，远低于上限。
   - **实证补遗（原厂 `nflasha15:/lib/libBTUtils.so`）**：`/tmp_bt` 并非无条件常驻挂载——它由索尼蓝牙服务 `libBTUtils.so` 在**蓝牙功能开启（且飞行模式关闭）**时动态执行 `mount tmpfs,size=1M /tmp_bt` 并启动 `/usr/bin/startBTCore.sh`（`bsa_server`），库内同样存在对应的 `umount` 卸载路径。若相机关闭蓝牙或开启飞行模式，`/proc/mounts` 中仅能看到 `/tmp_network`（`1024k`）与 `/tmp_ipsec`（`128k`）而**没有 `/tmp_bt`**。因此纯 RAM 部署前必须确保相机开启蓝牙并关闭飞行模式，使用期间也请保持蓝牙开启。
2. **真机 `im.elf` 启用 ASLR 且 PID 动态变化**：真机实测 `PID=162`、`193~194` 个活跃线程、`view_bias=0x00a77000`、`testcmd_bias=0xfef67000`。所有 `.mod` 必须经 `pack_smod.py` 生成 `RLC1` 重定位表（参考基址：`libObj.so @ 0x05d00000`、`viewUnified2.so @ 0x155e6000`、`CautionConfig.so @ 0x17000000`），落入参考区间内的魔数常量（如 `0x17a2a545`）必须加 `--no-reloc`。
3. **机内 BusyBox 极度裁剪**：缺 `sha256sum`/`xxd`/`head`/`tail`/`stat`/`df`/`ps`/`wc`/`printf`/`tr`，且 `dd` 不支持 `conv=notrunc`；另外交互式 `ash` 会话命令**严禁以 `exit` 结尾**（否则会杀死持久 shell 导致超时）。
4. **`qemu-flush-cpu01` 仅限 QEMU**：真机绝不可创建 `/tmp_bt/mlv2/qemu-flush-cpu01`（真机保持完整 4 核 `CPU0..3` `cacheflush`）。

### 4.2 α7C FW 2.00 实证键码与 PLT 勘误（与 A6400 全部不同！）
- **物理键事件码（较 A6400 整体偏移 `-0x10`）**：
  - `CENTER/OK = 0x15010042`（抬起 `0x41`）
  - `UP = 0x15010052`、`DOWN = 0x15010062`、`RIGHT = 0x15010072`、`LEFT = 0x15010082`
  - `WHEEL_CW = 0x15010092`、`WHEEL_CCW = 0x150100a2`
  - `MENU = 0x150100f2`（**上游 A6400 是 `0x15010102`，千万别抄错！**）
- **`mlv2` PLT 偏移勘误**：上游 `bionz-x-research` 对 α7C 的 `SET_TEXT`（`0x181c44`）和 `SET_MODE`（`0x188b3c`）各少算 `0x40`；实证 Thumb PLT 为 `SET_TEXT = 0x181c84`、`SET_MODE = 0x188b7c`；`REF_OP_NEW` 必须是带 Thumb bit 0 的 `libObj + 0x001084d1`。一切以 [`tools/a7c_fw200_layout.py`](../tools/a7c_fw200_layout.py) 为唯一准绳。

### 4.3 UI 线程亲和性与触控硬件上限
1. **`ux::wgtsys` 严格绑定 Appframework UI 线程**：`EventManager::push` 运行在 Input 线程，绝不能在 hook 里直接操作控件（否则高频按键触发 `SIGABRT`）。`LookPicker.mod` 采用「Input 线程写 `volatile` 队列 → UI 线程 `lp_tick()` 合并绘制」范式，所有自绘 UI 必须沿用此模式。
2. **触屏多点硬件限制**：α7C 触摸 IC（FocalTech @ I2C `0x20`）芯片本身支持 2 点，但索尼 RTOS `av-cam.bin` 在转发 16 字节 UIPC 报告给 Linux 前就丢弃了第 2 指——因此**单指点击与滑动完全支持**，但用户态安全插件**无法实现回放双指捏合缩放**。

### 4.4 `qemu-a7c` 离线仿真注意事项
- 启动前 `0..115s`（guest 虚拟时间）**绝不触摸 `console.sock`**，待 `VPH t >= 115000ms` 且 `/lcd.png` 出现 `NO CARD`（`20,556 B`）后立刻发按键重置 `APO1`（~185s 自动关机）；
- 禁用向 `sony_a7c.c` 套用 A6400 E0761 补丁（会致 `liro-kliro_101` 崩溃）；
- 测试完毕务必杀掉 `qemu-system-arm` 且删除 `emmc.qcow2`，确认 `QEMU_CLEAN`；
- QEMU 里 `Fn` 键物理通道（ADC ch0）未完整接线，`ViewFnMenu` 逻辑主要靠 Unicorn + 真机验证。

---

## 5. `MenuTouchFull.mod` v3.2 关键修复记录（已实机验收封板）

2026-12-02 真机第 3 轮实测暴露的 3 处问题已通过 `viewUnified2.so` / `viewUnified4.so` / `CautionConfig.so` 反汇编定位至**精确指令级根因**并合入 v3.2（`5,104 B`，`SHA-256 2737a87ff12e72cd...`）：

1. **二级居中黑框弹窗（`PAS_MenuListPopup`）在「影像尺寸 / 纵横比 / 高ISO降噪 / 白平衡」等 90% 菜单上点选不生效**：
   - **真正根因**：`CautionConfig.so` 中有 **1,500+ 个 `CmnViewSettingNode` 子类**（仅基础节点如 `文件格式` 用基类 `_ZTV18CmnViewSettingNode`），v3.1 的 `rd32(pnode, 0u) != MT_VT_SETTING_NODE` 把所有子类弹窗全部静默 `return` 拦截；且未同步写入 `[view + 0x16c]`。
   - **v3.2 修复**：改为校验 `pnode && rd32(pnode, 0u)` 并调用索尼多态虚函数封装 **`MT_POPUP_GET_COUNT`（`viewUnified2 + 0x007e2f75` → `pnode->vtable[+0x10]`）** 动态取合法项数（对全部 1,500+ 子类生效），点选时同时写入 `set_popup_row`、`menu + 0x1fc` 与 **`view + 0x16c`**，再发原生 `MT_KEY_ENTER (0x15010042)` 经 `2d9374` 内置 `vtable[+0xa0]` 校验后安全生效并关闭。
2. **「动态影像1」`文件格式` 误跳 4K、`记录设置` 偶尔串台跳出不存在的 `4K 60p`**：
   - **真正根因**：主菜单第 1 行（`y=122..171`）与弹窗第 1 行（`y=92..140`）坐标重叠且缺状态一致校验/切态防抖。
   - **v3.2 修复**：新增 `detect_touch_mode()` 在 `press` 与 `release` 强制校验 **`press_mode == cur_mode`**；新增无除法 `CLOCK_MONOTONIC`（syscall `263`）**`180ms` 切态防抖冷却**，彻底阻断微抖连触误选弹窗第 1 行与越界串台。
3. **`Fn` 功能菜单不灵敏且跳错格**：
   - **真正根因**：反汇编 `viewUnified4.so`（`0x225e68..0x2263be`）发现索尼 `ViewFnMenu` 的 `DOWN` 在第 2 行（`6..10`）执行 `slot -= 5`（会右移一列，只有 `UP` 才 `slot -= 6` 保持同列），且 `RIGHT`/`LEFT` 是 **mod 12 跨行环绕**（并非 mod 6）；v3.1 旧算式每次从第 2 行回第 1 行或跨边都会偏 1～6 格。
   - **v3.2 修复**：用 12 节点精确 **BFS** 按索尼真实 4 键状态机寻路（全图任意两格均 `<= 3` 键且零偏移），补齐 **`±14px` 四向无缝间隙探测**与 `180ms` 防抖。

---

## 6. `LookPicker.mod` v2.2.3 实现原理与实机踩坑全记录（已真机 A/B 实测全通 ✅）

`LookPicker.mod` v2.2.2（`63,012 B`）于 2026-12-04 在真机 α7C FW 2.00 纯 RAM 部署并实测打通 **全中文 UI + 6 轴硬件级实时微调 + SD 卡 `/ZVC/*.bin` 实时热导入**；随后在 v2.2.3（`62,988 B`，`SHA-256 98bbd5ca9f86ea33...`）修复了无 `/ZVC/` 目录时触发的 GitHub Issue #1 穿透裸读冲突。下面是该版本的深度机制与实际踩过的 4 个硬坑：

### 6.1 `zvc_fl4.ko` 6 轴硬件实时微调与 `slot == 0` 中性字陷阱
- **寄存器传参**：`FD_APPLY (0x7E5D)` 必须通过内联 `svc #0` 把打包字直接传给 `r1`，把槽位 `0..18` 传给 `r2`（`r1` 不是指针！）。
- **6 轴打包位图（反汇编 `zvc_fl4.ko` `zvc_unpack_adjust @ 0x90` 实证）**：
  - `[4:0]` `Contrast`（`-9..+9`，编码 `0..18`，中性 `9`）
  - `[9:5]` `Saturation`（`-9..+9`，编码 `0..18`，中性 `9`）
  - `[14:10]` `Highlight`（`-9..+9`，编码 `0..18`，中性 `9`）
  - `[19:15]` `Shadow`（`-9..+9`，编码 `0..18`，中性 `9`）
  - `[23:20]` `Fade`（`0..9`，中性 `0`）
  - `[27:24]` `Strength`（`1..10` 对应 `10%..100%`）
  - `[31:28]` 必须为 `0`
- **坑 1：`slot == 0` 仍叠加对比度/阴影/褪色！**
  - 反汇编 `zvc_fl4.ko` `publish @ 0x11c` 发现：即使 `slot == 0`（原厂 Stock 或 `原片 A/B` 对比），若 `r1` 不等于中性字，内核仍会把 `Contrast/Highlight/Shadow/Fade` 叠加到 `STOCK_GAMMA`。因此 `zvc_apply_slot()` 在 `target == 0` 时**强制传入 `ZVC_NEUTRAL_WORD = 0x0a04a529u`**（100% 还原纯原片）。
- **为什么纯 RAM 版不做「锐度（Sharpness）」微调**：
  - `zvc_fl4.ko` 硬件协议无锐度通道；原厂锐度位于 `ViewCreativeStyle`（`0x484ff4`），调整会调用 `Backup_write` 写入持久 `/setting/Backup.bin`。依据 `AGENTS.md` 红线 5，纯 RAM 模式下刻意保留与 `Backup.bin` 零交叉的 6 轴硬件微调。

### 6.2 全中文 UI 与索尼字库边界处理
- 主字体从纯英文 `0x02066005u` 切换为索尼原生 CJK+Latin 字库 **`0x02076000u`**（失败自动回退 `0x02066005u`）。
- 44 个静态控件（26 面板 + 17 标签 + 1 ticker）全放 `__smod_bss`（零动态 `malloc`）；写入 `mlv2` `FSL1` `status_text[16]` 时使用按 UTF-8 码点边界截断的 `utf8_copy_bounded()`，防止截断 3 字节汉字导致 `Mods` 页签乱码或方块。
- 去掉 `--off lp_life`（`off_off = 0`）并复位 `last_touch_state`，实现 `Mods` 页签单次点击零重建重开与首触即响。

### 6.3 实景 SD 卡 `/ZVC/` 只读热导入 —— 真实踩过的 3 个底层硬坑（核心干货！）

在开发 `src/mods/look_picker/zvc_sd.h` 过程中，我们在真机上先后遭遇了 3 个非常隐蔽的底层问题并全部逐一实证攻克：

1. **踩坑 1：32 位 Linux 3.0.27 缺 `ARM O_LARGEFILE (0x20000)` 导致大容量 SD 卡读扇区失败**
   - **现象**：用户真机 SD 卡为 28.8 GiB（`mmca10p1` `30,224,384` 块）。在 32 位 ARM Linux `3.0.27` 上以裸设备打开 `/dev/mmca1` 时若不带 `O_LARGEFILE (0x20000)`，即使使用 `_llseek(140)`，内核在超 `2 GiB` 偏移/大小检查时会直接返回 `-EOVERFLOW`；同时补齐了 `/dev/mmca`（`250:10`）兜底枚举。
   - **注意陷阱**：在 ARM EABI 32 位上 `O_LARGEFILE` 值是 **`0x20000`**（八进制 `0400000`，不是 x86 的 `0100000` = `0x8000`！`0x8000` 在 ARM 上是 `O_NOFOLLOW`！）。

2. **踩坑 2（最致命）：USB Service Mode 下 `sd_probe.elf` 能读卡，实景 Live View 下裸设备却报 `00021005`（`-EIO` / `-5`）**
   - **现象**：在 USB 服务模式独立测试 `/tmp_bt/sd_probe.elf` 时成功扫出了卡上的 `cinema_09.bin` 和 `film_12.bin`（`SCAN cnt=2`）；但拔线回到实时取景后，在 `LookPicker` `[导入]` 页却显示 **`无包 00021005`**（编码含义：`00`=`/dev/mmca1`、`02`=`zsd_parse_fs`、`1005`=`-5 = -EIO`）。
   - **根因**：USB 服务模式下部分存储状态挂起；而正常实时取景运行时，索尼 `im.elf` 内置的 **`libInfraFsys.so` + `mmc_drv`** 对 SD 主机控制器持有独占状态，外部或直接 `open("/dev/mmca1")` 读扇区会被内核块驱动拒绝为 `-EIO (-5)`！
   - **最终解决方案（Tier-2 `libInfraFsys.so` 运行时三重校验桥接）**：
     - 离线反汇编真机提取的原厂 `nflasha15:/usr/lib/libInfraFsys.so`（`427,984 B`，`FNV4096 = 0x01e02c42`，`SHA-256 cd5da9bd...`），精准锁定 6 个内部函数的偏移与 8 字节前导机器码：
       - `Fsys_GetMountDrives` `@ +0x000188a0`
       - `Fsys_Close` `@ +0x00018e54`
       - `Fsys_Read` `@ +0x00018f1c`
       - `Fsys_FindFirst` `@ +0x00019d1c`
       - `Fsys_FindNext` `@ +0x00019f08`
       - `Fsys_Open` `@ +0x0001e410`
     - `LookPicker.mod` 运行在 `im.elf` 进程内时，优先先看虚拟文件系统挂载目录（`Tier-1`），随后走 **`Tier-2 libInfraFsys.so`**：先在运行时完成「精确文件长度 `427,984 B` + 前 4 KiB `FNV32 == 0x01e02c42` + `/proc/self/maps` `r-xp` 偏移 0 基址 + 全部 6 个函数 8 字节 Thumb 指令字节序」**三重强校验**（任何一字节不符立即 fail-closed 返回 `-1..-4`），通过后以 `Fsys_GetMountDrives()` + `Fsys_FindFirst("A:/ZVC/*", 0x80, dta)` + `Fsys_FindNext` 枚举（同时内置完整的屏幕 8 位十六进制 `diag_code` 诊断输出 `0xD000000x` / `0xE1..` / `0xE2..` / `0xE3..`）。

3. **踩坑 3：索尼 `PrFILE` `Fsys_Open` 拒绝超 8.3 长文件名（报错 `0x80000041`）**
   - **现象**：虽然 `Fsys_FindFirst` 在 DTA 首指针里能枚举出完整 LFN 显示名称（例如 `cinema_09.bin` 是 9+3 字符），但把 `A:/ZVC/cinema_09.bin` 传给 `Fsys_Open(path, &handle, 1)` 时，底层 `CreatePathInfo` 严格遵守 FAT 8.3 规则返回 `0x80000041` 打开失败！
   - **最终解决方案**：从实证布局中发现 `Fsys_FindFirst` 返回的 2 KiB DTA 缓冲区在固定偏移 **`dta + 0x4a2`** 处同步填入了标准 FAT **8.3 短别名**（例如 `CINEMA~1.BIN`）。因此 `zvc_sd.h` 在枚举时同时保存 `name`（用于 UI 展示）与 `short_name`（源自 `dta + 0x4a2`），读取文件时若 `Fsys_Open(name)` 失败，**自动透明回退 `Fsys_Open(short_name)`**——已于 2026-12-04 真机实测一口气成功导入 `cinema_09.bin` 与 `film_12.bin`！
4. **踩坑 4（Issue #1 热修，v2.2.3 根治）：SD 卡无 `/ZVC/` 时 `zsd_scan_fsys() > 0` 穿透裸块设备冲突致拍照回放重启损库**
   - **现象**：v2.2.2 在 SD 卡**缺少 `/ZVC/`** 时进入 `[导入]` 页，随后退出拍照并按相册回放，100% 触发相机内核软复位重启、清空 `/tmp_bt` 并弹出「影像数据库损坏/需要修复」；不进 `[导入]` 页则完全正常。
   - **指令级取证**：逆向确认 `libInfraFsys.so` 内不存在 `Fsys_FindClose`（状态全在调用方 `0x828 B` `dta` 且 `fsysDep_LockDevice`/`UnlockDevice` 已成对）；真正根因在 `src/mods/look_picker/zvc_sd.h` `zvc_sd_scan()` 错写成 `if (zsd_scan_fsys(ctx) > 0) return ctx->pack_count;`——无 `/ZVC/` 时 `zsd_scan_fsys()` 校验成功拿到 `0xE2xxxxxx` 返回 `0`，却因此穿透进 Tier-3 循环在实时取景下裸开 `/dev/mmca1` / `/dev/mmca` + `_llseek` + `read()`，与 `im.elf`/`PrFILE`/`mmc_drv` 独占 SD 控制器冲突破坏写卡与 `AVF_INFO` 提交；此外 `look_picker.c` `MODE_TUNE` 按 `OK` 直接进 `lp_enter_packs(s)` 也容易连按误触发扫卡。
   - **v2.2.3 修复**：① `zvc_sd_scan()` 改为 `int fsys_rc = zsd_scan_fsys(ctx); if (fsys_rc >= 0) return ctx->pack_count;`，只要 `libInfraFsys.so` 解析校验通过（`E1`/`E2`/`E3`/`E4`）一律立刻返回，绝不穿透裸开 `/dev/mmca*`；② `MODE_TUNE`（`[微调]`）按 `OK` 改为 `lp_show(s, 0)`（确认并收起侧栏）。Unicorn 新增 `test_unicorn_sd_native_fsys_missing_zvc_never_opens_raw_blk` 硬断言 `/dev/mmca*` `open()` 次数为 `0`。

### 6.4 `zvc_fl4.ko` 目录热切换协议（已真机验证）
- 校验 `ZVLOOK01` 头、文件尾 `CRC32`、逐条 2,156 B 记录 `CRC32`、唯一 `look_id` 与硬件范围后，执行 4 步热切协议：
  1. `sc3(4, 0x7E5E, 0x102, 0)`（准备重装阶段）
  2. `sc3(4, 0x7E5E, 0x200u + N, 0)`（开启 `N = 1..18` 个新包暂存）
  3. 循环 `N` 次 `sc3(4, 0x7E5C, (long)pkt_i, 2048)`
  4. `sc3(4, 0x7E5E, 0x240, 0)` 校验，通过后 `sc3(4, 0x7E5E, 0x260, 0)` 原子提交（若任意步失败执行 `0x261` 回滚保留原目录）。
- **已知内核硬上限（GitHub Issue #2 反汇编实证）**：预编译 MIT [`zvc_fl4.ko`](../refs/a7c-look-picker/vendor/zvc_fl4.ko) 的 `zvc_write_hook` 在 `0x0bd4` 处检查 `hot_grid_banks` 计数器（`cmp r3, #7; bhi 0xf8c -> mvn r0, #0x1b = -28 / -ENOSPC`）：当包内含有 3D 残差网格（`grid_enabled != 0`）时，每次 `0x240` 都会 `vmalloc` 新网格缓冲并在 `0x260` 递增 `hot_grid_banks`（为防止实时取景 ISP 读到被 `vfree` 的旧缓冲，旧块刻意不释放），故**单次开机仅允许热切换 8 次不同 3D 网格包**，第 9 次必返 `-28 (-ENOSPC)`。`LookPicker.mod` 已在 `lp_hot_swap_catalog()` 跳过同 `cur_digest` 重复热切并在前端识别 `-28` 提示 `已满8次上限,需重启`；彻底解除需后续 Clean-Room 重构双缓冲（Ping-Pong 复用槽位）α7C `zvc_fl4.ko`。

---

## 7. 阶段 2.3 极简机身引导壳 `src/boot/` 实现原理与内核踩坑记录（QEMU 全通，真机待人工门禁）

> **注意**：当前纯 RAM 分发包（`release/beta-stage1-ram/`）完全不安装引导壳。本节供开发者研究 `src/boot/`（已在 `qemu-a7c` Case A/B/C/D 自动冷启动全绿验收；真机需经 `a7c_stage2_boot_shell.py` 人工双确认门禁且在 `a7c_sd_fs.h` 补齐 `SD_O_LARGEFILE` 后再做一次 QEMU 复核才可上真机）。

### 7.1 两层极简架构（`19,712 B`，`-nostdlib` 零动态依赖）
1. **`/setting/a7c_boot/a7c_preload.so`（`4,876 B`）**：由 `/etc/ld.so.preload` 挂接；仅当 `/proc/self/exe == /usr/bin/im.elf`、`uid == 0`、`/version.txt == 39119_05.2021111501`、且无 `/tmp/A7C_OFF` / `/setting/a7c_boot/disable` 时 `double-fork + setsid` 拉起守护进程（绝不阻塞宿主 `im.elf` 启动）。
2. **`/setting/a7c_boot/a7c_bootd.elf`（`14,836 B`）**：
   - 支持 **无卡自动静默跳过**（Case A）、**SD 卡根目录空文件 `A7C_OFF` 立即熔断禁用**（Case B）、**`boot.guard` 连续失败自动熔断锁死**（Case D）；
   - 通过 `a7c_sd_fs.h` 只读解析 SD 卡 `/mods/*.mod`、`/a7c_boot/{core.bin,mlv2.req,mlv2_guard,zvc_fl4.ko,zvc_ctl}` 与 `/ZVC/` 并复制到 `/tmp_bt` 完成热加载。

### 7.2 阶段 2.3 在 QEMU / Linux 3.0.27 上踩过的 3 个重大内核坑
1. **`/proc/mounts` 软链接遇 `O_NOFOLLOW` 返回 `-ELOOP`（v2.3.2 修复）**：
   - 在 Sony Linux 3.0.27 上 `/proc/mounts` 是指向 `/proc/self/mounts` 的符号链接，带 `O_NOFOLLOW` 直接打开会报错 `-40 (-ELOOP)` 导致以为 `/tmp_bt` 一直没挂载。改为直接打开 **`/proc/self/mounts`**（普通只读文件，非符号链接）。
2. **`im.elf` 启动半途提前 `ptrace` 导致阻塞死锁（v2.3.3 修复）**：
   - 新增 `wait_im_settled()` 三重稳定门禁（`Threads >= 150` 且连续 5 秒不变 + `/proc/<pid>/task/*/stat` `D` 状态线程数为 0 + `uptime` 门禁）以及 `mlv2_guard` 30 秒 `SIGKILL` 超时看门狗。
3. **Linux `3.0.27` `hwtimer2/hwtimer3` 冻结导致 CPU 2/3 上 `hrtimer_nanosleep` 永久挂起！（v2.3.4 根治）**：
   - **现象**：不用 `taskset` 手动绑核时，随机冷启动一旦被内核调度器把 `a7c_bootd.elf` 放到 CPU 2/3，进程会在第一次 `nanosleep()` 永久睡死，导致 `boot.guard` `strikes` 耗尽熔断！
   - **根因**：Sony 内核在该平台下仅 CPU 0 的时钟中断持续驱动高分辨率定时器，`CPU 2/3` 上的 `hwtimer2/3` 会冻结 `hrtimer_nanosleep`。
   - **修复**：在 `a7c_preload.c` `fork()` 出的**子进程**（绝不修改宿主 `im.elf` 的多核亲和性！）及 `a7c_bootd.c` `bootd_main()` 入口第一时间执行 ARM syscall `NR_SCHED_SETAFFINITY (241)` 强制绑定 `CPU 0`（`mask = 0x1`）。此外 `a7c_sd_fs.h` 已在后续同步补入 `SD_O_LARGEFILE (0x20000)` 以对齐真机大容量 SD 卡（34/34 单元测试已过）。
4. **WBI 暖启动休眠镜像约束（`tools/a7c_wbi_inspect.py`）**：
   - 本机实测 `nflasha5.raw` 为有效 `WBI1`（`Resume Vec = 0x00124d7c`, `nsect = 656`）。**严禁将 ZV-E10 `ud_wbi_drop.elf` 写入 α7C**；未来部署持久引导壳或调整挂钩状态，必须配合拔电池 >=30 秒冷启动刷新 WBI。

---

## 8. 许可证边界、严禁商用与防抄袭强制署名

1. **禁止商业用途 & 强制署名**：本项目原创成果、文档、工具、UI 设计及分发包均遵循根目录 [`LICENSE`](../LICENSE)（**PolyForm Noncommercial License 1.0.0**）与 [`NOTICE`](../NOTICE)，**严格禁止任何形式的商业用途**。任何研究引用、代码移植、视频图文评测或二次分发，必须在显眼位置注明来源 **[https://github.com/waisiwei17/sony-a7c-open-plugin](https://github.com/waisiwei17/sony-a7c-open-plugin)**。
2. **上游许可证严格隔离**：`ZV-E10-Custom-LUT` / `ZVE10-Plugin` 为 **GPL-3.0**，`a7c-look-picker`（UI 浮层）与 `A6400-Extra-Menu` 为 **PolyForm Noncommercial 1.0.0**，`bionz-x-research` / `zv-e10-toolkit` / `Sony-PMCA-RE` / `zvc_fl4.ko` 为 **MIT**（详见 [`docs/UPSTREAM_LICENSES.md`](UPSTREAM_LICENSES.md)）。`src/` 全部源码坚持 Clean-Room 实现，**严禁**将 GPL-3.0 与 PolyForm NC 代码直接混编为同一二进制产物。
