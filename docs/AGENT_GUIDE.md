# AGENT_GUIDE.md — Sony α7C (ILCE-7C FW 2.00) 项目 Agent 速读架构与踩坑手册

> **用途**：本文件面向新对话中的开发 Agent 与测试 Agent，配合根目录 [`AGENTS.md`](../AGENTS.md)（生死安全红线）和 [`docs/HANDOFF.md`](HANDOFF.md)（实时进度快照）使用。读完这三份文件即可在 1 分钟内掌握全仓结构、工具链、真机实证机制、历史踩坑与下一步切入点。
> **阅读顺序**：`AGENTS.md`（最高约束） → `docs/AGENT_GUIDE.md`（本文件：架构/地图/实证） → `docs/HANDOFF.md`（最新进度与待办）。
> **隐私红线**：严禁在本文件或任何入库文件中记录机身序列号、`/setting` 或 `/cert` 私人数据。

---

## 1. 一句话项目全景

本项目在 **Sony α7C 一代（`ILCE-7C`，锁死 FW `2.00` = `39119_05.2021111501`）** 上，以 **独立 MIT Clean-Room 实现**构建一套安全、可热加载、可一键熔断回退的机内插件体系：

- **底层底座（`src/mlv2/`）**：基于 SMOD v2 规范的纯 RAM 注入加载器，在索尼原厂主菜单中无侵入挂出第 7 页签 **`Mods`**。
- **模块 1（`src/mods/menu_touch_full/`）**：原生菜单 + 二级弹窗 + `Fn` 功能菜单全触屏交互（`MenuTouchFull.mod`）。
- **模块 2（`src/mods/look_picker/`）**：封装 MIT `zvc_fl4.ko` 实时色彩管线的悬浮玻璃侧栏 **`LookPicker.mod`**（「Live-View Glass Rail」）+ 无 RWX 的 `zvc_ctl.elf`，实现 18 档实时机内 LUT + 10 级强度 + `A/B` 原片对比。
- **严格分工工作流**：
  - **开发 Agent**：负责逆向分析、代码实现、编译、单元测试、真机纯 RAM 部署（需用户人工确认门禁）；
  - **独立测试 Agent**：用户会把离线/QEMU 回归交给另一个测试 Agent 执行；需要测试时，开发 Agent 应整理**可直接复制粘贴的测试说明书**（含产物路径、精确字节数、SHA-256 前 16 位、ABI/unittest 命令、`qemu-a7c` 关键验收步骤与清理要求）。

---

## 2. 仓库目录地图（什么东西在哪里）

| 路径 | 角色与说明 | 许可证 / Git 状态 |
| --- | --- | --- |
| [`AGENTS.md`](../AGENTS.md) | **最高约束**：目标基线、四阶段边界、六条生死安全红线 | MIT / 入库 |
| [`docs/AGENT_GUIDE.md`](AGENT_GUIDE.md) | **本文件**：面向 Agent 的架构地图、实证细节与踩坑大全 | MIT / 入库 |
| [`docs/HANDOFF.md`](HANDOFF.md) | 实时进度、最新产物 SHA-256 清单、已验收记录与下一步计划 | MIT / 入库 |
| [`docs/UPSTREAM_LICENSES.md`](UPSTREAM_LICENSES.md) | 7 个上游仓库许可证隔离矩阵（严禁混编 PolyForm NC / GPL-3.0） | MIT / 入库 |
| [`docs/STAGE0_CHECKLIST.md`](STAGE0_CHECKLIST.md) | 阶段 0 全勾选验收记录 | MIT / 入库 |
| [`src/mlv2/`](../src/mlv2/) | SMOD v2 加载器：`mlv2_guard.c`、`shim.c`、`core.c`、`mlv2.h`、`mlv2_sys.h`、`pack_smod.py`、`build_a7c.sh` | **独立 MIT** / 入库 |
| [`src/mods/menu_touch_full/`](../src/mods/menu_touch_full/) | `MenuTouchFull.mod` 源码、trampoline、参考布局与构建脚本 | **独立 MIT** / 入库 |
| [`src/mods/look_picker/`](../src/mods/look_picker/) | `LookPicker.mod`、`zvc_ctl.c`、`gen_looks_header.py`、`zvc_looks_data.h` | **独立 MIT** / 入库 |
| [`tools/a7c_fw200_layout.py`](../tools/a7c_fw200_layout.py) | **唯一地址与哈希准绳**：锁死 4 核心二进制 SHA-256 与所有已验证偏移 | MIT / 入库 |
| [`tools/verify_elf_abi.py`](../tools/verify_elf_abi.py) | 零依赖 ELF/ABI 门禁（Cortex-A5 `softfp`、禁 NEON、默认 `GLIBC <= 2.4`、禁 RWX、`.ko` 禁 Thumb MOVW/MOVT） | MIT / 入库 |
| [`tools/a7c_stage1_ram_deploy.py`](../tools/a7c_stage1_ram_deploy.py) | 阶段 1.4 **Fail-Closed 纯 RAM 真机部署器**（锁死 7 文件全 SHA-256、双遍版本锁、仅写 `/tmp_bt`） | MIT / 入库 |
| [`tests/`](../tests/) | 全套离线 + Unicorn ARMv7 仿真单元测试（当前 24 项全绿） | MIT / 入库 |
| `refs/` | 7 个上游只读参考仓（`bionz-x-research`、`a7c-look-picker`、`ZV-E10-Custom-LUT` 等）；其中 `refs/a7c-look-picker/vendor/zvc_fl4.ko` 为 **MIT** | `.gitignore` 忽略 |
| `.lab/` | 真机备份、提取的二进制（`.lab/bins/`）、构建产物（`.lab/builds/`）、QEMU 截图与脚本（`.lab/qemu/`）、真机部署审计日志（`.lab/logs/`）、WSL 虚拟盘（`.lab/wsl/`） | `.gitignore` 忽略 |
| `.venv/` | Windows Python 隔离环境（含 `pyelftools`/`unicorn`/`capstone`/`pillow`/`pyusb`） | `.gitignore` 忽略 |

---

## 3. 核心架构与数据流

```mermaid
flowchart LR
  Host["宿主机 tools/a7c_stage1_ram_deploy.py<br/>(单线程 USB Service Mode)"]
  TmpBT["相机内存盘 /tmp_bt (1 MiB tmpfs)<br/>总计 128.4 KiB (12.5%)"]
  Kmod["zvc_fl4.ko + zvc_ctl<br/>(18档 LUT 目录 + FD_APPLY 0x7E5D)"]
  Guard["mlv2_guard_compact.elf<br/>(ptrace 冻结 im.elf 194 线程 -> 打入 shim)"]
  Core["mlv2/core.bin (SMOD v2 运行时)<br/>挂载第 7 页签 Mods + RLC1 ASLR 重定位"]
  MTF["MenuTouchFull.mod<br/>hook WidgetSystem press/release"]
  LP["LookPicker.mod<br/>hook EventManager::push + ux::wgtsys 玻璃侧栏"]

  Host -->|写入+读回校验| TmpBT
  TmpBT --> Kmod
  TmpBT --> Guard --> Core
  Core --> MTF
  Core --> LP
  LP -->|内联 svc #0 FD_APPLY| Kmod
```

### 3.1 宿主机与 WSL2 工具链速查

- **Windows Python**：`.\.venv\Scripts\python.exe -B ...`
- **WSL2 发行版**：`A7C-Ubuntu-24.04`（建议将虚拟盘导入到 `<repo>/.lab/wsl/ubuntu2404`；**严禁往系统盘 `C:` 写大体积镜像**）
- **交叉编译器**：WSL 内 `arm-linux-gnueabi-gcc` (`13.3.0`)，必带 `-mcpu=cortex-a5 -mfpu=vfpv3-d16 -mfloat-abi=softfp`
- **`qemu-a7c` 模拟器**：位于 WSL `/root/a7c-emulator`（`-M sony-a7c`，输入镜像在 `.lab/qemu/extracted/`）
- **常用构建与验收命令**：
  ```powershell
  # 1. 编译三件套（在 WSL 下进入仓库根目录执行）
  wsl bash -lc "cd <wsl-repo-path> && bash src/mlv2/build_a7c.sh && bash src/mods/menu_touch_full/build_a7c.sh && bash src/mods/look_picker/build_a7c.sh"

  # 2. 运行全套离线 + Unicorn 单元测试（24 项）
  .\.venv\Scripts\python.exe -B -m unittest discover -s tests -v

  # 3. 严格默认 GLIBC <= 2.4 ABI 门禁（任一产物必须全绿）
  .\.venv\Scripts\python.exe -B tools/verify_elf_abi.py --mode exec .lab/builds/mlv2-a7c/mlv2_guard_compact.elf
  .\.venv\Scripts\python.exe -B tools/verify_elf_abi.py --mode exec .lab/builds/look-a7c/zvc_ctl.elf
  .\.venv\Scripts\python.exe -B tools/verify_elf_abi.py --mode kmod refs/a7c-look-picker/vendor/zvc_fl4.ko

  # 4. 真机纯 RAM 部署（必须先经用户人工确认门禁，单线程串行执行）
  .\.venv\Scripts\python.exe -B tools/a7c_stage1_ram_deploy.py --mode deploy
  ```

---

## 4. 真机实证硬件/固件细节（必背，切忌踩旧坑）

### 4.1 内存、分区与 BusyBox 陷阱
1. **`/tmp` 不是内存盘！** 在 α7C 上 `/tmp` 与 `/etc` 共用持久 eMMC 分区 `nflasha10`；只有 `/tmp_bt` 是 `1024 KiB`（1 MiB）RAM `tmpfs`。阶段 1 所有临时文件**只能放 `/tmp_bt`**，且当前 7 文件总体积严格控制在 `131.5 KiB`（~12.5%）。
2. **真机 `im.elf` 启用 ASLR 且 PID 动态变化**：真机实测 `PID=162`、`193~194` 个活跃线程、`view_bias=0x00a77000`、`testcmd_bias=0xfef67000`。所有 `.mod` 必须经 `pack_smod.py` 生成 `RLC1` 重定位表（参考基址：`libObj.so @ 0x05d00000`、`viewUnified2.so @ 0x155e6000`、`CautionConfig.so @ 0x17000000`），注意常量如 `0x17a2a545` 若落入参考区间必须加 `--no-reloc`。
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
1. **`ux::wgtsys` 严格绑定 Appframework UI 线程**：`EventManager::push` 运行在 Input 线程，绝不能在 hook 里直接操作控件（否则高频按键触发 `SIGABRT`）。`LookPicker.mod` 已采用「Input 线程写 `volatile` 队列 → UI 线程 `lp_tick()` 合并绘制」范式，未来所有自绘 UI 必须沿用此模式。
2. **触屏多点硬件限制**：α7C 触摸 IC（FocalTech @ I2C `0x20`）芯片本身支持 2 点，但索尼 RTOS `av-cam.bin` 在转发 16 字节 UIPC 报告给 Linux 前就丢弃了第 2 指——因此**单指滑动/拖动完全支持**，但用户态安全插件**无法实现回放双指捏合缩放**（已与用户对齐）。

### 4.4 `zvc_fl4.ko` 实时色彩管线协议（MIT，已真机验证）
- 加载目录 3 步协议（见 [`src/mods/look_picker/zvc_ctl.c`](../src/mods/look_picker/zvc_ctl.c)）：
  1. `sc3(4, 0x7E5E, 0, count)` 开启暂存（`count = 1..18`）；
  2. 循环 `count` 次 `sc3(4, 0x7E5C, (long)pkt_i, 2048)` 写入每个 2048 B LUT 包；
  3. `sc3(4, 0x7E5E, digest, 0x100)` 提交目录（默认 18 款内置包摘要为 `0x5c6715ffu`）。
- 实时切换 `FD_APPLY (0x7E5D)`：`r1 = packed_adjust`（要求 `packed >> 28 == 0`，高 4 位 `strength10` 为 `1..10` 对应 `10%..100%`，低 24 位为 6 项微调参数，中性值为 `9|(9<<5)|(9<<10)|(9<<15)|(0<<20)|(10<<24)`），`r2 = slot`（`0` 原厂 Stock，`1..18` 对应已装入的 18 款 LUT）。必须用内联 `svc #0` 寄存器直接传整数值。
- 探针注意：`FD_APPLY(0)` 无目录也会返回 `0`，判断目录是否就绪须测 `slot=1`。

### 4.5 `qemu-a7c` 离线仿真注意事项
- 启动前 `0..115s`（guest 虚拟时间）**绝不触摸 `console.sock`**，待 `VPH t >= 115000ms` 且 `/lcd.png` 出现 `NO CARD`（`20,556 B`）后立刻发按键重置 `APO1`（~185s 自动关机）；
- 禁用向 `sony_a7c.c` 套用 A6400 E0761 补丁（会致 `liro-kliro_101` 崩溃）；
- 测试完毕务必杀掉 `qemu-system-arm` 确认 `QEMU_CLEAN`；
- QEMU 里 `Fn` 键物理通道（ADC ch0）未完整接线，`ViewFnMenu` 逻辑主要靠 Unicorn + 真机验证。

---

## 5. `MenuTouchFull.mod` v3.2 关键修复记录（2026-12-03 已编译通过 24/24 离线与 Unicorn 回归）

2026-12-02 真机第 3 轮实测暴露的 3 处问题已通过 `viewUnified2.so` / `viewUnified4.so` / `CautionConfig.so` 反汇编定位至**精确指令级根因**并合入 v3.2（`5,104 B`，`SHA-256 2737a87ff12e72cd...`，总 7 文件体积 `132,236 B ≈ 129.1 KiB`）：

1. **二级居中黑框弹窗（`PAS_MenuListPopup`）在「影像尺寸 / 纵横比 / 高ISO降噪 / 白平衡」等 90% 菜单上点选不生效**：
   - **真正根因**：`CautionConfig.so` 中有 **1,500+ 个 `CmnViewSettingNode` 子类**（仅基础节点如 `文件格式` 用基类 `_ZTV18CmnViewSettingNode`），v3.1 的 `rd32(pnode, 0u) != MT_VT_SETTING_NODE` 把所有子类弹窗全部静默 `return` 拦截了；且未同步写入 `[view + 0x16c]`。
   - **v3.2 修复**：改为校验 `pnode && rd32(pnode, 0u)` 并调用索尼多态虚函数封装 **`MT_POPUP_GET_COUNT`（`viewUnified2 + 0x007e2f75` → `pnode->vtable[+0x10]`）**动态取合法项数（对全部 1,500+ 子类生效），点选时同时写入 `set_popup_row`、`menu + 0x1fc` 与 **`view + 0x16c`**，再发原生 `MT_KEY_ENTER (0x15010042)` 经 `2d9374` 内置 `vtable[+0xa0]` 校验后安全生效并关闭；主菜单 `tab_node`/`page_node` 同步放宽子类 vtable 校验。
2. **「动态影像1」`文件格式` 误跳 4K、`记录设置` 偶尔串台跳出不存在的 `4K 60p`**：
   - **真正根因**：主菜单第 1 行（`y=122..171`）与弹窗第 1 行（`y=92..140`）坐标重叠且缺状态一致校验/切态防抖；且此前直接读裸字段 `rd32(pnode, 8u)` 而非多态 `MT_POPUP_GET_COUNT`。
   - **v3.2 修复**：新增 `detect_touch_mode()` 在 `press` 与 `release` 强制校验 **`press_mode == cur_mode`** 防跨态串台；新增无除法 `CLOCK_MONOTONIC`（syscall `263`）**`180ms` 切态防抖冷却**（`MT_ACT_ROW_ENTER` / `POPUP_SELECT` / `POPUP_CANCEL` / `MENU_BACK` / `FN_*`），彻底阻断微抖连触误选弹窗第 1 行与越界串台。
3. **`Fn` 功能菜单不灵敏且跳错格**：
   - **真正根因**：反汇编 `viewUnified4.so`（`0x225e68..0x2263be`）发现索尼 `ViewFnMenu` 的 `DOWN` 在第 2 行（`6..10`）执行 `slot -= 5`（会右移一列，只有 `UP` 才 `slot -= 6` 保持同列），且 `RIGHT`/`LEFT` 是 **mod 12 跨行环绕**（并非 mod 6）；v3.1 旧算式每次从第 2 行回第 1 行或跨边都会偏 1～6 格！且 12 宫格缺间隙容错。
   - **v3.2 修复**：用 12 节点精确 **BFS** 按索尼真实 4 键状态机寻路（全图任意两格均 `<= 3` 键且零偏移，如 `9→3` 为 `1×UP`、`0→5` 为 2 键），补齐 **`±14px` 四向无缝间隙探测**自动适配所有 `Fn` 布局，并加 `180ms` 防抖杜绝连点叠加乱跳。

---

## 6. 阶段 2 完整体蓝图（供下阶段讨论与拆解）

按 [`AGENTS.md`](../AGENTS.md) 锁定边界，阶段 2 包含三大块，均须保持 **MIT Clean-Room 独立实现**（不得直接复制 GPL-3.0 `ZV-E10-Custom-LUT` 代码进 `src/`）：

1. **阶段 2.1 — `LookPicker.mod` 7 项实时微调（`zvc_pack_adjust`）**：
   - 在现有「Live-View Glass Rail」侧栏补入 7 项实时调参（对比度、高光、阴影、褪色、饱和度、锐度、强度）及按槽位独立记忆，复用已验证的 `FD_APPLY (0x7E5D)` 打包字 `r1`。
2. **阶段 2.2 — SD 卡 `/ZVC/` 只读热导入（FAT32 + 只读 exFAT 解析器）**：
   - 支持用户把自制/主题滤镜合集包 `.bin`（**单包可同时打包 1–18 款 LUT，SD 卡内可放多个合集包随时热切换**）放进 `/ZVC/`，机内校验 CRC32 后通过 `zvc_fl4.ko` 3 步目录协议热刷入 18 档槽位；配套宿主机打包脚本（含 `.cube` 3D LUT → BIONZ X 四级 ISP 2048 B 配方转换与拼包）。
3. **阶段 2.3 — 极简机身引导壳 + SD 卡 `/mods/` 热更新 + WBI 处理**：
   - **首次涉及机身持久态**，安全门禁最高：机身仅放极简、不可变、带熔断的引导壳；所有业务 `.mod` 与 LUT 均放 SD 卡 `/mods/` 与 `/ZVC/`，无卡静默跳过原厂启动，SD 卡根目录放空文件 `A7C_OFF` 立即熔断禁用，`boot.guard` 连续失败自动熔断，严格处理 `nflasha5` WBI 暖启动快照与拔电池 30s 冷启动验收。
