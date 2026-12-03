# Sony α7C (ILCE-7C FW 2.00) Stage 1 Beta — 独立纯 RAM 测试包

本目录是一个**开箱即用的独立测试分发包**（无需下载整个源码仓库、无需 WSL2 / ARM 编译器 / QEMU）。

## 目录结构（已分类打包）

- `DEPLOY_FOR_AGENT.md` — **面向 AI Agent 的一键安全部署手册**（可直接交给任意 AI Agent 照步骤帮你部署）
- `deploy_a7c_beta.py` — 独立纯 RAM 部署器（仅写 `/tmp_bt` 内存盘，含双遍 FW `2.00` 版本锁与逐字节读回校验）
- `requirements.txt` — 仅 3 个 Python 依赖（`pyusb`、`libusb-package`、`pycryptodomex`）
- `MANIFEST.sha256` — 7 份相机端产物的精确 SHA-256 清单（总计 `132,236 B ≈ 129.1 KiB`）
- `payloads/` — 分类后的相机端产物：
  - `01_loader/`：`mlv2_guard_compact.elf`、`core.bin`、`mlv2.req`（SMOD v2 加载底座）
  - `02_mods/`：`MenuTouchFull.mod`（v3.2 原生菜单 + 居中弹窗 + `Fn` 触控）、`LookPicker.mod`（Live-View Glass Rail 18 档 LUT 浮层）
  - `03_lut_kernel/`：`zvc_fl4.ko`（MIT 实时色彩管线内核模块）、`zvc_ctl.elf`（18 档目录加载器）、`NOTICE_MIT.txt`
- `vendor_usb/` — 内置精简 MIT USB 通信层（源自 `Sony-PMCA-RE` 与 `zv-e10-toolkit`，附完整 MIT 许可）

## 3 步快速上手（人类手动 / Agent 自动皆可）

```powershell
# 1. 安装极简依赖并离线校验 7 份产物 SHA-256
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B deploy_a7c_beta.py --mode verify-local

# 2. 相机设为「USB 大容量存储」、开机连线（Windows 首次需用 Zadig 为 054C:0D29 与 054C:0336 绑定 libusb-win32）
.\.venv\Scripts\python.exe -B deploy_a7c_beta.py --mode check-only

# 3. 确认体检通过后，执行纯 RAM 部署（零固件写入，拔电池 30 秒 100% 还原）
.\.venv\Scripts\python.exe -B deploy_a7c_beta.py --mode deploy
```

详细排错与安全约束请见同目录的 [DEPLOY_FOR_AGENT.md](DEPLOY_FOR_AGENT.md)。
