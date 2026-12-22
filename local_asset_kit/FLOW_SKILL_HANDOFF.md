# Google Flow 全局 Skill 交接指令手册（FLOW_SKILL_HANDOFF.md）

> 本文档可直接整段投喂给你本地电脑上已搭建好的 **Google Flow 全局 Skill**，用于从零统一重制《夏末的星轨邮局》的全部 **26 张美术 + 520 条日语配音 + 23 条音频（9 BGM + 4 环境音 + 10 音效）**，并通过脚本一键导入、自动抠图、音频转码、重建 Steam 胶囊图和全量 QA 校验。

---

## 给本地 Google Flow Skill 的总指令（可直接复制发送）

```text
请读取当前项目目录下的 local_asset_kit/ 生产包，按严格依赖顺序重制《夏末的星轨邮局》全部资产，并把成品直接输出到 local_asset_kit/inbox/ 对应子目录（保持文件名与 manifest 中的 id / stem 完全一致）：

1. 必读规范文件：
   - local_asset_kit/CHARACTER_BIBLE.md（角色外貌、色值、表情规范、构图安全区与纯爱/无绿/无字硬红线）
   - local_asset_kit/manifests/art_assets_master.json（26 张美术资产，已按 flow_phase 0→3 排序，含完整 flow_prompt 与 ingredients 依赖）
   - local_asset_kit/manifests/voice_lines_master.json（520 条日语配音，含 speaker、jp_text、voice_profile_en 与每句演技指导）
   - local_asset_kit/manifests/bgm_audio_master.json（9 首 BGM + 4 条环境音 + 10 条 SFX，含 BPM、调式、时长、循环要求与 prompt）

2. 美术资产必须严格按以下 4 阶段（Ingredient 依赖链）执行：
   - Phase 0（基准锚点，3 张，最先生成并保存为 Flow Ingredients）：
     * xiayin_normal  -> local_asset_kit/inbox/sprites/xiayin_normal.png  (3:4, 纯平 #00FF00 绿幕或干净透明 RGBA)
     * ri_normal      -> local_asset_kit/inbox/sprites/ri_normal.png      (3:4, 纯平 #00FF00 绿幕或干净透明 RGBA)
     * bg_post_office_int_day -> local_asset_kit/inbox/bg/bg_post_office_int_day.png (16:9, 无人无文字)
     说明：如果想参考旧版构图，local_asset_kit/references/ 中附有现有锚点图 ref_*.png；若想彻底换用本地新画风，请直接用 Phase 0 新图作为后续所有阶段的 Ingredients！
   - Phase 1（主视觉 + 7 张事件 CG，共 8 张，16:9）：
     * 严格按每条 JSON 的 `ingredients` 字段挂载 Phase 0 的 `xiayin_normal` / `ri_normal`（双人图两者同时挂载）
     * 输出至 local_asset_kit/inbox/key_visual/key_visual_title.png 与 local_asset_kit/inbox/cg/<id>.png
     * 严守 safe_zone：主视觉左侧 1/3 留空给标题，CG 底部 26% 留给对话框
   - Phase 2（其余 7 张背景，16:9，无人无文字）：
     * bg_post_office_int_evening 必须挂载 Phase 0 的 `bg_post_office_int_day` 作为 Ingredient，严格锁定室内几何布局做黄昏重打光+点亮台灯
     * 其余 6 张背景直接按 flow_prompt 独立生成，输出至 local_asset_kit/inbox/bg/<id>.png
   - Phase 3（8 张表情差分立绘，3:4）：
     * xiayin_{happy,shy,surprised,sad} 挂载 Phase 0 `xiayin_normal`
     * ri_{happy,shy,surprised,sad} 挂载 Phase 0 `ri_normal`
     * 严格锁定服装、发型、身体姿势、构图比例和纯平 #00FF00 绿幕（或透明背景），只修改面部表情
     * 输出至 local_asset_kit/inbox/sprites/<id>.png

3. 音频与配音（如本地工作流同时支持音频/TTS）：
   - BGM（9 首）：按 bgm_audio_master.json 中 `bgm` 数组生成纯音乐（Instrumental only, no vocals），文件命名为 `<stem>.wav` 或 `<id>.wav`（支持 .wav/.mp3/.flac/.ogg/.m4a），放入 local_asset_kit/inbox/bgm/
   - 环境音（4 条）：按 `ambience` 数组生成约 35 秒可无缝循环自然声，放入 local_asset_kit/inbox/ambience/<id>.wav
   - 音效（10 条）：按 `sfx` 数组生成短促干净单次音效，放入 local_asset_kit/inbox/sfx/<id>.wav
   - 日语配音（520 条）：按 voice_lines_master.json 分角色（xiayin / ri）锁定统一声线，结合每条 `acting_direction_en` 批量导出为 `<voice_id>.wav`（支持 .wav/.mp3/.flac/.ogg/.m4a），放入 local_asset_kit/inbox/voice/

4. 每完成一批或全部完成后，运行检查与一键导入：
   - 查看进度：python3 local_asset_kit/import_local_assets.py status
   - 预检无副作用：python3 local_asset_kit/import_local_assets.py import --dry-run
   - 全量重制导入（先清旧标记再导入并做响度标准化、重建 Steam 胶囊图和全量 QA）：
     python3 local_asset_kit/import_local_assets.py import --full-reset --normalize
   - 分批增量导入（不重置已有进度）：
     python3 local_asset_kit/import_local_assets.py import --normalize
```

---

## 命名与格式速查表

| 资产类别 | 数量 | `inbox/` 子目录 | 推荐文件名 | 允许格式 | 自动转码/处理目标 |
|---|---:|---|---|---|---|
| 标题主视觉 | 1 | `inbox/key_visual/` | `key_visual_title.png` | `.png/.jpg/.jpeg/.webp` | `1920x1080` JPEG (q=92) + 自动重建 4 张 Steam 胶囊图 |
| 事件 CG | 7 | `inbox/cg/` | `<id>.png` | `.png/.jpg/.jpeg/.webp` | `1920x1080` JPEG (q=92) |
| 场景背景 | 8 | `inbox/bg/` | `<id>.png` | `.png/.jpg/.jpeg/.webp` | `1920x1080` JPEG (q=90) + 自动更新 `CREDITS_ASSETS.md` |
| 角色立绘 | 10 | `inbox/sprites/` | `<char>_<expr>.png` | `.png/.jpg/.jpeg/.webp` | 自动识别透明 RGBA 或 `#00FF00` 绿幕抠图去溢色 → `900x1200` RGBA |
| 原创 BGM | 9 | `inbox/bgm/` | `<stem>.wav` 或 `<id>.wav` | `.wav/.mp3/.flac/.ogg/.m4a/.opus` | `44100Hz` 立体声 Ogg Vorbis `-q:a 6` (`-16 LUFS`) |
| 环境音 | 4 | `inbox/ambience/` | `<id>.wav` | 同上 | `44100Hz` 立体声 Ogg Vorbis `-q:a 6` (`-20 LUFS`) |
| 剧情/UI 音效 | 10 | `inbox/sfx/` | `<id>.wav` | 同上 | `44100Hz` 立体声 Ogg Vorbis `-q:a 5` |
| 日语配音 | 520 | `inbox/voice/` | `<voice_id>.wav` | 同上 | `44100Hz` 单声道 Ogg Vorbis `-q:a 5` (`-14 LUFS`) |

---

## 常见问题排查（QA 红线）

1. **立绘报错 `NON-GREEN BG DETECTED`**：说明图片既没有透明通道，背景又不是足够纯的 `#00FF00` 绿幕。请在 Flow 中重新强调 `COMPLETELY FLAT UNIFORM SOLID PURE BRIGHT GREEN (#00FF00) CHROMA-KEY BACKGROUND`，或导出真透明 PNG 后再导入。
2. **某批立绘/背景只做好了一部分**：没关系！`import_local_assets.py` 支持分批增量导入，只处理当前 `inbox/` 里存在的有效文件，不会破坏尚未替换的现有可用资产。
3. **可选动态循环（Flow Veo）**：`art_assets_master.json` 中为 16 张 KV/CG/BG 附带了 `flow_motion_prompt` 字段，未来如果你想把标题画面或高潮 CG 升级为 `.webm` 动态背景，可直接复用该字段。
4. **验证 `CREDITS_ASSETS.md`**：只要 8 张背景全部通过本地导入脚本替换完成，脚本会自动把 `CREDITS_ASSETS.md` 更新为 **100% 原创自制背景**，自动移除旧版 Wikimedia CC-BY-SA 第三方声明。
