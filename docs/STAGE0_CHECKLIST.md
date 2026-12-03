# 阶段 0 详细执行清单（免重启优先路线：Windows 原生备份校验 → 延迟 WSL2 与 `qemu-a7c`）

> **执行原则（针对免重启诉求调整）**：由于当前 Windows 尚无 WSL 子系统且启用 `Microsoft-Windows-Subsystem-Linux` 可能需要一次系统重启，因此将 **唯一可能触发重启的 WSL2 安装与 `qemu-a7c` 编译推迟到阶段 0 最后一步（阶段 0.4）**；前面的 **阶段 0.1～0.3（Windows 工具链、真机只读体检、全量双遍 eMMC 备份、离线提取与 `a7c_layout.py` 强校验）100% 在 Windows 原生环境下完成，无需重启电脑、机身零写入**。
>
> **安全约束**：严格遵守 [AGENTS.md](../AGENTS.md) 六条生死安全红线；任何时候需要重启 Windows 或连接相机，都必须提前说明并取得你的明确确认。

---

## 阶段 0.1：Windows 原生只读工具链准备（✅ 已完成，零重启、零硬件接触）

- [x] 建立隔离虚拟环境 `.venv` 并安装 `pyelftools`、`unicorn`、`capstone`、`pyusb`、`libusb-package`、`pycryptodomex` 等依赖。
- [x] 只读引入 `refs/Sony-PMCA-RE`（commit `a82f5baaa8e9c3d9f28f94699e860fb2e48cc8e0`，MIT）。
- [x] 实现专用于纯原厂 α7C 2.00 的零写入工具 [tools/a7c_stage0.py](../tools/a7c_stage0.py) 与离线单元测试 [tests/test_a7c_stage0.py](../tests/test_a7c_stage0.py)：
  - `preflight`：基于原生 Service Mode + `FileControl READ (0xFF01)` 与受限只读 shell 采集相机基线，内置写命令阻断护栏；
  - `backup`：双遍全量只读拉取 `nflashaB0`（4 MiB）、`nflashaB1`（4 MiB）、`nflasha5`（60 MiB WBI）与 `nflasha`（~1,864 MiB 整盘），落盘 `fsync` 后宿主机重读复算 SHA-256；
  - `extract-bins`：纯 Python 解析 Sony `82461.00` + FAT16 + ext2（支持间接块与软链接）离线提取核心二进制，并调用 `a7c_layout.py` 做 fail-closed 哈希与钩子校验。

---

## 阶段 0.2：USB 驱动绑定与真机只读体检（✅ 已完成，免重启、零写入）

- [x] 通过 Zadig 为 `054C:0D29` 与 `054C:0336` 绑定 `libusb-win32`（`libusb0`）驱动（免重启）。
- [x] 运行 `.\.venv\Scripts\python.exe -B tools\a7c_stage0.py preflight`，核验 `/version.txt == 39119_05.2021111501`、内核 `3.0.27_nl-rt106+`、`CPU part 0xc05`（无 NEON）、`/tmp_bt` 实测 `1024k` tmpfs、`/etc/ld.so.preload` 与 `/setting/zvc` 无残留、`im.elf` PID `162` 映射基址与 16 个 eMMC 分区几何一致。

---

## 阶段 0.3：全量双遍只读备份、离线解包校验与安全下线（✅ 已完成，免重启）

- [x] 双遍只读全量备份 `nflashaB0`（4 MiB）、`nflashaB1`（4 MiB）、`nflasha5`（60 MiB，`wbi_status=valid`）及整盘 `nflasha`（1,864 MiB）至 `.lab/dumps/a7c-fw200-stock/` 并设原始镜像为只读保护。
- [x] 离线提取核心库与 `qemu-a7c` 启动输入至 `.lab/bins/` 与 `.lab/qemu/extracted/`，并通过 [`tools/a7c_fw200_layout.py`](../tools/a7c_fw200_layout.py) 完成强校验（同时定位并锁定了上游 `a7c_layout.py` / `mlv2.h` 中 `SET_TEXT` / `SET_MODE` `-0x40` PLT 偏移勘误）。
- [x] **用户安全下线恢复说明已给出**（可随时断开相机）：关闭相机电源 → 等存取灯熄灭 → 拔除 USB 线 → 取出电池静置 30 秒 → 装回电池开机试拍 1 张确认正常。

---

## 阶段 0.4：安装 WSL2、编译 `qemu-a7c` 与离线全系统启动（✅ 已完成，全程零重启）

> **完成说明**：已完成 WSL2 免重启安装、工具链部署、`qemu-a7c` 全量编译、`"NO CARD"` 取景与 `MENU` 弹出/翻页/关闭验证、`stage0_settled` 黄金快照固化，以及交叉编译 ABI 门禁校验；阶段 1 衔接清单见 [`docs/HANDOFF.md`](HANDOFF.md)。

1. [x] **免重启安装 WSL2 Ubuntu 24.04**：通过官方 `wsl.3.0.5.0.x64.msi` 安装并导入 `A7C-Ubuntu-24.04` 至 `.lab/wsl/ubuntu2404`（未触发 Windows 重启，未占用 `C:` 空间）。
2. [x] **WSL2 内安装 ARMv7 工具链与 QEMU 依赖**：已安装 `gcc-arm-linux-gnueabi` (`13.3.0`)、`binutils-arm-linux-gnueabi`、`gdb-multiarch`、`ninja-build`、SDL2/GTK3 开发库等，并验证 Cortex-A5 `softfp` `.so` 通过 `verify_elf_abi.py`。
3. [x] **编译 `qemu-a7c` 与提取仿真输入**：已在 WSL `/root/a7c-emulator` 编译完成 `qemu-system-arm`（v10.1.0 + `sony-a7c` 补丁）并部署 `fw/`、`img/a7c_emmc.img`。
4. [x] **跑通 `qemu-a7c` 离线启动与取景显示**：4 核内核启动、root `/bin/ash` 可用、`im.elf` 完成 `SetContentTarget`（guest ~65.4s），已截图保存 `.lab/qemu/stage0_nocard.png`（`"NO CARD"` OSD + 灰阶条测试图）。
5. [x] **菜单呼出复核与快照固化**：在 `A7C_FRESH=1` 且不干扰串口的纯净启动下，于 `185s` `OFF_BY_APO1` 之前通过 `tap 2`（设定模式拨盘 `P`）+ `tap m` 成功呼出索尼原生 `MENU`（`.lab/qemu/stage0_menu.png`）、左/右切页（`.lab/qemu/stage0_menu_tab2.png`）并关闭恢复取景（`.lab/qemu/stage0_nocard_after_menu.png`），已保存并验证快照 `stage0_settled`（`.lab/qemu/emmc_stage0_settled.qcow2`）。
6. [x] **交叉编译冒烟校验**：已完成上游 `build_wsl.sh ... --target a7c` 冒烟构建（`.lab/builds/mlv2-a7c-smoke`）并用 `tools/verify_elf_abi.py` 校验：`mlv2_guard_arm` (`exec`) 与 `refs/a7c-look-picker/vendor/zvc_fl4.ko` (`kmod`) 均 `[PASS]`，同时捕获上游 `build_wsl.sh` 漏加 `-mfpu=vfpv3-d16` 导致 `core.o` 含 NEON/`FP_arch=3` 的问题；已在自有 [`src/mlv2/build_a7c.sh`](../src/mlv2/build_a7c.sh) 补全 `-mcpu=cortex-a5 -mfpu=vfpv3-d16 -mfloat-abi=softfp`，`core.o`、`test_mod.o`、`mlv2_guard_arm`、`mlv2_guard_compact.elf` 全数通过 ABI 校验。
