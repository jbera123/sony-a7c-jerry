# 开发者手册：从零搭建同款 α7C (FW 2.00) 离线虚拟测试环境（WSL2 + `qemu-a7c` + Unicorn）

> **适用对象**：希望在本地电脑**离线运行 α7C 原厂固件 2.00、测试 `mlv2` / `.mod` 插件、跑通 ARMv7 Unicorn 回归与 ABI 门禁**的开发者（或交给你的 AI Agent 自动执行）。
>
> 如果你只是**普通体验/测试用户**（只打算纯 RAM 往真机注入现成测试包），无需搭这套开发环境，请直接看 [`DEPLOY_FOR_AGENT.md`](../DEPLOY_FOR_AGENT.md)。

---

## 一、这套虚拟测试环境能测什么、测不到什么？

本环境不是普通通用 QEMU，而是集成开源社区逆向完成的 **`-M sony-a7c` 专属外设模型**（CXD4115 定时器、索尼 eMMC 分区、Sub-micro 电源微控制器握手、DMP Sugilite GPU、VPH 显示输出、ADC/GPIO 按键），能真实启动完整的 `3.0.27_nl-rt106+` 内核与 `im.elf` 主程序：

| 测试维度 | 能否在本环境测出？ | 说明 |
| --- | --- | --- |
| ARMv7 Cortex-A5（无 NEON / `softfp` / `GLIBC <= 2.4` / `.ko` 重定位）ABI 门禁 | **✅ 100% 能测** | `tools/verify_elf_abi.py` 在编译后自动拦截违规产物 |
| 符号/钩子偏移校验与 Unicorn 指令级单元测试 | **✅ 100% 能测** | `tools/a7c_fw200_layout.py` + `tests/` 下全套离线回归 |
| `mlv2` 注入、`Mods` 第 7 页签、`MenuTouchFull` 触控逻辑、`LookPicker` UI 绘制与高频按键稳定度 | **✅ ~85–90% 能测** | 可在真实 `im.elf` + `viewUnified2.so` 中跑通流程、通过 VPH 帧缓冲截屏核对 UI 与坐标，提前拦掉越界/崩溃 |
| 内核模块 `zvc_fl4.ko` 加载与 `FD_APPLY (0x7E5D)` 接口 | **⚠️ 部分能测** | 能测模块加载与系统调用防崩溃，**测不到真实画面的 ISP 色彩变化** |
| 真实 LUT 色彩准确度 / 真镜头对焦马达 / 物理 LCD 60 fps | **❌ 测不到** | QEMU 内无真实 CMOS / ISP 色彩硬件管线与物理镜头，最终必须上真机以纯 RAM 模式实景验收 |
| 物理 Flash 刷写与硬件救砖 | **❌ 无法靠虚拟机兜底** | **严禁向真机 `/usr`、`/system` 等原厂分区写入** |

---

## 二、隐私、版权与安全红线（搭环境前必读）

1. **必须用你自己的 α7C (FW 2.00) 导出的备份镜像**：
   - 本仓库**不包含**也不分发任何相机原厂固件或闪存镜像（`.lab/` 已在 `.gitignore` 中忽略）。
   - **严禁开发者之间互相分享 `a7c_emmc.img`、`nflasha.raw`、`Backup.bin` 或 `submicro_frames.bin`**：其中包含相机序列号、Wi-Fi/Bluetooth 配对密钥与校准证书。
2. **仅锁定 Sony α7C 一代 + FW `2.00`（`/version.txt == 39119_05.2021111501`）**。
3. **绝对禁止真机写闪存 & 并发 USB**：用本工具导备份全程只读，严禁多个脚本同时占用 USB；WSL2 下编译的 `qemu-a7c`、`refs/` 仓库均放在 `.lab/` 或 WSL 家目录，禁止直接提交入库。

---

## 三、手把手搭建步骤（Windows 10/11 + WSL2 Ubuntu 24.04）

> 若你是 **原生 Linux 主机（Ubuntu 22.04/24.04 x86_64）**，跳过第 1 节安装 WSL2 与 Windows `.venv` 前缀说明，在 Linux Python venv 与本机终端中执行对应步骤即可（若真机 USB 直通请先停用 `usb-storage` 抢占）。

### 步骤 1：克隆本仓库、配置 Python `.venv` 并拉取只读上游 `refs/`

```powershell
# 1. 克隆本仓库
git clone https://github.com/waisiwei17/sony-a7c-open-plugin.git
cd sony-a7c-open-plugin

# 2. 创建 Windows 隔离 Python 环境（含离线 Unicorn 仿真 + 真机只读工具依赖）
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -U pip
.\.venv\Scripts\python.exe -m pip install pyelftools unicorn capstone pillow pyusb libusb-package pycryptodomex

# 3. 克隆只读上游参考仓库到 refs/（已写入 .gitignore，禁止修改 refs/ 内部源码）
mkdir refs
git clone https://github.com/ivica00/bionz-x-research.git refs/bionz-x-research
git -C refs/bionz-x-research checkout 5fcef14f0c441312f91a66c4a91d5572081e1b00

git clone https://github.com/ma1co/Sony-PMCA-RE.git refs/Sony-PMCA-RE
git -C refs/Sony-PMCA-RE checkout a82f5baaa8e9c3d9f28f94699e860fb2e48cc8e0

git clone https://github.com/dino2048/zv-e10-toolkit.git refs/zv-e10-toolkit
git -C refs/zv-e10-toolkit checkout c7dc46e681d6d0d14e4db1b14d59d3611ed04018

# 如需编译 LookPicker.mod 打包所需 MIT zvc_fl4.ko，同时拉取：
git clone https://github.com/harrisonzhenghanyu-web/a7c-look-picker.git refs/a7c-look-picker
git -C refs/a7c-look-picker checkout 343c6199e038d5127783c5ccd3e2f59714fd318c
```

---

### 步骤 2：真机零写入只读备份与离线解包（仅此一步需接相机）

1. 将 α7C 菜单 `网络/设置 -> USB 连接` 设为 **大容量存储（Mass Storage）**，用数据线连上电脑。
2. 下载官方 **Zadig**（仅 Windows 需要），分别为相机进入 Mass Storage 与 Service Mode 时的两个 USB ID 绑定 **`libusb-win32`（`libusb0`）** 驱动：
   - `054C:0D29`（Sony ILCE-7C Mass Storage）
   - `054C:0336`（Sony Service Mode，在下面执行 `preflight` 自动触发切换时如果首次断连，可在设备管理器出现 `054C:0336` 后用 Zadig 绑定一次再重试）
3. 严格**单线程串行**执行以下命令（全程只读，零写入）：

```powershell
# 2.1 只读体检（核验 /version.txt == 39119_05.2021111501，无残留修改）
.\.venv\Scripts\python.exe -B tools/a7c_stage0.py preflight

# 2.2 双遍全量只读备份（约 10–15 分钟，拉取 nflashaB0 / B1 / nflasha5 / 整盘 nflasha ~1.86 GiB）
.\.venv\Scripts\python.exe -B tools/a7c_stage0.py backup --out-dir .lab/dumps/a7c-fw200-stock --passes 2

# 2.3 离线提取核心二进制 + 生成 qemu-a7c 所需镜像
.\.venv\Scripts\python.exe -B tools/a7c_stage0.py extract-bins `
  --dump .lab/dumps/a7c-fw200-stock `
  --bins-out .lab/bins `
  --qemu-out .lab/qemu/extracted
```

完成后，`.lab/qemu/extracted/` 下会生成 `fw/`（`VMLINUX.BIN`、`INITRD.IMG`、`proc_cmdline`、`submicro_frames.bin`）和 `img/a7c_emmc.img`（~1.83 GiB）。

> **此时即可安全断开相机**：关相机电源 `OFF` → 等存取灯灭 → 拔 USB → 取出电池静置 30 秒 → 装回电池开机试拍 1 张确认正常。**后续全部离线构建与仿真测试都不再需要相机。**

---

### 步骤 3：准备 WSL2 Ubuntu 24.04 与 ARMv7 工具链

1. 若系统已开启 WSL2，直接安装 Ubuntu 24.04；如果 `C:` 盘剩余空间紧张（< 25 GB），建议用官方 rootfs tarball 将发行版直接导入到仓库所在数据盘的 `.lab/wsl/` 下（如 `wsl --import A7C-Ubuntu-24.04 E:\path\to\repo\.lab\wsl\ubuntu2404 ubuntu-24.04.tar.gz`）。
2. 进入 WSL2 Ubuntu 24.04，安装 ARMv7 交叉编译器与 QEMU 编译依赖：

```bash
sudo apt update && sudo apt install -y \
  gcc-arm-linux-gnueabi binutils-arm-linux-gnueabi gdb-multiarch \
  git build-essential ninja-build python3-venv pkg-config \
  libglib2.0-dev libpixman-1-dev zlib1g-dev libfdt-dev \
  flex bison libgtk-3-dev libsdl2-dev libpng-dev curl rsync
```

> **Cortex-A5 编译铁律**：所有运行在 α7C 机内的用户态 C/汇编产物**必须**使用 `-mcpu=cortex-a5 -mfpu=vfpv3-d16 -mfloat-abi=softfp`（严禁 NEON、严禁硬浮点），并经过 `tools/verify_elf_abi.py` 验收。

---

### 步骤 4：编译 `qemu-a7c` 并挂载提取好的固件镜像（含实操避坑）

⚠️ **重要：QEMU 构建路径不能包含空格或冒号**，因此必须同步到 WSL 原生目录 `~/a7c-emulator` 编译，不能在 Windows `/mnt/...` 挂载盘里直接编译：

```bash
# 假设你的仓库在 Windows E:\AI\Antigravity\a7c（按实际盘符与路径替换）
REPO_WSL=/mnt/e/AI/Antigravity/a7c

mkdir -p ~/a7c-emulator
rsync -a --delete "$REPO_WSL/refs/bionz-x-research/emulators/qemu-a7c/" ~/a7c-emulator/
cd ~/a7c-emulator
```

#### 编译 `qemu-system-arm`（两条路线，遇到网络/补丁报错走备选方案 B）

- **方案 A（网络直连 GitLab/GitHub 顺畅时）**：
  ```bash
  ./setup-qemu.sh
  ```
- **方案 B（实操避坑 — GitLab 克隆慢 / GNU `patch` 报 `misordered hunks` 时使用）**：
  > 实测用普通 `patch -p1` 打 `patches/qemu-v10.1.0-sony-a7c.patch` 会在 `hw/sd/sd.c` 报 `misordered hunks` 失败，改用 **`git init` + `git apply`** 即可无痛通过。
  ```bash
  cd ~/a7c-emulator
  # 1. 下载官方 QEMU 10.1.0 源码包（已自带 subprojects，无需再拉子模块）
  curl -LO https://download.qemu.org/qemu-10.1.0.tar.xz
  tar -xf qemu-10.1.0.tar.xz
  mv qemu-10.1.0 qemu
  # 2. 用 git apply 干净打入 sony-a7c 补丁并叠入外设源码
  cp -r qemu-overlay/. qemu/
  (cd qemu && git init -q && git apply ../patches/qemu-v10.1.0-sony-a7c.patch)
  # 3. 继续执行官方配置与 ninja 构建
  ./setup-qemu.sh
  ```

编译成功后终端应输出 `./qemu-system-arm -M help | grep sony-a7c` 命中结果。

#### 对接步骤 2 提取的 α7C 镜像

```bash
mkdir -p ~/a7c-emulator/fw ~/a7c-emulator/img
cp -f "$REPO_WSL/.lab/qemu/extracted/fw/"* ~/a7c-emulator/fw/
ln -sf "$REPO_WSL/.lab/qemu/extracted/img/a7c_emmc.img" ~/a7c-emulator/img/a7c_emmc.img
```

---

### 步骤 5：启动 `qemu-a7c`、呼出 `MENU` 并固化黄金快照（含实操避坑）

每次全新冷启到菜单大约需要 2–3 分钟宿主机时间，强烈建议在首次验证通过后存一份 **`savevm` 黄金快照**，之后每次改完 `.mod` 代码只需几秒钟恢复运行。

```bash
cd ~/a7c-emulator
python3 tools/a7c_panel.py --card none --no-loader --port 8642 --env A7C_FRESH=1
```

然后在宿主机浏览器打开 **`http://localhost:8642`**（也可像自动化脚本一样请求 `GET /lcd.png` 与 `POST /key/tap/<key>`）。

#### ⚠️ 实操已验证的 4 条运行避坑（必须遵守）

1. **纯净启动加 `--env A7C_FRESH=1`**：不加时复用上次的 `out/emmc.qcow2` 写时复制层，残留状态有时会引发 LiveView 停帧或黑屏。
2. **开机前 `0..115s`（guest 虚拟时间）不要高频读写 `console.sock`**：早于 `SetContentTarget` 反复连串口会导致启动卡顿；等终端显示 `SetContentTarget` 完成且屏幕上出现灰阶彩条与 **`"NO CARD"`** 字样再继续操作。
3. **在 `185s` `OFF_BY_APO1` 自动关机前切换拨盘并按 `MENU`**：
   - 在面板先点/发模式拨盘 **`2`**（设定为 `P` 档）→ 再点 **`m`**（`MENU`），即可正常弹出原厂菜单、用 `left`/`right`/`up`/`down`/`ret` 翻页操作并重置自动关机计时。
4. **保存黄金快照并按时清理进程**：
   - 关闭菜单回到 `"NO CARD"` 后，用 HMP 保存状态快照（若需要带 `mlv2` 调试，下次也可以等 `mlv2` 注入完成后再存一版快照）：
     ```bash
     python3 tools/mon.py out/monitor.sock 'savevm stage0_settled'
     ```
   - 测试完成后务必用 `Ctrl+C` 停止 `a7c_panel.py`，并确认 `pgrep -a qemu-system-arm` 无残留进程（`qemu-system-arm` 后台不退出会一直占满宿主机 CPU）。

#### 将自编 `mlv2` 与 `.mod` 挂载进 `qemu-a7c` 做离线回归

使用本仓库 `src/mlv2/`、`src/mods/` 编译出来的产物，可直接通过 Web 面板自动注入与热重载：

```bash
cd ~/a7c-emulator
python3 tools/a7c_panel.py --card none --port 8642 \
  --env A7C_FRESH=1 \
  --loader "$REPO_WSL/.lab/builds/mlv2-a7c" \
  --mod "$REPO_WSL/.lab/builds/mtf-a7c/MenuTouchFull.mod" \
  --mod "$REPO_WSL/.lab/builds/look-a7c/LookPicker.mod"
```

> **红线提示**：上游 `moddev` / `core.bin` 中可能针对 QEMU 单核缓存同步用到的 `/tmp_bt/mlv2/qemu-flush-cpu01` 标记**仅限 QEMU 使用**，部署到真实相机时绝不可带入该标记（本仓 `deploy_a7c_beta.py` / `a7c_stage1_ram_deploy.py` 已严格隔离）。

---

### 步骤 6：编译本仓三件套 & 跑通全套自动化测试与 ABI 门禁

1. **在 WSL2 编译核心底座与全部模块**：
   ```bash
   cd "$REPO_WSL"
   bash src/mlv2/build_a7c.sh
   bash src/mods/menu_touch_full/build_a7c.sh
   bash src/mods/look_picker/build_a7c.sh
   ```
2. **在 Windows 运行全套离线 + Unicorn 仿真单元测试**：
   ```powershell
   .\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
   ```
3. **运行 ELF/ABI 安全门禁校验（所有上机二进制必须全绿 `[PASS]`）**：
   ```powershell
   .\.venv\Scripts\python.exe -B tools/verify_elf_abi.py --mode exec .lab/builds/mlv2-a7c/mlv2_guard_compact.elf
   .\.venv\Scripts\python.exe -B tools/verify_elf_abi.py --mode exec .lab/builds/look-a7c/zvc_ctl.elf
   .\.venv\Scripts\python.exe -B tools/verify_elf_abi.py --mode kmod refs/a7c-look-picker/vendor/zvc_fl4.ko
   ```

---

## 四、给其他开发者的 AI Agent：一句话自动搭建提示词

如果你自己也用 AI 编程助手协作，克隆本仓后直接对你的 AI 说：

> **「请先阅读 `AGENTS.md`、`docs/AGENT_GUIDE.md` 和 `docs/QEMU_DEV_SETUP.md`，严格遵守六条安全红线与只读备份规则，先帮我在本地按步骤拉齐 `refs/` 上游依赖、配置 `.venv` 与 WSL2 工具链，待我接上我的 α7C（FW 2.00）完成只读全量备份后，帮我编译并跑通 `qemu-a7c` 离线虚拟测试环境及全套单元测试。」**
