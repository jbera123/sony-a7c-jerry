# Sony α7C (ILCE-7C) Open Plugin Project — Stage 1 Beta

> 面向 **Sony α7C 一代（`ILCE-7C`，严格锁定原厂固件 `Ver. 2.00` / build `39119_05.2021111501`）** 的开源纯 RAM 插件工程。
> 当前 **Stage 1 Beta** 已通过离线 ABI 门禁、Unicorn ARMv7 仿真、`qemu-a7c` 整机模拟与 **多轮真机实测验收**。

---

## 🚀 想直接体验测试？不用克隆整个仓库！

### 🤖 方式一：让你的 AI Agent 自动帮你安全部署（最推荐）
如果你正在使用任意 AI 编程助手 / Agent（即便能力较普通的模型也可以），直接把本仓库地址发给它，并附上这句话：

> **「请阅读这个仓库根目录的 `DEPLOY_FOR_AGENT.md`，只下载 Stage 1 Beta 部署包，不要克隆整个仓库，严格按文档步骤帮我安全部署到我的 α7C（FW 2.00）上。」**

👉 详见面向 AI Agent 的零门槛安全部署手册：**[`DEPLOY_FOR_AGENT.md`](DEPLOY_FOR_AGENT.md)**

### 🧑‍💻 方式二：手动下载分类测试包
直接前往本仓库 **Releases** 页面下载单个 `a7c-open-plugin-stage1-beta.zip`（约 250 KiB），或仅拉取 [`release/beta-stage1-ram/`](release/beta-stage1-ram/) 目录，零 WSL / 零交叉编译器，3 条 Python 命令即可纯 RAM 体验。

### 🛠️ 开发者：从零搭建同款 `qemu-a7c` 离线虚拟测试环境
如果你是插件开发者，想在本地复现与本项目完全一致的 **WSL2 + `qemu-a7c` 整机离线仿真 + Unicorn 单元测试 + ABI 门禁环境**（各自从自己的 α7C FW 2.00 只读导出镜像，严禁互相传播闪存备份），请按完整开发搭建手册操作：

👉 **[`docs/QEMU_DEV_SETUP.md`](docs/QEMU_DEV_SETUP.md)**

---

## ✨ Stage 1 Beta 已实现且真机验证的功能

1. **原厂菜单第 7 页签 `Mods`（`mlv2` SMOD v2 纯 RAM 加载器）**
   - 修正了上游 `mlv2` 在 α7C FW 2.00 上的 `SET_TEXT` / `SET_MODE` `+0x40` PLT 偏移勘误与 `_Znwj` Thumb 入口，动态重定位兼容真机 ASLR；
   - 极简动态链接守护器 `mlv2_guard_compact.elf`（`13.4 KiB`），全部 7 份运行文件仅占 `/tmp_bt` 内存盘 **`129.1 KiB`**（约 12.6%）。
2. **原生菜单 + 二级弹窗 + `Fn` 功能菜单全触屏（`MenuTouchFull.mod` v3.2）**
   - **顶部 7 大页签无缝触控**：补齐原厂 `refreshTabsAndHeader`，切换页签时顶部图标高亮完全同步；
   - **主菜单一步到位低延迟直达**：单击即选中并进入、宽矩形热区无死区、左右滑动翻页、右下角 `MENU ↩` 一键退出；
   - **全品类居中黑框二级弹窗直选**：通过索尼多态虚函数 `PAS_MenuListPopup::getItemCount` 兼容 `CautionConfig.so` 全部 **1,500+ 个子类节点**（完美支持 `文件格式`、`影像尺寸`、`纵横比`、`高ISO降噪`、`白平衡`、`驱动模式`、`创意风格` 等居中弹窗整行直选、滑动与取消）；
   - **防误触与防跨项串台保护**：`press/release` 同界面态强校验 + `180ms` `CLOCK_MONOTONIC` 切态防抖，杜绝 `动态影像1` 误跳 `4K` 或越界串台；
   - **`Fn` 功能菜单 12 宫格触控**：基于 `viewUnified4.so` 实证 4 键状态机的 12 节点精确 BFS 寻路（任意两格 `<= 3` 键零跳错）+ `±14px` 四向无缝间隙探测 + 底部选择条滑动/步进。
3. **18 档实时机内 LUT 悬浮玻璃侧栏（`LookPicker.mod` + MIT `zvc_fl4.ko`）**
   - **「Live-View Glass Rail」设计**：左侧 62% 完整保留无遮挡实景取景 + 左上角状态胶囊，右侧半透明玻璃侧栏支持 `ZV`（索尼橙）/ `FILM`（富士翠绿）/ `GR`（理光钴蓝）分组快跳、18 档实时滤镜 + 原厂 `Stock`、10 级实时强度（10%～100%）与 `A/B` 瞬时原片对比；
   - 采用索尼原生比例英文字体与 GPU 控件着色，线程安全输入队列（零高频按键崩溃），在 `Mods` 页签实时回显当前滤镜状态（如 `Look Picker   Velvia 70%`）并支持单次点击极速重开。

---

## 🛡️ 安全承诺与硬性限制（必读）

- **唯一锁定目标**：**仅支持 Sony α7C 一代（`ILCE-7C`）+ 原厂固件 `2.00`（`/version.txt == 39119_05.2021111501`）**。部署器内置双遍只读版本锁（`fail-closed`），版本不符自动中止，严禁强行修改跳过。
- **纯 RAM 运行、零固件写入**：Stage 1 Beta **只写入 `/tmp_bt`（1 MiB 内存盘）**，**绝不写入** `/usr`、`/system`、`/tmp`（α7C 上 `/tmp` 为持久闪存！）、`/setting`、`/etc/ld.so.preload` 或任何闪存分区。
- **100% 一键还原**：测试完毕或遇到任何异常，**关机并取出电池静置 30 秒以上再开机**，即可 100% 恢复纯净原厂状态。
- **硬件客观限制**：α7C 触摸屏在索尼 RTOS `av-cam.bin` 层仅向 Linux 转发单指坐标，故支持单指点击与滑动，用户态安全插件无法实现回放双指捏合缩放。

---

## 📁 仓库分类目录结构

```text
.
├── README.md                    # 项目总览（本文件）
├── DEPLOY_FOR_AGENT.md          # ⭐ 面向普通 AI Agent 的零全仓克隆安全部署手册
├── LICENSE                      # PolyForm Noncommercial License 1.0.0（严禁任何形式商用）
├── NOTICE                       # 强制署名（反抄袭）与非商业声明
├── THIRD_PARTY_NOTICES.md       # 上游 7 个开源仓库完整致谢与许可声明
├── AGENTS.md                    # 开发者/AI 协作规范与六条生死安全红线
├── release/                     # ⭐ 独立分类测试分发包（测试者仅需此目录！）
│   └── beta-stage1-ram/
│       ├── deploy_a7c_beta.py   # 独立 Fail-Closed 纯 RAM 部署器
│       ├── DEPLOY_FOR_AGENT.md  # 同根目录 Agent 部署手册
│       ├── MANIFEST.sha256      # 7 份产物精确 SHA-256 校验清单
│       ├── requirements.txt     # 极简 3 依赖（pyusb / libusb-package / pycryptodomex）
│       ├── payloads/            # 分类产物：01_loader/ · 02_mods/ · 03_lut_kernel/
│       └── vendor_usb/          # 内置 MIT USB 通信层（Sony-PMCA-RE + zv-e10-toolkit）
├── src/                         # 开发者源码（C / ARM Thumb 汇编 / 链接脚本）
│   ├── mlv2/                    # SMOD v2 加载底座与 mlv2_guard_compact
│   └── mods/
│       ├── menu_touch_full/     # MenuTouchFull.mod v3.2 源码
│       └── look_picker/         # LookPicker.mod 与 zvc_ctl 源码
├── tools/                       # 开发者工具（ELF/ABI 门禁、α7C 2.00 布局锁、开发期脚本）
├── tests/                       # 24 项离线 + Unicorn ARMv7 仿真单元测试
├── docs/                        # 深度工程文档（QEMU_DEV_SETUP.md / AGENT_GUIDE.md / HANDOFF.md / UPSTREAM_LICENSES.md）
└── boot/                        # 阶段 2 极简机身引导壳预留目录（阶段 1 禁用）
```

> 注：`.lab/`（个人真机备份、提取二进制、构建缓存与日志）、`refs/`（上游只读克隆）与 `.venv/` 均已严格写入 `.gitignore`，**本仓库不包含任何个人机身备份、序列号、证书或私有校准数据**。

---

## 🗺️ 开发路线图

- [x] **阶段 0**：环境与 ABI 门禁（`verify_elf_abi.py`）、真机只读体检与离线校验、`qemu-a7c` 离线启动闭环
- [x] **阶段 1（Beta — 当前版本）**：纯 RAM `mlv2` 第 7 页签 + `MenuTouchFull` v3.2 全触控 + `LookPicker` 18 档实时 LUT 玻璃侧栏（真机验收通过）
- [ ] **阶段 2（完整体）**：7 项实时调参（对比度/高光/阴影/褪色/饱和度/锐度/强度）、SD 卡 `/ZVC/` 只读热导入（单包 1–18 款 LUT + 多主题包热切换）、极简机身引导壳 + SD `/mods/` 热更新（含无卡跳过、`A7C_OFF` 熔断、`boot.guard` 与 WBI 冷启动处理）
- [ ] **阶段 3（扩展模块）**：独立 `.mod` 扩展（`SilentShutterUnlock`、11-bit LCD 屏显校色、构图遮罩、实验性 `FocusBracket` 等）

---

## 🙏 致谢（Acknowledgements）

本项目站在诸多优秀开源相机研究项目的肩膀上，谨向以下 **全部 7 个上游参考仓库** 及其贡献者致以诚挚谢意（完整 Commit 与原始许可文本见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) 与 [`docs/UPSTREAM_LICENSES.md`](docs/UPSTREAM_LICENSES.md)）：

- **[ivica00/bionz-x-research](https://github.com/ivica00/bionz-x-research)**（MIT / 宿主机 `qemu-a7c` GPL-2.0）— SMOD v2 / `mlv2` 模块化加载架构、`MenuTouchFull` 研究思路与 `qemu-a7c` 仿真沙盒
- **[harrisonzhenghanyu-web/a7c-look-picker](https://github.com/harrisonzhenghanyu-web/a7c-look-picker)**（PolyForm NC 1.0.0；`vendor/zvc_fl4.ko` 为 MIT）— α7C FW 2.00 实机验证的 `zvc_fl4.ko` 与实时 LUT 浮层思路
- **[dino2048/ZV-E10-Custom-LUT](https://github.com/dino2048/ZV-E10-Custom-LUT)**（GPL-3.0；早期 MIT 分支衍生出 `zvc_fl4.ko`）— `zvc_fl4` 实时色彩管线协议、7 项调参与 `/ZVC/` 热导入设计思路
- **[dino2048/zv-e10-toolkit](https://github.com/dino2048/zv-e10-toolkit)**（MIT）— Windows Sony USB Service Mode 长度分帧修复（`zve10_senser.py`）与安全会话规范
- **[ma1co/Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE)**（MIT）— Sony USB Service Mode 与 `FileControl` 底层通信协议
- **[nolan2628/ZVE10-Plugin](https://github.com/nolan2628/ZVE10-Plugin)**（GPL-3.0）— Cortex-A5 `softfp` / `GLIBC` ABI 校验门禁设计参考
- **[PCIEARIA/A6400-Extra-Menu](https://github.com/PCIEARIA/A6400-Extra-Menu)**（PolyForm NC 1.0.0，`Required Notice: Copyright 2026 A6400 Extra-Menu contributors.`）— BIONZ X 原生菜单与纯 RAM 注入早期经验参考

---

## ⚖️ 许可证、严禁商用与强制署名要求

- **严格禁止任何形式商用**：本项目原创代码、文档、UI 设计与 Beta 发布包依据 **[PolyForm Noncommercial License 1.0.0](LICENSE)** 发布，**明确禁止一切商业用途**（含收费代装、付费网盘/付费群分发、商业软硬件捆绑等）。
- **防止抄袭 — 引用必须注明本仓库**：依据 [`LICENSE`](LICENSE) 与 [`NOTICE`](NOTICE) 条款，任何个人或组织在引用、Fork、二次开发、搬运或分发本项目（含源码、偏移数据、文档或编译产物）时，**必须在显眼位置明确注明本仓库链接与出处**，并完整保留 `LICENSE`、`NOTICE` 及 `THIRD_PARTY_NOTICES.md`。
- **免责声明**：Sony / α7C / ILCE-7C 为 Sony Corporation 注册商标。本项目与索尼公司无关，使用者须自行了解风险并严格遵循安全指引。
