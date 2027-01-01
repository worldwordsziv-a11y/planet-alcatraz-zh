# 《地牢清洁工》1 & 2 简体中文汉化补丁与源码工程（Planet Alcatraz 1 & 2）

[![Release](https://img.shields.io/github/v/release/worldwordsziv-a11y/planet-alcatraz-zh?style=flat-square)](https://github.com/worldwordsziv-a11y/planet-alcatraz-zh/releases)
[![Games](https://img.shields.io/badge/Games-Planet%20Alcatraz%201%20%26%202-2EA44F?style=flat-square)](#补丁下载)
[![Target](https://img.shields.io/badge/Target-Steam%20%E4%BF%84%E8%AF%AD%E5%8E%9F%E7%89%88-0078D6?style=flat-square)](#安装必读)
[![License](https://img.shields.io/badge/License-MIT-blue?style=flat-square)](LICENSE)

> 俄罗斯经典硬核战术 RPG **《地牢清洁工》（Санитары подземелий / Planet Alcatraz）** 与续作 **《地牢清洁工 2：猎捕黑方块》（Санитары подземелий 2: Охота за Чёрным квадратом / Planet Alcatraz 2）** Steam 俄语原版全文本简体中文汉化补丁与开源工程（Gemini 指挥 GPT 制作）。
>
> 本仓库与 Releases **不包含任何原版游戏本体文件**，请支持并自行通过 Steam 购买正版游戏。

---

## 补丁下载

前往 [**Releases 页面**](https://github.com/worldwordsziv-a11y/planet-alcatraz-zh/releases/latest) 或点击下表直链下载（提供**单文件图形安装器**与**手动解压包**两种方式）：

| 游戏 | 适用版本 | 补丁版本 | 一键图形安装器（推荐） | 手动安装压缩包 |
| :--- | :--- | :---: | :--- | :--- |
| **《地牢清洁工》**（Planet Alcatraz） | Steam 俄语原版（AppID `289420`） | **v1.1.4** | [PlanetAlcatraz1-ZH-v1.1.4-Installer.exe](https://github.com/worldwordsziv-a11y/planet-alcatraz-zh/releases/download/v1.0.0/PlanetAlcatraz1-ZH-v1.1.4-Installer.exe)（1.94 MB） | [PlanetAlcatraz1-ZH-v1.1.4-Manual.zip](https://github.com/worldwordsziv-a11y/planet-alcatraz-zh/releases/download/v1.0.0/PlanetAlcatraz1-ZH-v1.1.4-Manual.zip)（1.53 MB） |
| **《地牢清洁工 2：猎捕黑方块》**（Planet Alcatraz 2） | Steam 俄语原版（AppID `389250`） | **v1.0.1** | [PlanetAlcatraz2-ZH-v1.0.1-Installer.exe](https://github.com/worldwordsziv-a11y/planet-alcatraz-zh/releases/download/v1.0.0/PlanetAlcatraz2-ZH-v1.0.1-Installer.exe)（3.32 MB） | [PlanetAlcatraz2-ZH-v1.0.1-Manual.zip](https://github.com/worldwordsziv-a11y/planet-alcatraz-zh/releases/download/v1.0.0/PlanetAlcatraz2-ZH-v1.0.1-Manual.zip)（3.17 MB） |

完整性校验值见 [SHA256SUMS.txt](SHA256SUMS.txt)。

---

## 安装必读

1. **确认游戏为 Steam 俄语原版**：在 Steam 游戏库右键对应游戏 → **属性 → 通用 → 语言**，确认已选择 **Русский（俄语）**。
2. **使用一键图形安装器（推荐）**：
   - 退出游戏，双击运行对应版本的 `*-Installer.exe`。
   - 程序会自动定位 Steam 游戏目录并校验主程序 SHA-256（`Erasers.exe` / `SP2.exe`），点击 **「安装汉化」** 即可。
   - 卸载时重新运行同一个安装器点击 **「卸载汉化」** 即可恢复纯净原版。
   - 二代 `v1.0.1` 安装器支持直接覆盖升级旧版补丁；如目录存在第三方 `d3d9.dll`（例如 ReShade），安装时会弹窗询问是否先自动备份为 `.bak`。
3. **手动安装 / Steam Deck / Linux Proton**：
   - 解压对应 `*-Manual.zip`，将 `d3d9.dll` 与 `media99.bm` 放入游戏根目录（与 `Erasers.exe` / `SP2.exe` 同级）即可。
   - Linux / Steam Deck（Proton）用户请在 Steam 游戏启动选项中加入：`WINEDLLOVERRIDES="d3d9=n,b" %command%`。
4. **输入法提示**：游玩时请将系统输入法切至**英文模式**，避免中文输入法拦截快捷键、空格战术暂停或方向控制。

---

## 两代汉化特性一览

### 一代：《地牢清洁工》（Planet Alcatraz）v1.1.4
详细说明见 [pa1/README.md](pa1/README.md)。
- **忠实还原哥布林（Goblin）俄语原版**：直接基于俄语原版完整翻译，保留俄式监狱黑话、黑色幽默、各族口音与粗犷台词。
- **全文本 100% 覆盖**：843 份文件、26,384 条原始词条（全部核心 UI/道具/任务/实体表、374 份 NPC 对话、441 份过场与战斗反射器脚本、11 份阵营喊话表及制作人员名单），经多轮独立双语精校与跨表术语统一。
- **3 张内嵌俄文 UI 贴图汉化**：`mainmenu.dds`、`startsplash.dds`、`logo_corner.dds`（原版 DXT1/DXT5 与完整 Mipmap 逐字节还原）。
- **过场 `.bik` 视频外挂中文字幕**：9 段有语音/标题视频共 **62 条**帧同步描边中文字幕（含 2 分钟哥布林真人开场导览 `1C.bik`），不重编码、不修改原视频文件。
- **无损 32 位 `d3d9.dll` 代理**：不改原版 `Erasers.exe` 与 2 GB `data.pak`，多设备隔离动态字形图集渲染（微软雅黑 + 原版西文字宽对齐，0 缺字），支持中文标点避头尾禁则与自动换行。

### 二代：《地牢清洁工 2：猎捕黑方块》（Planet Alcatraz 2）v1.0.1
详细说明见 [pa2/README.md](pa2/README.md)。
- **一二代术语严格贯通**：沿用一代全部锁定专名、阵营、武器与地名体系，双轮异构全量盲审精校并逐条裁决全部术语分歧。
- **全文本 100% 覆盖**：435 份文本文件、26,047 个可译单元格（对话、过场、战斗喊话、核心 UI/装备/任务/怪物/建筑表及制作人员名单），全部 3,271 个唯一汉字微软雅黑 **0 缺字**。
- **7 张内嵌俄文 UI 贴图汉化**：`mainmenu.dds`、`gui_char.dds`（含哥布林信件与哈特曼档案）、`startsplash.dds`、`logo_corner.dds` 及三张小游戏桌面（`minigames_21/bones/roulette.dds`），逐字节匹配原版 DXT1/DXT5 格式与 Mipmap。
- **真人开场视频 `1c.ogm` 外挂字幕**：Ogg/Theora YUV 管线实时叠绘 **37 条**时间轴中文字幕，不改原版 `.ogm` 文件。
- **无损 32 位 `d3d9.dll` 代理**：不改 `SP2.exe` 与原版 `.pak`，`v1.0.1` 进一步修复右缘标点禁则截字与属性栏 `60/60` 数值折行问题。

---

## 仓库目录结构

```text
planet-alcatraz-zh/
├── README.md                 # 系列总览与下载说明
├── CHANGELOG.md              # 两代汉化补丁版本更新日志
├── SHA256SUMS.txt            # Release 成品与补丁核心文件 SHA-256 校验清单
├── LICENSE                   # MIT 开源协议
├── pa1/                      # 《地牢清洁工》一代 v1.1.4 源码工程
│   ├── README.md             # 一代详细说明
│   ├── hook_d3d9/            # 32 位 D3D9 / CBMFont / Bink 字幕代理源码
│   ├── installer/            # 单文件 Win32 图形安装/卸载器源码
│   ├── scripts/              # 批处理安装/卸载脚本
│   ├── l10n/                 # 术语词典、视频字幕、全量中文译文与精校覆写
│   └── tools/                # 归档打包、字幕生成、UI 贴图合成与全量 QA 脚本
└── pa2/                      # 《地牢清洁工 2：猎捕黑方块》二代 v1.0.1 源码工程
    ├── README.md             # 二代详细说明
    ├── hook_d3d9/            # 32 位 D3D9 / CBMFont / OGM 字幕代理源码
    ├── installer/            # 单文件 Win32 图形安装/卸载器源码（含自动升级与事务回滚）
    ├── l10n/                 # 术语词典、视频字幕、全量中文译文与 2,630 条终版覆写
    └── tools/                # 归档打包、字体排版离线单测、UI 贴图合成与全量 QA 脚本
```

> 注：为遵守版权规范与保持仓库精简，本仓库不包含原版游戏解包文件、原始二进制贴图或编译工具链（Zig 0.13.0）。所有工具脚本均已支持相对路径与 Steam 注册表自动寻路，外人可直接按下方步骤从源码重编。

---

## 从源码构建（面向开发者）

### 环境依赖
- **Windows** + 对应游戏的 **Steam 俄语正版**（AppID `289420` / `389250`）
- **Python 3.10+**，安装依赖：`pip install -r requirements.txt`
- **Zig 0.13.0**（用于交叉编译 32 位 `d3d9.dll` 与安装器 `.exe`，加入系统 `PATH` 或通过 `ZIG` 环境变量指定 `zig.exe` 路径）

### 路径自动检测与环境变量（可选）
`pa1/tools/pa_paths.py` 与 `pa2/tools/sp2_paths.py` 会自动通过 Windows 注册表与 Steam `libraryfolders.vdf` 定位游戏目录。如需手动指定非默认路径，可设置环境变量：
- `PA1_GAME_DIR`：一代 Steam 游戏根目录（包含 `Erasers.exe`）
- `PA2_GAME_DIR`：二代 Steam 游戏根目录（包含 `SP2.exe`）
- `ZIG`：`zig.exe` 的完整路径（未设置时自动查找 `PATH` 中的 `zig`）

### 编译二代 `d3d9.dll` 与排版单测示例
```powershell
cd pa2
python tools/build_d3d9.py --strip      # 编译 32 位代理 d3d9.dll 至 pa2/dist/d3d9.dll
python tools/test_d3d9_layout.py        # 运行 32 位离线中文折行与字宽基线回归测试
```

### 重新生成视频字幕头文件
```powershell
python pa1/tools/gen_video_subs.py      # 从 pa1/l10n/video_subtitles.json 生成 pa1/hook_d3d9/pa_zh_subs_gen.h
python pa2/tools/gen_video_subs.py      # 从 pa2/l10n/video_subtitles.json 生成 pa2/hook_d3d9/sp2_zh_subs_gen.h
```

---

## 免责与许可

- 本仓库中的自研 C 源码、安装器源码、构建/质检脚本与中文翻译文本采用 [MIT License](LICENSE) 开源。
- 《Planet Alcatraz》与《Planet Alcatraz 2》游戏本体、美术、音频、视频及商标版权均归原权利人（1C / Fulqrum Publishing / Burut CT / Goblin）所有。
