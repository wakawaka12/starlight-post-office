# 《夏末的星轨邮局》 / Starlight Post Office at Summer's End

一款 Steam 发行规格的 **100% 纯爱治愈系海岸视觉小说**（零 NTR、全女主日语配音、约 6.7 万汉字 / 4.2 小时全语音流程）。

界面与视觉系统采用 **Warm Japanese Coastal Stationery & Twilight Glass** 语言（温润象牙纸白 `#F8F3E8`、星夜暮光玻璃 `#0E1626`、古铜金细线 `#D4AF6A`、林夏音珊瑚暮霞 `#E87A5D`、白川璃星光鸢尾蓝 `#6B8FD4`），零外部 CDN 依赖，可完全离线运行。

---

## 快速启动

### 1. 浏览器本地试玩（推荐）
```bash
./play.sh
```
默认会在 `http://127.0.0.1:8765/index.html` 启动静态服务并尝试打开浏览器。

也可自定义端口：
```bash
PORT=9000 ./play.sh
```

> 请勿直接双击 `game/index.html`（`file://` 协议会阻止 ES Modules、Canvas 截图与 WebAudio 频谱采样）。

### 2. Electron 桌面版 / Steam 打包
```bash
cd desktop
npm install
npm start
```
打包多平台安装包：
```bash
npm run dist:win     # Windows NSIS + ZIP
npm run dist:mac     # macOS DMG + ZIP
npm run dist:linux   # Linux AppImage + tar.gz
```
`desktop/main.js` 内置了随机端口本地 HTTP 服务（仅绑定 `127.0.0.1`），并包含安全的 `steamworks.js` 初始化回退逻辑：未安装 Steam 客户端或未安装可选依赖时会自动降级至独立离线模式，不影响任何功能。

---

## 快捷键一览

| 按键 | 功能 |
| --- | --- |
| `Space` / `Enter` / 左键 | 推进对白 / 立刻补完当前打字机文本 |
| `1` – `9` | 快捷选择剧情分支选项 |
| `V` | 重听当前句日语配音 |
| `L` / 滚轮上滑 | 打开剧情回顾（支持逐句重听配音） |
| `A` | 开关自动播放（**等待文字与日语配音全部完成后**再计时翻页） |
| 按住 `Ctrl` | 临时快进 |
| `F5` / `F9` | 快速存档 / 快速读档 |
| `H` / 右键 | 隐藏 / 显示对话界面 |
| `F11` | 切换全屏剧场模式 |
| `Esc` | 关闭当前弹窗 / 大图 / 跳过片尾字幕 / 打开设置 |

---

## 目录结构

```text
starlight-post-office/
├── play.sh                            # 本地 Python HTTP 启动器 (端口 8765)
├── README.md                          # 项目说明与开发指南
├── game/
│   ├── index.html                     # 16:9 海岸剧场主页面
│   ├── css/
│   │   ├── tokens.css                 # 设计令牌、字体与 16:9 流体比例单位
│   │   ├── engine.css                 # 片头、标题画面、舞台、对话框、字幕与结局
│   │   └── menus.css                  # 存读档、画廊、档案、音乐室、成就、流程图与设置
│   ├── js/
│   │   ├── main.js                    # 启动引导与全局键盘/鼠标绑定
│   │   ├── engine.js                  # VN 引擎核心（完整支持全部 18 种 DSL 指令）
│   │   ├── ui.js                      # 商业级 UI 控制器与全部 7 个功能弹窗
│   │   ├── audio.js                   # 双轨淡入淡出 BGM/环境音 + SFX 池 + 日语配音 + 频谱分析
│   │   ├── effects.js                 # Canvas 粒子系统（9 种天气与星光预设）
│   │   ├── storage.js                 # 18 槽存读档、自动/快存、元数据解锁与 JSON 导入导出
│   │   ├── achievements.js            # 12 项 Steam 成就管理与弹窗队列
│   │   ├── state.js                   # 运行态快照与默认设置
│   │   └── data/
│   │       ├── manifest.js            # 角色、立绘、背景、CG、音频、章节与成就总表
│   │       ├── script_prologue.js     # 序章剧本
│   │       ├── script_common.js       # 共通线剧本
│   │       ├── script_xiayin.js       # 林夏音个人线剧本
│   │       ├── script_ri.js           # 白川璃个人线剧本
│   │       └── script_endings.js      # 普通结局与隐藏终章剧本
│   └── assets/                        # 图片与 .ogg 音频资源
└── desktop/
    ├── package.json                   # Electron & electron-builder 配置
    ├── main.js                        # 本地安全 HTTP 服务 + IPC + Steamworks 适配
    ├── preload.js                     # contextBridge 安全桥接 (window.steamBridge)
    └── steam/
        ├── achievements_schema.json   # Steam 12 项成就中/日/英元数据
        └── steam_store_copy.md        # Steam 中英双语商店页文案
```

---

## 引擎特性

- **全部 18 种脚本 DSL 指令**：`chapter`、`bg`、`cg`、`cg_clear`、`char`、`char_hide`、`bgm`、`ambience`、`sfx`、`particles`、`fx`、`say`、`choice`（含条件锁定与内联 `lines`）、`set`、`affection`、`achievement`、`jump`、`ending`。
- **双语配音体验**：默认开启日文原声双语字幕，支持独立开关林夏音 / 白川璃配音、切换对白中断选项与动画 3 柱声波指示器。
- **实时 16:9 Canvas 缩略图**：每次存档均自动将当前背景/CG 与站立立绘合成至离屏 Canvas 生成 JPEG 缩略图。
- **画廊与角色档案**：7 张事件 CG + 主视觉大图灯箱（支持方向键切换）；角色档案室支持 5 差分表情实时预览与语音试听。
- **9 轨音乐鉴赏室**：附作曲家手记、BPM/调性信息，以及基于 WebAudio `AnalyserNode` 的实时频谱柱（带优雅平滑回退）。
- **审阅便利开关**：在「系统设置 → 显示与文本」中提供 `解锁全章节预览 (审阅模式)`，方便随时通过章节流程图跳转体验任意路线。

---

## 质量校验与工程导出

```bash
# 运行自动化剧本与资源 QA 校验（标签可达性、CG/BGM/结局/成就覆盖、零 NTR 检测）
node tools/validate_game.mjs

# 一键无损导出为 WebGAL Terre Steam Edition 工程
node tools/export_webgal.mjs
```
