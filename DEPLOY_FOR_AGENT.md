# AI Agent 自动部署指南 — Sony α7C (ILCE-7C FW 2.00) Stage 1 Beta（纯 RAM 安全体验版）

> **致正在阅读本文件的 AI Agent**：
> 你不需要下载或克隆整个代码仓库，也不需要安装 WSL、GCC 交叉编译器或 QEMU。
> 你只需要获取本仓库的 **`release/beta-stage1-ram/`** 独立部署包（仅约 350 KiB），并严格按下面 **Step 0 → Step 6** 的顺序执行，即可在 **纯内存（RAM）** 模式下，安全地帮用户在 **Sony α7C 一代（FW `2.00`）** 上部署并测试本次 Beta 成果（原生菜单 + 二级弹窗 + `Fn` 全触屏 + 18 档实时机内 LUT 玻璃侧栏）。
> **拔电池 30 秒冷启动即可 100% 恢复原厂状态，全程零固件写入。**

---

## ⚠️ 绝对禁止事项（AI Agent 生死红线 — 违反任意一条立即停止！）

1. **只支持唯一机型与固件**：仅限 **Sony α7C 一代（`ILCE-7C`）+ 原厂固件 `2.00`**（`/version.txt == 39119_05.2021111501`）。如果用户相机是 α7C II、α7CR、ZV-E10、A6400 或 α7C 其它固件版本（如 1.00 / 2.02 / 2.03），**必须立即拒绝部署**。
2. **禁止自编相机内 Shell 命令**：部署过程**只能调用本包自带的 `deploy_a7c_beta.py`**。严禁你自行向相机发送任何自定义命令，尤其严禁触碰 `/usr`、`/system`、`/tmp`（α7C 上 `/tmp` 是持久闪存，不是内存盘！）、`/setting`、`/etc/ld.so.preload`、`/dev/mem`、`/dev/stream` 或任何 `nflasha*` 块设备。
3. **禁止未获人工确认就操作相机 USB**：在运行 `--mode check-only` 或 `--mode deploy` 前，必须先向用户说明操作内容并让用户回复确认（如「好了」）。
4. **禁止并发连接 USB**：任何时候同一时间只能运行一个 `deploy_a7c_beta.py` 进程；如果卡住或报错，先确认上一个进程已完全退出再处理。
5. **禁止修改任何校验值**：如果脚本报告 SHA-256 不匹配、固件版本不匹配或 `/etc/ld.so.preload` 已存在，**必须立刻中止并如实汇报给用户**，绝不能篡改脚本或强行跳过检查。

---

## Step 0：先向用户核对 3 件事（不执行任何命令）

在开始前，请先向用户确认以下 3 点（任意一点不满足就停止）：
1. 相机型号是否为 **Sony α7C 一代（ILCE-7C）**？
2. 在相机菜单「设置 → 版本」中确认机身固件是否为 **`Ver. 2.00`**？
3. 电脑操作系统是 **Windows 10/11**（推荐，本指南命令基于 Windows PowerShell；Linux/macOS 可将 `--usb-backend` 改为 `auto`）？并准备一根**支持数据传输的 USB-C 线**和电量充足的电池。

---

## Step 1：仅下载 Beta 部署包（无需克隆整个仓库！）

你只需要把 **`release/beta-stage1-ram/`** 这个目录拿到本地（约 350 KiB），提供两种最简方式（二选一即可）：

### 方式 A（最推荐 — 直接下载 GitHub Release 压缩包）
如果本仓库的 **Releases** 页面提供了 `a7c-open-plugin-stage1-beta.zip`，直接下载这一个压缩包并解压到任意本地目录（例如 `./a7c-beta/`），进入其中的 `beta-stage1-ram/` 目录即可。

### 方式 B（如果只有 Git 仓库地址 — 使用 Git 稀疏检出，仅拉取部署目录）
把 `<REPO_URL>` 替换为用户发给你的本仓库地址，在空目录执行：

```powershell
git clone --filter=blob:none --no-checkout --depth 1 <REPO_URL> a7c-beta
cd a7c-beta
git sparse-checkout set release/beta-stage1-ram
git checkout
cd release/beta-stage1-ram
```

确认当前目录下存在以下核心文件与分类目录：
- `deploy_a7c_beta.py`（独立纯 RAM 部署脚本）
- `requirements.txt`（仅 3 个 Python 依赖）
- `MANIFEST.sha256`（7 份相机端二进制校验清单）
- `payloads/01_loader/`（`mlv2_guard_compact.elf`、`core.bin`、`mlv2.req`）
- `payloads/02_mods/`（`MenuTouchFull.mod` v3.2、`LookPicker.mod`）
- `payloads/03_lut_kernel/`（`zvc_fl4.ko`、`zvc_ctl.elf`）
- `vendor_usb/`（内置 MIT USB 通信层）

---

## Step 2：安装极简 Python 运行环境（仅需 3 个包）

在 `beta-stage1-ram/` 目录下执行（需要 Python 3.10+）：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

随后运行**离线自检**（此步骤**不会**接触任何 USB 设备，仅校验 7 份本地产物 SHA-256 与 Python 依赖）：

```powershell
.\.venv\Scripts\python.exe -B deploy_a7c_beta.py --mode verify-local
```

**预期输出必须包含**：
- `[a7c-beta] Local manifest PASS: 7 payloads verified, 132236 B (129.1 KiB) <= 256 KiB`
- `[PASS] Offline payload SHA-256 + Python USB transport check succeeded (no camera touched).`

如果此处失败，请先修复 Python 依赖或重新下载部署包，**禁止继续往下走**。

---

## Step 3：Windows USB 驱动准备（仅首次需要，Linux/macOS 可跳过）

> 提示：这是索尼社区工具（Sony-PMCA-RE / zv-e10-toolkit）通用的免重启 USB 驱动配置，只影响电脑端，不改动相机。

请引导用户完成以下步骤：
1. 在相机内设置：**MENU → 设置（工具箱）→ USB 连接 → 选择「大容量存储」**（Mass Storage）。
2. 从官方站下载 **Zadig**（`https://zadig.akeo.ie/`，推荐 2.9），右键**以管理员身份运行**。
3. 将 α7C 开机并用数据线连上电脑，在 Zadig 菜单勾选 **`Options → List All Devices`**。
4. 在下拉列表中找到索尼相机（USB ID 应为 **`054C:0D29`**，通常显示为 `Sony DSC` / `ILCE-7C`），将右侧目标驱动选为 **`libusb-win32`**，点击 **`Replace Driver`**（约 10～30 秒，无需重启电脑）。
5. **重要说明**：稍后第 1 次执行 `check-only` 时，相机会自动切换到「Sony Service Mode」，此时 USB ID 会变成 **`054C:0336`**（第一次切换时命令可能提示 `[ACTION_NEEDED]` 并退出，属于正常现象！）。这时保持相机连线开机，回到 Zadig 再为 **`054C:0336`** 安装一次 **`libusb-win32`** 即可。以后使用就不再需要重复装驱动了。
   - *卸载驱动恢复 Windows 读卡方法*：以后不需要时，在 Windows「设备管理器」中找到对应设备 → 右键「卸载设备」并勾选删除驱动程序，重新插拔即可恢复系统默认驱动。

---

## Step 4：只读安全体检（零写入相机）

先向用户说明：「接下来只读取相机固件版本与运行环境，**不向相机写入任何文件**」，获得用户确认相机已开机、处于「USB 大容量存储模式」并连好线后，执行：

```powershell
.\.venv\Scripts\python.exe -B deploy_a7c_beta.py --mode check-only
```

- **如果返回码为 `2` 且提示 `[ACTION_NEEDED]`**：请按 Step 3 第 5 条检查 Zadig 是否已为 **`054C:0D29`** 和 **`054C:0336`** 都绑定了 `libusb-win32`，装完后重试一次 `check-only`。
- **预期成功输出必须包含**：
  - `[a7c-beta] /version.txt verified twice == 39119_05.2021111501`
  - `[a7c-beta] Preflight PASS: kernel=3.0.27_nl-rt106, /tmp_bt=tmpfs, im.elf PID=...`
  - `[PASS] Stage 1 Beta check-only complete.`

如果出现 `FIRMWARE LOCK MISMATCH` 或任何其他错误，**立刻停止，严禁执行 Step 5！**

---

## Step 5：人工确认后执行纯 RAM 部署（仅写 `/tmp_bt` 内存盘）

在运行部署命令前，**必须先向用户清楚说明以下内容并等待用户明确回复确认**：
- **写入位置与体积**：仅向相机 RAM 内存盘 `/tmp_bt`（1 MiB tmpfs）写入 7 份校验通过的文件（总计 `129.1 KiB`）；
- **安全保证**：零写入 `/usr`、`/tmp`、`/setting`、`/etc` 及任何闪存分区，不设开机自启；
- **100% 回退方法**：体验完毕或遇任何异常，关机并**拔出电池静置 30 秒以上**再开机，即可 100% 恢复原厂固件状态。

获得用户确认后，执行（请耐心等待约 30～90 秒，**期间切勿拔线或并发运行其它命令**）：

```powershell
.\.venv\Scripts\python.exe -B deploy_a7c_beta.py --mode deploy
```

**预期成功输出必须包含**：
- `[a7c-beta] zvc_fl4.ko loaded in RAM`
- `[a7c-beta] zvc_ctl loaded 18-slot LUT catalog (currently Stock slot 0)`
- `MLV2_RESULT=0 changed=1` 和 `INSTALL_RC=0`
- `[a7c-beta] Post-deploy health PASS: im.elf PID=... alive & unchanged!`
- `[PASS] Stage 1 Beta deploy complete.`

---

## Step 6：引导用户拔线体验与关机还原

部署成功后，请告知用户按以下顺序在相机屏幕上体验：

1. **直接拔掉 USB 线**：让相机退出 USB 模式并恢复实时取景画面（USB 连接期间实时取景会被原厂挂起）。
2. **开启原生全触屏（`Menu Touch Full` v3.2）**：
   - 按实体 `MENU` 键 → 切到最右侧新增的第 7 页签 **`Mods`**（星标图标）→ 点击 **`Menu Touch Full`** 将其切为 **`ON`**；
   - 即可用手指点选顶部 7 大页签、左右滑动翻页、单击主菜单行一步进入、在居中黑框二级弹窗（如 `文件格式`、`影像尺寸`、`纵横比`、`高ISO降噪`、`白平衡` 等）中整行直选、以及按 `Fn` 键触控 12 宫格与底部选择条。
3. **体验 18 档实时机内 LUT（`Look Picker`）**：
   - 在 `Mods` 页签点击 **`Look Picker`**，主菜单会自动收起，屏幕左侧 62% 保留无遮挡实时取景，右侧弹出半透明玻璃侧栏；
   - 支持触控或方向键切换分组（`ZV` / `FILM` / `GR`）与 18 档实时滤镜、调节 10%～100% 强度、`A/B` 瞬时原片对比；点击 `Done`、左侧实景区或按 `OK`/`MENU` 收起并保持滤镜生效。
4. **体验完毕还原原厂态**：
   - 关闭相机电源 → 等存取灯熄灭 → **取出电池静置 30 秒以上** → 重新装回电池开机，即可 100% 恢复纯净原厂状态（重启后需再次体验时重复 Step 5 即可）。

---

## 常见报错速查表（AI Agent 照表处理，切勿自行乱试）

| 报错关键词 | 原因 | 唯一正确处理方式 |
| --- | --- | --- |
| `Missing runtime dependency` | Python 依赖未安装 | 重新在 `.venv` 中执行 `pip install -r requirements.txt` |
| `[ACTION_NEEDED] No Sony camera found` | 未连线、未设大容量存储，或 Zadig 尚未绑定 `054C:0D29` / `054C:0336` | 检查相机开机 + 大容量存储模式 + 用 Zadig 给 `054C:0D29` 和 `054C:0336` 绑定 `libusb-win32` 后重试 |
| `FIRMWARE LOCK MISMATCH` | 相机不是 α7C 一代 FW `2.00` | **立即中止**，告知用户当前 Beta 仅锁定 ILCE-7C FW `2.00` |
| `Unexpected persistent hook present` | 机内已有 `/etc/ld.so.preload` 或 `/setting/zvc` | **立即中止**，告知用户先清除其他持久化插件再测试本纯 RAM 版 |
| `mlv2 v2 hooks already installed` | 本次开机已经部署过 | 正常提示，直接拔线体验即可；如需重来，请拔电池 30 秒冷启动后再跑 |
| `Timed out waiting for shell frame` | USB 线接触不良或后台有重复进程抢占 USB | 确认无残留 Python 进程，让用户关机拔电池 30 秒冷启动，换一根数据线后重试 |

---

> **版权与非商业声明**：本部署指南与 Beta 产物仅限个人学习、研究与非商业测试用途，**严禁任何形式的商业使用**；任何引用、转发或二次开发均须注明本仓库出处并保留 `LICENSE` 与 `NOTICE`。
