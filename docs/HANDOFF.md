# 项目交接文档 — Sony α7C (ILCE-7C FW 2.00) 开源插件工程

> **更新日期**：2026-12-03  
> **强制先读**：接手任何开发前，必须依次阅读根目录 [`AGENTS.md`](../AGENTS.md)（六条生死安全红线）与 [`docs/AGENT_GUIDE.md`](AGENT_GUIDE.md)（架构地图、实证细节与踩坑手册），严禁越线操作。  
> **隐私声明**：本文档严禁写入任何机身序列号或 `/setting`、`/cert` 私人数据。

---

## 一、总体进度与工作量评估

| 阶段 | 目标摘要 | 完成度 | 当前状态 |
| --- | --- | --- | --- |
| **阶段 0** | 环境、全量只读备份、二进制提取、`qemu-a7c` 离线跑通 | **100% ✅** | 0.1～0.4 全部验收通过（含 `MENU` 翻页关闭、黄金快照与 ABI 冒烟） |
| **阶段 1（MVP Beta）** | 纯 RAM `mlv2 --target a7c` + `MenuTouchFull` v3.2 + 18 档实时 LUT (`LookPicker` + `zvc_fl4.ko`) | **100% ✅** | **全部离线、QEMU 与 4 轮真机纯 RAM 验收通过（零固件写入、拔电池 30s 100% 还原原厂态）**；已打包独立分发目录 [`release/beta-stage1-ram/`](../release/beta-stage1-ram/) |
| **阶段 2（完整体）** | 7 项 LUT 实时微调 + `/ZVC/` 只读热导入（1–18 款拼包）+ 机身引导壳 & SD `/mods/` 热更新 + WBI | **0%** | 阶段 1 Beta 封板后启动 |
| **阶段 3（扩展 `.mod`）** | `SilentShutterUnlock`、11-bit LCD 校色、构图遮罩、实验性 `FocusBracket` / `60 fps` | **0%** | 尚未开始 |
| **总工程估算进度** | — | **~65%** | **阶段 0 & 阶段 1 Beta 均已真机实测收官，全程严格保持零固件/零持久分区写入** |

---

## 二、已完成的步骤与核心产出（全部零固件写入、零 Windows 重启）

### 1. 工程骨架与安全校验体系
- Git 仓库已初始化（`main`，`core.autocrlf=false`），配置了 [`.gitattributes`](../.gitattributes)（LF 约束）与 [`.gitignore`](../.gitignore)（`.lab/`、`refs/`、`.venv/`、`/build/`、`/dist/`、`*.raw`、`*.qcow2` 均已严格忽略）。
- 已锁定 [`AGENTS.md`](../AGENTS.md)、[`docs/UPSTREAM_LICENSES.md`](UPSTREAM_LICENSES.md) 与 [`docs/STAGE0_CHECKLIST.md`](STAGE0_CHECKLIST.md)。
- **7 个上游参考仓库**已完整只读克隆至 `refs/`（只读参考，严禁直接修改）：
  - `bionz-x-research` (`5fcef14f`, MIT；内含 GPL-2.0 `emulators/qemu-a7c`)
  - `a7c-look-picker` (`343c6199`, PolyForm NC 1.0.0；`vendor/zvc_fl4.ko` 与 `zvc_all_sel1.elf` 为 MIT)
  - `ZV-E10-Custom-LUT` (`a30b0180`, GPL-3.0)
  - `zv-e10-toolkit` (`c7dc46e6`, MIT)
  - `ZVE10-Plugin` (`b5ebe44b`, GPL-3.0)
  - `A6400-Extra-Menu` (`542bac01`, PolyForm NC 1.0.0)
  - `Sony-PMCA-RE` (`a82f5baa`, MIT)
- 已完成零依赖 ELF/ABI 安全检查器 [`tools/verify_elf_abi.py`](../tools/verify_elf_abi.py)（`--selftest` 6/6 + `libc-2.11.2.so` 全过）与 α7C 2.00 唯一准绳布局校验器 [`tools/a7c_fw200_layout.py`](../tools/a7c_fw200_layout.py) 与单元测试 [`tests/test_a7c_stage0.py`](../tests/test_a7c_stage0.py)（9/9 PASS）。

### 2. 真机只读体检、全量双遍备份与离线提取（阶段 0.2～0.3 ✅ 已完成）
- **Windows Python 隔离环境**：`<repo>/.venv/Scripts/python.exe`（已装 `pyelftools`、`unicorn`、`capstone`、`pillow`、`pyusb`、`libusb-package`、`pycryptodomex`）。
- **Zadig 驱动**：`.lab/tools/zadig-2.9.exe`，已为 `054C:0D29`（Mass Storage）和 `054C:0336`（Service Mode）绑定 `libusb-win32`。
- **真机实测基线**（审计收据保留于本地 `.lab/logs/`，已忽略不入库）：
  - 固件：纯原厂 FW `2.00`（`/version.txt == 39119_05.2021111501`）
  - 内核：`3.0.27_nl-rt106+`，4 × ARMv7 Cortex-A5 (`CPU part 0xc05`)，无 `/etc/ld.so.preload`、无 `/setting/zvc`
  - **关键分区实测**：`/tmp_bt` 仅为 **`1024 KiB`（1 MiB）RAM tmpfs**；`/tmp` 与 `/etc` 共用持久分区 `nflasha10`（非内存盘）！
  - **机内 BusyBox 限制**：缺少 `printf`、`head`、`tail`、`sha256sum` 等，传输/脚本写法需避开（参考 `moddev.py`）。
- **全量双遍只读备份**（`.lab/dumps/a7c-fw200-stock/`，均已设为只读）：
  - `nflashaB0.raw` (4 MiB，双遍完全一致)、`nflashaB1.raw` (4 MiB，双遍完全一致)、`nflasha5.raw` (60 MiB，`wbi_status=valid`，双遍完全一致)、`nflasha.raw` (1,864 MiB，所有只读系统分区一致，仅 `/setting` 认证时间戳差异)。
- **离线二进制提取**：13 份核心文件已提取到 `.lab/bins/`（`viewUnified2.so`、`libObj.so`、`libtestcmd.so`、`im.elf`、`libc-2.11.2.so`、`Backup.bin`、`av-cam.bin`、`vmlinux.bin`、`initrd.img` 等），QEMU 启动输入已生成至 `.lab/qemu/extracted/`，四核心文件 SHA-256 与 [`tools/a7c_fw200_layout.py`](../tools/a7c_fw200_layout.py) 100% 匹配。

### 3. WSL2 工具链、`qemu-a7c` 离线闭环与黄金快照（阶段 0.4 ✅ 已完成）
- **免重启 WSL2 环境**：已安装官方 MSI，Ubuntu 24.04.5 发行版 **`A7C-Ubuntu-24.04`** 导入在本地 `<repo>/.lab/wsl/ubuntu2404`。
  > ⚠️ **磁盘提醒**：大体积镜像与编译缓存统一保留在本地 `.lab/`（已 `.gitignore` 忽略），避免占用系统盘空间。
- **WSL2 内交叉编译链**：已安装 `gcc-arm-linux-gnueabi` (`13.3.0`)、`binutils-arm-linux-gnueabi`、`gdb-multiarch`、`ninja-build` 等。
- **`qemu-a7c` 模拟器**：位于 WSL `/root/a7c-emulator`（`qemu/build/qemu-system-arm` v10.1.0 + `sony-a7c` 补丁），已部署 `.lab/qemu/extracted/` 输入镜像。
- **阶段 0.4 验收结果（[`docs/STAGE0_CHECKLIST.md`](STAGE0_CHECKLIST.md) 已 100% 勾选）**：
  - 使用 `--card none --no-loader --port 18642 --env A7C_FRESH=1 --env A7C_VPH_DEBUG=1 --env A7C_KEY_MS=250` 在无扰启动至 `t >= 115s` 后，实测通过 `key tap 2` 恢复拨盘为 `P`、弹出 `MENU`（`.lab/qemu/stage0_menu.png`）、翻页至 `设置6`（`.lab/qemu/stage0_menu_tab2.png`）并安全关闭回 `P` 取景界面（`.lab/qemu/stage0_nocard_after_menu.png`）。
  - 已保存 HMP 快照 `stage0_settled` 并备份至 `.lab/qemu/emmc_stage0_settled.qcow2`。
  - ABI 冒烟实测抓出上游 `bionz-x-research` `build_wsl.sh` 未传 `-mfpu=vfpv3-d16` 导致 `core.o` 带上 NEON/VFPv3-D32 属性的缺陷，`refs/a7c-look-picker/vendor/zvc_fl4.ko`（`--mode kmod`）与 `mlv2_guard_arm`（`--mode exec`）均通过 [`tools/verify_elf_abi.py`](../tools/verify_elf_abi.py)。

### 4. 阶段 1.1 自有 `mlv2` 底座移植、离线回归与 `qemu-a7c` 实景挂出第 7 页签（✅ 已完成）
- **独立 MIT 实现（[`src/mlv2/`](../src/mlv2/)）**：保留完整 [`NOTICE`](../src/mlv2/NOTICE) 与 MIT 版权声明，修复了 3 个实机/仿真关键问题：
  1. [`src/mlv2/mlv2.h`](../src/mlv2/mlv2.h)：依据 [`tools/a7c_fw200_layout.py`](../tools/a7c_fw200_layout.py) 将 `SET_TEXT`（`0x181c44` → **`0x181c84u`**）与 `SET_MODE`（`0x188b3c` → **`0x188b7cu`**）各修正 `+0x40`。
  2. [`src/mlv2/core.c`](../src/mlv2/core.c)：将 `REF_OP_NEW` 从偶数地址 `libObj.so + 0x001084d0u` 修正为 Thumb PLT veneer 入口 **`+ 0x001084d1u`**（原地址首指令为 `bx pc; nop`，缺 bit 0 会在 `Unicorn`/实机下误入 ARM 模式）。
  3. [`src/mlv2/build_a7c.sh`](../src/mlv2/build_a7c.sh)：全局强制 `-mcpu=cortex-a5 -mfpu=vfpv3-d16 -mfloat-abi=softfp`，并额外构建动态链接 `.lab/bins/libc-2.11.2.so` 的 **13,412 B** `mlv2_guard_compact.elf`（相较静态 607 KiB `mlv2_guard_arm`，`core.bin` 10,736 B + `mlv2.req` 1,216 B + `mlv2_guard` 13,412 B + `ActionTest.mod` 140 B 全套仅占 `/tmp_bt` **~25 KiB**，远低于真机 1024 KiB 上限）。
  4. [`src/mlv2/mlv2_sys.h`](../src/mlv2/mlv2_sys.h)：`ml_flush_all()` 在检测到 `/tmp_bt/mlv2/qemu-flush-cpu01` 标记文件（仅由 QEMU 测试脚本 `.lab/qemu/wsl_install_mlv2.py` 创建）时仅在 `CPU0..1` 执行 `cacheflush`（避开原版 `qemu-a7c` 中 CPU2/CPU3 上未建模的 `liro-kliro_66`/`101` 高优先级 RT 空转饥饿）；真机无此标记，保持完整 4 核 `CPU0..3` 刷新。
- **离线 ABI 与 Unicorn 回归（[`tests/test_mlv2_a7c.py`](../tests/test_mlv2_a7c.py)）**：`.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v` 全部 **13/13 PASS**（覆盖布局一致性锁、ABI 门禁、参考基址与重定位基址下的 `shim.elf`/`core.bin`/`TestMod.mod`/`ActionTest.mod`/`SubmenuTest.mod` 真实 ARMv7 Thumb 执行与 `_Znwj` `CPSR.T=1` 校验）。
- **`qemu-a7c` 实景挂出第 7 页签验证通过**：
  - `mlv2_guard_compact.elf install` cleanly 冻结并恢复 185 个 `im.elf` 线程（`MLV2_RESULT=0 changed=1`，`INSTALLED shim=05a4e800..05a4ec48 hooks=05a4eb3d,05a4eb8d,05a4eb9d`）。
  - 打开菜单后 `.lab/qemu/stage1_menu_open.png` 成功渲染全部 7 个顶部页签；切换至第 7 页签 `.lab/qemu/stage1_mlv2_mods_tab.png` 清晰显示 **`Mods` (`1/1`)** 与 **`USB Streaming Test`**；`/tmp_bt/mods/mod_loader.log` 记录 `core_init 00000004`、`core_view_bias fe1d4000`、`tab_icon_tab6 002ea000`、`core_load 2658d27a`、`mod_on 040a1000`、`action_close 040a1000`；随后按 `M` 键干净退出回 `P` 取景界面（`.lab/qemu/stage1_after_menu_close.png`，`im.elf` PID `158` 全程存活）。

### 5. 阶段 1.2 `MenuTouchFull.mod` v3（原生菜单全触屏 + 二级小弹窗 + `Fn` 功能菜单触控）
- **独立 MIT 实现（[`src/mods/menu_touch_full/`](../src/mods/menu_touch_full/)）**：包含 [`NOTICE`](../src/mods/menu_touch_full/NOTICE)、[`reference_layout_ilce7c.txt`](../src/mods/menu_touch_full/reference_layout_ilce7c.txt)、[`menu_touch_full.c`](../src/mods/menu_touch_full/menu_touch_full.c)、[`menu_touch_full_trampoline.S`](../src/mods/menu_touch_full/menu_touch_full_trampoline.S) 与 [`build_a7c.sh`](../src/mods/menu_touch_full/build_a7c.sh)。
- **v3 真机实测反馈全量升级（2026-12-02）**：
  1. **修复 α7C 键码错位（根治“点不进文件格式/影像质量等二级小菜单”）**：将原沿用 A6400 的 `0x15010052`（在 α7C 为 `UP`）/ `0x15010102` 全部修正为 α7C 实证键码：`ENTER = 0x15010042`、`UP = 0x15010052`、`DOWN = 0x15010062`、`RIGHT = 0x15010072`、`LEFT = 0x15010082`、`WHEEL_CW = 0x15010092`、`WHEEL_CCW = 0x150100a2`、`MENU = 0x150100f2`。
  2. **修复顶部页签图标不同步（根治“菜单切过去但上方图标高亮没过去”）**：逆向 `viewUnified2.so` 锁定 `MT_MENU_REFRESH_TABS = 0x007fa971`（刷新全部顶部页签框 `0x0b9c`、图标 `0x1a7c`、标题、页码与页点），页签/翻页走 `sync_refresh_full` 并清除 `menu + 0x1d8`；同行切换走 `sync_refresh_rows` 降延迟。
  3. **一步到位低延迟单击 + 无缝宽热区（含二级弹窗全行直选收口 v3.1）**：主菜单任意行**单击即选中并立即进入**（零二次点击延迟）；顶部 7 页签（`y < 74`）与 6 行列表（`y = 122..418`）补齐无缝宽矩形热区，横向翻页阈值降至 `36px`，右下角 `MENU ↩` 支持一键关闭菜单；二级弹窗 `PAS_MenuListPopup`（`popup = menu + 0xfb20`）基于实机截图 `mtf3_02_popup.png` 实测几何补齐**全宽整行热区（`x=74..566`, `y=92+r*48`）**，点选后先同步 `set_popup_row` 与 `menu + 0x1fc` 再发原生 α7C `MT_KEY_ENTER (0x15010042)` 完整走索尼状态机确认、刷新主菜单值并关闭弹窗（修复此前单调 `0x2d8fc4` 未完成状态机切换的问题），同时支持弹窗内右下角 `MENU ↩`（`x=488..574, y=404..458`）与外侧空白取消、`26px` 多步滑动滚动。
  4. **新增 `Fn` 功能菜单全触控（零 `viewUnified4.so` 启动依赖）**：通过 `CmnForUseMultipleViewStatus::getFnMenuExistenceStatus`（`vu2 + 0x004a15d1`）+ `pViewManager` + `ViewBase::getWidget`（`libObj + 0x0040c705`）+ `Check_PAS_MenuSelectBeltFn`（`vu2 + 0x00831f61`）+ `Check_PAS_BtnFnMenu`（`vu2 + 0x00820c01`）定位活体 `ViewFnMenu` 与 12 个实证 `PAS_BtnFnMenu` ID（含 `--no-reloc 0x17a2a545` 防撞 `CautionConfig.so` 基址），支持点击 12 格最短环绕直达、再点进入详情页、底部选择条滑动/点击步进（`0x15010092/a2`）与中间确认、点顶部取景区退出。
- **构建、ABI 与 Unicorn 回归（[`tests/test_mtf_a7c.py`](../tests/test_mtf_a7c.py)）**：`MenuTouchFull.mod` v3.1（`4,392 B`，`SHA-256 8ca3b79a8ffe68dd...`，`code_bytes=3976`，`hooks=2`，`40` 条 `RLC1` 重定位字，零 `__aeabi_*`）；`mtf.o`/`mtf_tramp.o` 通过严格默认 `GLIBC <= 2.4` `verify_elf_abi.py`；全套 unittest **24/24 PASS**（覆盖参考基址与三库非零 ASLR 偏移下的顶栏图标同步、一步到位单击进入、二级弹窗整行宽热区 + 原生 `0x15010042` 确认/取消及 `Fn` 12 格与选择条全路径）。

### 6. 阶段 1.3 已完成并全绿验收：`zvc_fl4.ko` 封装 + `zvc_ctl.elf` + 新版 Live-View Glass Rail `LookPicker.mod`（离线 & QEMU 100% 全通）
- **独立 MIT 实现（[`src/mods/look_picker/`](../src/mods/look_picker/)）**：含 [`NOTICE`](../src/mods/look_picker/NOTICE)、[`gen_looks_header.py`](../src/mods/look_picker/gen_looks_header.py)、[`zvc_looks_data.h`](../src/mods/look_picker/zvc_looks_data.h)（自 MIT `refs/a7c-look-picker/vendor/zvc_all_sel1.elf` 提取 18 × 2048 B LUT 包，零 `PolyForm NC`/`GPL-3.0` 混用）、[`reference_layout_ilce7c.txt`](../src/mods/look_picker/reference_layout_ilce7c.txt)、[`zvc_ctl.c`](../src/mods/look_picker/zvc_ctl.c)、[`look_picker.c`](../src/mods/look_picker/look_picker.c)、[`look_picker_trampoline.S`](../src/mods/look_picker/look_picker_trampoline.S) 与 [`build_a7c.sh`](../src/mods/look_picker/build_a7c.sh)。
- **`zvc_fl4.ko`（MIT，`14,252 B`，SHA-256 `cc8bc5de7c0db6a613d11c8b2556f6ad621f3a865814607bc5153db853649963`）3 步目录协议实证**：
  1. `FD_CATALOG (0x7E5E)`：`sc3(4, 0x7E5E, 0, 18)` 开启暂存；
  2. `FD_LOAD (0x7E5C)`：18 次 `sc3(4, 0x7E5C, (long)pkt_i, 2048)` 写入 LUT 包；
  3. `FD_CATALOG (0x7E5E)`：`sc3(4, 0x7E5E, 0x5c6715ffu, 0x100)` 提交目录后即可通过 `FD_APPLY (0x7E5D)` 切换 `slot 0..18` 与强度 `strength10 = 1..10`（10%..100%，打包于 `r1` 的低 4 位）。说明：`FD_APPLY(0)` 即使无目录也返回 `0`，探测目录是否已装载须测试 `slot=1`；另有原版 `zvc_all_sel1.elf` 含 RWX `PT_LOAD` 不满足 ABI 门禁，已以无 RWX 的 clean-room `zvc_ctl.elf`（`39,468 B`）取代。
- **前端深度重构 — 「Live-View Glass Rail」悬浮玻璃侧栏（`LookPicker.mod`，`48,048 B`，`SHA-256 bad64701...`）**：
  - **视觉与排版升级**：左侧 62%（`0..395 × 0..480`）完全无遮挡实景取景 + 左上角紧凑玻璃胶囊（`ZV | Standard ST 100%` / `FILM | Velvia 70%` / `GR | GR Positive 90%` / `ORIG | A/B Compare` / `STOCK | Off`）；右侧半透明玻璃侧栏（`x=396..628, y=14..466`）含动态分组主题色（`ZV` 索尼橙、`FILM` 富士翠绿、`GR` 理光钴蓝、`Stock` 银灰）、3 个分组快跳页签、5 行滚动视窗（19 档：`00 Stock (Off)` + `01..18`）、10 格实时强度滑条（`10%..100%`）、`A/B` 瞬时原片对比键与 `Done` 键。
  - **原生 Sony 字体与 GPU 能力**：启用 `libObj.so` 实证比例英文字体 `0x02066005`（失败自动回退 `0x02076000`）、`Widget::setFilterColor`（`0x006191d5`）GPU 原生文字着色、`Widget::setLocalScale`（`0x006191f1`）字号层级、`GEN_Label::setVerticalAlign`（`0x003e87f3`）垂直居中、`GEN_Panel::setEdgeSize`（`0x0043641f`）& `setEdgeColorDirect`（`0x00435efb`）原生 1px/2px 描边、`Layer::setClear(1)` 透明底清屏防重影；42 个静态控件（25 面板 + 16 标签 + 1 ticker）全部放在 32 KiB 静态 BSS，零动态 `malloc`，字对齐 32-bit `lp_memset`/`lp_memcpy` + 脏标记事件驱动重绘。
  - **交互与关键稳定性修复（含测试回归发现的 2 项修复）**：
    1. **`mlv2` `core.c` 重大修复**：将 `#ifdef MLV2_TARGET_A7C` 下 `KEY_MENU_EVENT` 由 A6400 的 `0x15010102u` 修正为 α7C FW 2.00 实证 MENU 键码 **`0x150100f2u`**（`core.bin` `10,736 B`，`SHA-256 b03e908b...`），从 `Mods` 点击 `Look Picker` 时自动干净关闭索尼菜单、直接透出实时取景画面（已于 `.lab/qemu/test_03_lp_open.png` / `.lab/qemu/test_05_lp_velvia70.png` 视觉验证）。
    2. **线程安全输入队列（修复高频按键 `SIGABRT`）**：实证 `EventManager::push` 运行在 Input 线程，而 `ux::wgtsys` 控件严格绑定 Appframework UI 线程。新版 `lp_event_push_hook` 仅写 `volatile` 队列字段，绝不触碰 `ux::wgtsys`；全部控件绘制与 `zvc_apply_slot` 统一在 UI 线程 `lp_tick()` 内合并消费，经 `qemu-a7c` 连续 `13×down + 3×left` 压测验证**零 `Exception>` / 零 `SIGABRT`**（`im.elf` PID `158` 全程稳定）。
    3. **单次点击快速重开 + `Mods` 菜单实时状态显示（修复 T4.4）**：`build_a7c.sh` 去掉 `--off lp_life`（`off_off = 0`），并在 `__smod_bss` 起始写入 `mlv2` `FSL1`（`0x46534c31u`）实时状态标签（在原生 `Mods` 菜单直接显示 **`Look Picker   Velvia 70%`**）；从 `Mods` 二次点击 `Look Picker` 仅需**一次 `ret`** 即复用已有 42 个控件直接重开并完整记忆 `sel` 与 `strength10`（零图层重建抖动），同步修复重开时 `last_touch_state` 复位确保首触即响应。
    4. **`mlv2_guard_compact.elf` 严格 `GLIBC <= 2.4` 修复（修复 T1）**：`src/mlv2/mlv2_guard.c` 用无 `sscanf` 的 `strtoul` `parse_maps_line()` 替代两处 `sscanf`，彻底消除 `__isoc99_sscanf@GLIBC_2.7`，现不带任何参数默认通过 `verify_elf_abi.py --mode exec` 严格 `<= 2.4` 门禁（`13,412 B`，`SHA-256 f31dd44b...`）。
    5. **直觉交互**：`UP`/`DOWN` 滚动即实时生效（Live Preview on Scroll），`LEFT`/`RIGHT` 实时调强度（`Stock` 下按 `RIGHT` 唤醒上次记忆滤镜），`OK`/`MENU`/`Done`/轻触左侧实景区即时收起并保留当前滤镜（若处于 `A/B` 对比态自动还原所选滤镜）。
  - **α7C 2.00 实测 `EventManager::push` 物理键事件码**（较 A6400 整体偏移 `-0x10`）：`CENTER/OK = 0x15010042/41`、`UP = 0x15010052/51`、`DOWN = 0x15010062/61`、`RIGHT = 0x15010072/71`、`LEFT = 0x15010082/81`、`MENU = 0x150100f2/f1`；`InfraInput::GetEventStatus` 在键未注册时返回 `0x7ffffffe`，仅认 `0..5`。
- **离线 ABI 与 Unicorn 回归（[`tests/test_look_picker_a7c.py`](../tests/test_look_picker_a7c.py)）**：8 个全部构建产物（含 `mlv2_guard_compact.elf`）均已通过默认严格 `GLIBC <= 2.4` `verify_elf_abi.py` 门禁；全套 unittest **20/20 PASS**（含跨线程 UI 亲和性断言、`FSL1` 菜单实时状态标签、1-click 零图层重建快速重开及 `last_touch_state` 首触响应断言）。
- **`/tmp_bt` 体积控制与真机纯 RAM 迭代结论**：
  - 阶段 1 全套真机运行产物（`mlv2_guard_compact.elf` `13,412 B` + `core.bin` `10,736 B` + `mlv2.req` `1,216 B` + `MenuTouchFull.mod` v3.2 `5,104 B` + `LookPicker.mod` `48,048 B` + `zvc_fl4.ko` `14,252 B` + `zvc_ctl.elf` `39,468 B`）总计 **`132,236 B`（约 `129.1 KiB`）**，仅占 `/tmp_bt` `1 MiB` 上限约 `12.6%`。
  - **2026-12-03 `MenuTouchFull.mod` v3.2（`5,104 B`, `SHA-256 2737a87ff12e72cd...`）已通过测试 Agent Q0–Q3 回归与真机纯 RAM 终验（阶段 1 Beta 100% 封板 ✅）**：
    - 真机 4 轮纯 RAM 部署均 `exit 0` 零崩溃（`im.elf` PID `162` 193~194 线程全量冻结/恢复，`MLV2_RESULT=0 changed=1`，拔电池 30s 100% 还原原厂态；本地审计日志保留于 `.lab/logs/` 不入库）；
    - 实机最终确认：子类居中弹窗（`影像尺寸`/`纵横比`/`高ISO降噪`等）整行直选生效、`动态影像1` 无误跳/无串台、`Fn` 12 宫格精准流畅、`Look Picker` 18 档 LUT 玻璃侧栏正常。
    - 独立 Beta 测试分发包已整理至 [`release/beta-stage1-ram/`](../release/beta-stage1-ram/)，配套面向普通 AI Agent 的零全仓克隆部署手册 [`DEPLOY_FOR_AGENT.md`](../DEPLOY_FOR_AGENT.md)。

---

## 三、已确认的技术约束（接手必看，详情见 `docs/AGENT_GUIDE.md`）

1. **`qemu-a7c` 操作注意事项**：
   - 无扰启动：系统启动前 `0..115s`（guest 虚拟时间）**严禁触摸 `console.sock`**，待 `panel-qemu.log` 显示 `VPH t >= 115000ms` 且 `GET /lcd.png` 返回 `NO CARD`（`20,556 B`）后再通过串口操作；同时原厂 `Backup.bin` 会在闲置 ~185s 触发 `OFF_BY_APO1`，建议在 `t=115..145s` 开始注入并保持按键心跳。
   - QEMU 按键与传输注意：启动后 `cxd90014_adc` 会覆盖拨盘，若画面未出现左上角 `P` 图标或 `m` 无响应，先用 `down`/`up`（0.8~1.5s 保持）发 `ret` + `2` 激活状态后再按 `m`；通过串口推送大文件时建议 `ModDev(..., raw=False)` 走 `printf` 路径避免 QEMU UART 下 `dd` 偶发丢字节卡死。
   - **禁止向 WSL `sony_a7c.c` 套用 A6400 E0761（`0xF3040100` 写 0 清 `0xF3040110`）**：实测该补丁会让 `liro-kliro_101` 在 67.97s 因未建模模块空指针解引用触发 Exception Monitor，改用 `qemu-flush-cpu01` 标记隔离更安全且保持 `qemu-a7c` 原版稳定。
2. **已核实 α7C FW 2.00 关键物理键码（与 A6400 整体偏移 `-0x10`）**：
   - `ENTER = 0x15010042`、`UP = 0x15010052`、`DOWN = 0x15010062`、`RIGHT = 0x15010072`、`LEFT = 0x15010082`、`WHEEL_CW = 0x15010092`、`WHEEL_CCW = 0x150100a2`、`MENU = 0x150100f2`（切勿再用 A6400 的 `0x15010102`）。
3. **【许可证隔离红线】**：
   - `ZV-E10-Custom-LUT` / `ZVE10-Plugin` 为 **GPL-3.0**；`a7c-look-picker`（UI 浮层）与 `A6400-Extra-Menu` 为 **PolyForm Noncommercial 1.0.0**。二者**严禁**静态/动态链接进同一二进制产物，本仓库 `src/` 一律坚持独立 **MIT Clean-Room** 实现。
   - `a7c-look-picker/vendor/zvc_fl4.ko` 与 `zvc_all_sel1.elf` 为 **MIT**（见 `a7c-look-picker/NOTICE`），可安全封装调用。

---

## 四、下一步执行计划（新对话接手起点）

1. ~~**阶段 1.1～1.3 — `mlv2` + `MenuTouchFull` + `LookPicker`+`zvc_fl4.ko` 离线与真机三轮跑通**~~：✅ 核心链路全部实机打通。
2. **阶段 1.4 最终微调 — `MenuTouchFull.mod` v3.2（与用户确认优先级后执行）**：
   - 已反汇编实证、待修复的 3 处精准靶点（详见 [`docs/AGENT_GUIDE.md`](AGENT_GUIDE.md#5-当前已知待修项menutouchfullmod-v31--v32-精准靶点)）：
     1. 居中弹窗 `PAS_MenuListPopup` 补齐 `[view + 0x16c]` + `pnode`/原厂 `setPopupNext`/`setPopupPrev` 合法步进，解决 `影像尺寸`/`纵横比`/`高ISO降噪` 等同款弹窗点选不生效；
     2. 增加 `press/release` 同界面态校验 + `~150ms` 切态防抖冷却，且严禁绕过原厂灰显过滤硬写 `menu + 0x1fc`，彻底根治 `动态影像1` 误跳 4K 及跨项串台出本机不支持的 `4K 60p`；
     3. `Fn` 12 宫格补齐无缝宽热区，并反汇编 `viewUnified4.so` 用直设焦点/刷新替代“连发 4 个方向键”，根治不灵敏与跳格。
3. **阶段 2（完整体）**：
   - **2.1**：`LookPicker.mod` 补齐 7 项实时调参（`zvc_pack_adjust`）；
   - **2.2**：SD 卡 `/ZVC/` 只读热导入（FAT32 + 只读 exFAT，单包支持 **1–18 款 LUT 同时装入**、SD 卡可放多个主题包热切换 + PC 端 `.cube`/配方打包脚本）；
   - **2.3**：极简机身引导壳 + SD 卡 `/mods/` 热更新（无卡跳过、`A7C_OFF` 空文件熔断、`boot.guard` 连续失败保护 + `nflasha5` WBI 暖启动处理与拔电池冷启动验收）。
