# 《夏末的星轨邮局》本地资产生产包（`local_asset_kit/`）

这是一套完全跨平台（Windows / macOS / Linux）的本地重制资产生产与导入工具包，覆盖游戏全部 **569 个资产槽位**：

- **美术（26 张）**：1 张标题主视觉 + 7 张事件 CG + 8 张背景 + 10 张立绘（双女主 × 5 表情）
- **日语配音（520 条）**：518 条剧情台词 + 2 条角色档案试听
- **音频（23 条）**：9 首原创 BGM + 4 条环境音 + 10 条 UI/剧情音效

## 环境准备

- **Python 3.10+** 及依赖：`pip install pillow`
- **Node.js 18+**（运行 `tools/validate_game.mjs` 与 `tools/preview_server.mjs`）
- **FFmpeg**（用于将 `.wav/.mp3/.flac/.m4a` 自动转码为游戏所需的 `.ogg` 并执行 `--normalize` 响度标准化；若只放入已转码好的 `.ogg` 且不开 `--normalize` 也可直接导入）

## 目录结构

```text
local_asset_kit/
├── CHARACTER_BIBLE.md              # 角色外貌/服装/声线/构图安全区与纯爱红线
├── FLOW_SKILL_HANDOFF.md           # 可直接投喂给本地 Google Flow 全局 Skill 的交接指令
├── README.md                       # 本说明文档
├── import_local_assets.py          # 一键状态检查、抠图/转码导入、胶囊图重建与 QA 校验脚本
├── manifests/
│   ├── art_assets_master.json      # 26 张美术完整 JSON（含 Flow Phase 0-3 依赖与提示词）
│   ├── art_assets_checklist.csv    # Excel 可读美术对照表（UTF-8 BOM）
│   ├── voice_lines_master.json     # 520 条日语配音完整 JSON（含每句演技指导）
│   ├── voice_lines_master.csv      # Excel 可读配音表
│   ├── bgm_audio_master.json       # 9 BGM + 4 环境音 + 10 音效完整 JSON
│   └── bgm_audio_master.csv        # Excel 可读音频表
├── references/                     # 现有 4 张锚点原图副本（供构图与画风对照）
└── inbox/                          # 把本地生成好的新资产丢进对应子目录
    ├── key_visual/
    ├── cg/
    ├── bg/
    ├── sprites/
    ├── bgm/
    ├── ambience/
    ├── sfx/
    └── voice/
```

## 三步快速使用

### 第 1 步：生成资产并放入 `inbox/`
把 `local_asset_kit/FLOW_SKILL_HANDOFF.md` 中的指令交给你的本地 **Google Flow 全局 Skill**，按 Phase 0 → Phase 3 生成美术（以及配音/音乐），保持文件名与 manifest ID 一致放入 `local_asset_kit/inbox/` 对应子目录。

### 第 2 步：查看进度与预检
```bash
# 查看 569 个资产槽位的当前就绪与导入进度
python3 local_asset_kit/import_local_assets.py status

# 无副作用预检（校验图片可读取性、立绘绿幕/透明通道、音频格式与 FFmpeg）
python3 local_asset_kit/import_local_assets.py import --dry-run --normalize
```

### 第 3 步：一键导入并全量校验
```bash
# 分批增量导入（转码 + 响度标准化 + 重建 QA 图与 Steam 胶囊图 + 跑全量校验）
python3 local_asset_kit/import_local_assets.py import --normalize

# 如果是全套从零重制，推荐加 --full-reset 重置导入追踪状态，并可选 --clean-inbox 归档已导入源文件
python3 local_asset_kit/import_local_assets.py import --full-reset --normalize --clean-inbox
```

### 常用参数
| 参数 | 说明 |
|---|---|
| `--only <csv>` | 仅处理指定类别或 ID，如 `--only sprites`、`--only art`、`--only bgm,voice`、`--only cg_xiayin_bike` |
| `--bg-mode auto\|green\|alpha` | 立绘背景处理模式（默认 `auto`：自动识别真透明 RGBA 还是 `#00FF00` 绿幕抠图） |
| `--normalize` | 通过 FFmpeg 对音频做 EBU R128 响度标准化（BGM `-16 LUFS`、环境音 `-20 LUFS`、配音/UI `-14..-20 LUFS`） |
| `--clean-inbox` | 导入成功后将 `inbox/` 中的源文件安全移动到 `local_asset_kit/archive/<时间戳>/` |
| `--full-reset` | 重置 `import_state.json` 与 `tools/raw_art/native_upgrade_manifest.json` 追踪计数，适合全新统一画风重制 |
| `--no-qa` / `--no-validate` | 批量分批导入时跳过 QA 图重建或全量脚本校验以节省时间（最后一批请不加） |

## 本地试玩与验证

```bash
# 全量自动化校验（0 错误 / 0 警告为通过）
node tools/validate_game.mjs

# 启动支持 .ogg 分段传输的 HTTP/1.1 本地预览服务（端口 8765）
node tools/preview_server.mjs 8765
```
启动后在浏览器打开 `http://127.0.0.1:8765` 即可试玩完整游戏，或查看 `tools/raw_art/` 下的 `cg_qa_sheet.png`、`bg_qa_sheet.png`、`sprites_qa_check.png` 与 `capsules_qa_sheet.png` 核验所有重制资产效果。
