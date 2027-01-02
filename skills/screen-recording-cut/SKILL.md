---
name: screen-recording-cut
description: |
  录屏/口播类长视频的剪辑流水线：ASR 识别字幕（Fun-ASR-Nano-2512 首选）→ 字幕校对（禁整句重写 + raw→patched 差分门禁）→ 按口播剪到最短 → 词级完整性审计（补回漏剪）→ 帧精确分段渲染 + 烧字幕 → 成片复听门禁（成片音轨重跑 Fun-ASR-Nano，对照字幕时间轴，零白名单，少 1 个字也算漏）→ 质检（ASS 时间/抽帧）→ 真机展示审计与补拍清单。
  核心方法：口播驱动的最短剪辑(空档 ≤0.3s)+「加回菜单」、词级覆盖率审计与 RAW_ADD 补回、
  二轮紧剪（50ms RMS 能量紧剪 tighten_energy.py 唯一路线 → 再剪 → FunASR 重识别 → 字幕重定时/空隙闭合）、帧精确分段渲染（每段独立编码 + PCM 拼接，不做整体缩放）、
  ASS 烧录样式（默认底部居中，108px 摄像头版）、NVENC/CPU 双路径与 OBS 抢编码器、按「有没有真机展示」而不是「文字有没有被裁」判断要不要补拍。
  **ASR 口径（2026-12-13）：只用 FunASR，Fun-ASR-Nano-2512 首选，paraformer-zh + 热词仅作第二证据源（2026-12-16 起兼作字幕重定时的字符时间锚点）；不单独跑 VAD（会卡机），不用 Whisper 长跑（Whisper 仅备选/短片段兜底）；Kaggle FireRed 留给没有本地 GPU 或长片一条龙。**
  字幕校对禁 whole-cue replace：最小替换 + assert 命中 1 条 + 备份，改完过 raw_patched_diff_gate.py。
  成片复听门禁（2026-12-15 用户要求「剪辑后 再一次 funasr，对比字幕时间轴是否缺失，只要时间轴少了就是漏了」）：无白名单，ASR 有字幕没有 ≥1 字 / 任一 ASR 字未被字幕覆盖 / 字幕空隙有语音 → FAIL；仅词序对调不算缺失。
  字幕重定时锚点（2026-12-16）：Fun-ASR-Nano 在紧剪音频上字级时间近似均匀（~200ms/字）不跟停顿，重定时必须用 Paraformer-zh 字符时间 + 50ms RMS 能量停顿核对（retime_para.py / sync_diag_para.py）；门禁 PASS 只证明不漏字、不证明字幕跟声音同步。
  边栏固定 SVG 人物：角色只画一次（固定形象）+ 剧情节拍状态机 + PNG 序列 overlay（围城6 实装）。
  交付封面按 16:9 / 4:3 / 9:16 三比例各出一张（HyperFrames snapshot + AI 背景），投抖音主页另加 3:4。
  实拍/开箱/产品类封面：AI 版（Codex + 真帧参考）与成片真帧排版版（real_frame_covers.py）两版全出、给用户选（2026-12-25 拓竹 A1：只出 AI 棚拍版被用户否「不真实」）。
  手机 VFR 源片（2026-12-25）：CFR 必须按时间戳重采样（-vf fps=30），不能按帧序号搬（PTS 漂移会让整段画面晚 1–2 帧）；编码/封装统一加 -bf 0 免 edit-list 依赖；vfr_sync_check.py pts|frames|audio 验收音画同步。
  片尾链接卡（2026-12-27 用户要求）：口播/片中提到的链接一律在片尾以「链接地址 + 二维码 + 怎么用 1–3 步」单独给观众（scripts/end_link_card.py，§16）。
  音画同源（2026-12-27 用户纠正）：带摄像头画中画的口播录屏不得把口播画面换成源片别处的 B-roll——每段画面必须是该段语音在源片同一时刻的画面（v == a，右下角人物口型对得上）；源片自己的屏幕内容（搜索框/聊天记录）就是对应画面，不要替它换；交付前逐帧校验 offset 0 最优（含 PiP 裁图，§4.4）。
  隐私打码与 OCR 回扫（2026-12-28）：用户要求给手机号 / 工号 / 账号等打码时走 §17——遮挡做在源片阶段（整幅不透明 drawbox，滑出半截的残字/过渡帧 OCR 读不出，必须留整条版式余量）→ `src_redacted.mp4` → 打码后全帧 OCR 回扫门禁（`verify_redaction.py`：敏感窗口 kept 帧 missing 0 + PHONE/ID 命中 0 + 同行合框 0 命中才 PASS）。OCR 首选 **rapidocr 3.10.1 + PP-OCRv6 small ONNX**（CPU，5 进程 × 2 线程，独立 venv；`ocr_engine.py` / `ocr_dense.py`）；旧栈 rapidocr_onnxruntime（PP-OCRv4）仅回退；VLM 会编造号码，绝不可当门禁。
  素材朝向（2026-12-30 用户定「记住所有都是正对观看者」）：任何成片 / 封面 / 抽帧里每段素材一律按拍摄时的自然正向**正对观众**（俯拍桌面时手从画面下方伸入、物体上印刷文字正向可读、同片多段同向）；rotation / display matrix 元数据可能是错的（PCB 共地 rotation=90、换个电池 rotation=−90 两例），用 `-noautorotate` 存储帧验真实朝向（手臂方向 + 多个印刷文字 + 与另一段同向 + `orient_sweep.py` 全时间线扫描）；存储帧是原生横屏就 1920×1080 满幅，别造竖窗 / 模糊底（§1 素材朝向核对）。
  二轮紧剪与字幕同步验收（2027-01-02 用户连续纠偏）：空档验收看声音 50ms RMS 停顿、不看字幕间隙（前条字幕会盖住停顿）；tighten_energy 先过底噪分位自测；打字声（峰值 −8～−15dB）能量与 fsmn-vad 都切不掉，且 Paraformer 会把键盘连击幻觉成假字——禁用 Paraformer 复核删段补回，走字幕子簇跨度保留 cut_nonspeech_by_subs.py（§4.2.7）；字幕偏晚验收用独立短窗 Nano CTC 跑 sync_diag_para.py --ctc-json ... --gate（retime_para 同源的 first-char-start 是自证指标；retime_para 已加局部窗口约束与零重叠兜底）；紧剪后加反向保留门禁 check_keep_coverage.py（§4.3）。
  含踩坑：ASS 厘秒 vs 毫秒导致整片字幕错位、`no_speech_threshold` 过滤掉整段真口播、cue 跨剪辑缺口被丢掉、TaskStop 杀不掉 ffmpeg 孙进程、
  filter_complex 必须解码整条源片所以中途长时间不出帧是正常的、ASS 路径冒号转义、`\b` 对中文无效。
  Triggers: "剪辑", "剪视频", "剪一下", "录屏剪辑", "口播", "识别字幕", "烧字幕", "字幕时间", "ASR",
  "FunASR", "funasr", "Paraformer", "Fun-ASR-Nano", "本地转写", "GPU 转写", "Whisper", "whisper",
  "剪辑报告", "补拍", "重拍", "要不要重录", "视频太长", "空白时间", "紧凑版", "口播剪到最短",
  "补回", "漏字", "漏听", "完整性", "少了一句", "听漏", "字幕居中", "居中对齐", "字幕偏移", "音画不同步", "帧精确",
  "字幕对不上", "空隙太大", "空的间隔", "空档太大", "还能再紧", "剪得不够紧", "字幕空隙", "重定时", "重识别", "二轮紧剪", "再紧一点",
  "键盘声", "打字声", "键盘打字录进去", "没说话的地方", "字幕偏晚", "字幕晚了", "字幕错位", "空档大",
  "字幕校对", "校对", "复听", "复听门禁", "时间轴", "时间轴缺失", "漏了", "口吃", "词序对调", "cut_asr_timeline_check", "raw_patched_diff_gate",
  "进度条", "章节进度条", "chapter bar", "底部进度条",
  "SVG 人物", "边栏人物", "剧情人物", "固定形象", "人物叠加", "围城",
  "封面", "三比例封面", "抖音主页封面", "3:4 封面", "真帧封面", "封面不真实", "开箱", "开箱视频",
  "VFR", "时间戳漂移", "PTS", "音画同步", "音画同源", "口型", "画中画", "声音对不上", "音画解耦",
  "朝向", "旋转", "rotation", "正对", "正对我", "正对观看者", "正对观众", "侧着", "侧倒", "转过来", "autorotate", "displaymatrix", "竖窗", "手机素材朝向",
  "链接", "二维码", "片尾链接", "链接卡", "扫码", "QR", "怎么去弄", "片尾加链接",
  "打码", "打马赛克", "手机号", "手机号打码", "工号", "隐私", "脱敏", "遮挡", "个人信息",
  "OCR", "ocr", "rapidocr", "PP-OCRv6", "回扫", "打码回扫", "ocr_dense", "verify_redaction",
  "screen recording", "cut video", "burn subtitles".
agent_created: true
---

# 录屏 / 口播长视频剪辑

适用：几十分钟的 4K 录屏（屏幕 + 摄像头画中画），靠说话推进的长视频。目标是压到十几分钟、字幕烧进画面。
不适用：从零做视频（用 hyperframes）、复刻别人的成片（用 reverse-any-video）。
手机实拍原声片（开箱 / 装机 / 评测类，基本无旁白）同样走本技能：§1 素材核对（VFR 量 PTS 漂移）、§5.1（`-vf fps=30` 转 CFR + `-bf 0`）、§6.4（音画同步复核）、§9 响度、§11 章节条、§13 第 8 条（AI 版 + 真帧版双版封面，给用户选）。

## 第 0 步：先起 ASR，再做其它（2026-12-20 用户要求）

**接到剪辑任务后第一件事就是启动 FunASR 转写**（抽 16k wav → 后台跑 `nano_transcribe.py`，日志重定向到文件），**不要**先做长时间抽帧、勘察、环境检查才启动。转写是前期最耗时的一步（2026-12-20 实测 66 分钟源片 Nano 345 s、约 6 分钟），必须最先跑起来与抽帧/勘察/读报告并行，加快整体速度。

```powershell
New-Item -ItemType Directory -Force asr | Out-Null   # asr/ 目录要先建好，nano_transcribe.py 不会自动建
ffmpeg -y -v error -i input.mp4 -vn -ac 1 -ar 16000 -c:a pcm_s16le asr/source_16k.wav
# 用 run_in_background 后台跑（命令末尾重定向到日志）；完成后会收到通知，stdout 有 flush，可 tail asr/nano.log 看进度
python scripts/nano_transcribe.py --src asr/source_16k.wav --out nano.json --srt lecture.srt --device cuda:0 > asr/nano.log 2>&1
```

## 开工前只问标题（2026-12-20 用户要求）

**只问用户两样：章节标题 + 视频标题。** 别的都别问——交付形态（默认紧剪 + 烧字幕 + 单独 SRT + 章节条 + 四比例封面）、有没有要整段丢掉的、重拍判据（默认「有没有真机展示」，见第 7 步）都由剪辑者按默认口径自己定；有疑问在出片报告/加回菜单里说明，不要拿这些去问用户（2026-12-20 用户原话「你只需要问我章节和标题名」）。

**章节标题与视频标题由用户拍板（2026-12-20 用户要求）**：分几章、每章标题，以及成片视频标题（= 封面主标题 = 成片名 = 会话标题的同一套文案），都由剪辑者先按内容拟好候选、列给用户选/改，**用户确认之前不烧章节条、不出封面、不定成片名**。不要自己拍板（红楼梦42-43 自己定了 6 章标题与「攒金庆寿，撮土为香／红楼梦42-43回」，被用户当场纠正）。用户可能在 Other 里直接写自己的主标题（如红楼梦44「凤姐戴绿帽，其假看官瞧」）——主标题照用原话；**视频标题照例带斜杠回数后缀「／红楼梦N回」**（2026-12-20 用户：「标题后面照例是斜杠红楼梦几回」；N 按实际讲授范围核验，见 §15）。细则见 §11、§15。

## 流程总览

| 步 | 做什么 | 产物 |
|---|---|---|
| 0 | **先起 ASR**（后台跑 Fun-ASR-Nano，等待期间并行做素材勘察/抽帧） | `nano.json` / `lecture.srt` |
| 1 | 素材核对（手机/相机：`-noautorotate` 存储帧验朝向「正对观看者」§1；VFR 先跑 `vfr_sync_check.py pts` 量 PTS 漂移 §6.4） | 时长/分辨率/帧率/音轨/PTS 偏差/真实朝向 |
| 1.5 | **隐私打码 + OCR 回扫（§17，手机号 / 工号 / 账号 / 关键词句 / 人名 / 坐标等）**：敏感窗口 OCR 定位（大批量先 `extract_verify_frames.py` 一次抽 JPG 再 OCR）→ 定遮挡框（`t=fill` 不透明、底色随背景色、宁多勿漏留版式余量）→ `render_redaction.py` 重渲 `src_redacted.mp4` → 打码后像素 OCR 回扫门禁（`verify_redaction.py` 支持手机号或 `--target-words` / `--target-regex`，`missing=0` + 单框/同行合框全 0 + `--expect-eng v6small` 才 PASS） | `plan/redact_plan.json` / `src_redacted.mp4` / `redact/verify_report.txt` |
| 2 | ASR 识别字幕（**Fun-ASR-Nano-2512 必须首选**；Paraformer+热词 / Whisper 仅备选；**不单独跑 VAD**） | `lecture.srt` |
| 3 | 术语 + 口误 + 他/她指代纠错（三轮 + 独立审校）→ **raw→patched 差分门禁（3.2）** | `lecture.patched.srt` |
| 4 | 按口播生成剪辑表 | `segments.json` / `edited.srt` |
| 4.5 | 词级完整性审计 → 补回（4.1） | `audit_words.json` / 加回区间 |
| 4.6 | 二轮紧剪：先测底噪再跑 50ms RMS 能量紧剪（4.2.2，阈值高于底噪；验收看声音停顿 ≥0.4s=0，不看字幕间隙）；有键盘打字声走字幕子簇跨度保留（4.2.7）；再剪 → FunASR 重识别 → 字幕平移（4.2.4 只删非口播间隙首选 `map_srt_through_plan.py` 或 `retime_para`）→ 独立 CTC 同步门禁 + 反向保留门禁；不跑独立 VAD | `segments.round3.json` / 重定时 SRT |
| 4.8 | **问用户定标题**（§11 / §15）：章节标题（分几章 + 各章名整套方案）与视频标题（2–4 个候选）先拟给用户选，用户确认后才烧章节条 / 出封面 / 定成片名 | 用户确认的标题 |
| 5 | 定稿字幕 `srt_lint.py`（0 error）+ 帧精确分段渲染 + 烧字幕（**先做 4.3.1 门禁预演**：最终音频链只处理音频 → Nano → 字幕定稿，再一次性烧录） | `xxx.mp4` |
| 5.5 | **成片复听门禁（4.3，硬门槛，零白名单）**：成片音轨重跑 Fun-ASR-Nano → 对照字幕查缺失/时间轴 → PASS 才可交付；烧后 16k wav md5 与 4.3.1 预演一致可复用同一份 Nano JSON；insert 字按 4.3.2 裁决 | `cut_nano.json` / `cut_timeline_check.txt` |
| 6 | 质检：ASS 时间校验 + 抽帧（6.1–6.3）；VFR 手机源片或用户报「音画不同步」→ `vfr_sync_check.py frames + audio`（6.4） | 验收过的成片 |
| 7 | 真机展示审计 → 补拍清单 | `重拍清单.md` |
| 8 | 动效增强版（按需）：AI 编导出方案 → ASS 叠加 → 抽帧验收 | `effects.ass` / 动效版 |
| 9 | 交付封面（§13）：16:9 / 4:3 / 9:16（抖音主页另加 3:4），ChatGPT 直出或 HyperFrames；**实拍/开箱/产品类按第 8 条 AI 版 + 真帧版两版全出给用户选** | 四张封面 × 两版 |
| 9.5 | **片尾链接卡（§16，2026-12-27 用户要求）**：口播/片中提到的链接 → 片尾卡：链接地址（可复制）+ 二维码 + 怎么用 1–3 步；`end_link_card.py` 出 4K PNG，烧录 pass 里 `tpad + overlay + apad` 叠加，成片时长顺延卡片秒数 | `plan/endcard_*.png` / 带片尾卡的成片 |
| 10 | 用户确认标题后自动同步（§15）：会话标题 / 成片名 / 封面主标题同一套文案 | 定稿标题 |

---

## 1. 素材核对

```powershell
ffprobe -v error -show_entries format=duration,size,bit_rate -show_entries stream=codec_name,width,height,r_frame_rate,channels -of default=nw=1 input.mp4
```

顺手确认：有没有第二路音轨、是不是 VFR、音轨是否从 0 开始。

**手机 / 相机素材是 VFR：必须量 PTS 漂移（2026-12-25 拓竹 A1 开箱，用户报「感觉有点音画不同步」）**：

```powershell
python scripts/vfr_sync_check.py pts --raw input.mp4
```

标称 30 fps（`r_frame_rate=30/1`、相机 tag `capture.fps=30`、`avg_frame_rate` 30.00）**不代表** PTS 落在 k/30 网格上。实测红米 K80 的 HEVC 1080p 素材（90 kHz tick 逐帧 stts）：前 4 分钟 90% 恰为 3000 tick（另有 ±150 tick 抖动对抵消）；**4:02.75（k=7282）一帧拉长到 48.9 ms 后，接下来 3109 帧走 2998/2999 tick/帧（33.311 ms ≈ 30.017 fps）**，104 s 累计 −48 ms；随后回到 3000 tick/帧但相位不归零、停在 −41.16 ms（有口播的 a_heavy 段正落在这一段），最低 −55.0 ms。脚本末尾的 `index-identity test` 直接给出「按帧序号搬会错多少帧」：该片 12077 槽中 3369 槽会取错源帧（最多 1.65 帧）；同机同设置的 B、C 两段 0 槽、判定 OK。峰谷 ±10 ms 以内的单帧抖动（B/C 有）仍在半帧带内，序号搬运碰巧同帧，但转换一律用时间戳法（§5.1）。

**素材朝向核对（必做，2026-12-30 用户定「记住所有都是正对观看者」）**：

用户对方向只有一条要求：**所有素材一律正对观看者**。成片画布可以横可以竖，但画面里的世界必须是拍摄时的自然视角：俯拍时上远下近、人的手臂 / 身体从画面下方伸入、物体上印刷文字（电池标签、logo、丝印、屏幕 UI）正向可读、同一片里多段素材同向。素材侧躺 / 倒立 / 被自动旋转 90° 都算错。

- **rotation / display matrix 元数据可能是错的**（两例同一坑）：2026-12-27 PCB 共地片 A 段带 rotation=90、2026-12-30 换个电池拆机片 A 段带 rotation=−90——两段**存储帧本来都是自然横屏**，ffmpeg / 播放器默认 autorotate 反而把场景转侧 90°，结果竖屏成片、横屏「居中竖窗 + 模糊底」成片都被用户退回：「横屏的 不要竖屏」「正对我」「正常人看电脑视频难道要侧着头」「要正对我」「记住所有都是正对观看者」。
- **方向以存储帧为准**，`ffprobe` 的 rotation / side data 只作参考：

```powershell
ffprobe -v error -select_streams v:0 -show_entries stream=width,height:stream_side_data=rotation -of default=nw=1 raw.mp4
ffmpeg -y -v error -noautorotate -ss 30 -i raw.mp4 -frames:v 1 -vf scale=320:-2 orient_stored_30.jpg   # 存储帧（真实朝向）
ffmpeg -y -v error -ss 30 -i raw.mp4 -frames:v 1 -vf scale=-2:320 orient_auto_30.jpg                    # 自动旋转后（对照）
```

- **四样一起看，别只信单个文字**：① 人的手臂 / 身体从哪边进 ② **多个**实物印刷文字读向（电池标签、机身 logo、桌上显示器时钟…）③ 与同场景另一段素材是否同向 ④ 全时间线扫描确认无中途翻转（`scripts/orient_sweep.py`：每 30 s 一帧 + 每个保留片段中点一帧，出带标签接触表逐张看）。换个电池里手机侧躺在桌上，realme 开机 logo 在 autorotate 竖帧里恰好正立，据此把 A 误判成竖拍；看手臂从下方进入 + 电池「艾比克 BLP887 充电限制电压 4.40V CE」+ 显示器时钟「21:07」正向才定案。
- **判出元数据错** → CFR 重建（§5.1 命令）与之后所有读取一律 `-noautorotate`；存储帧是原生横屏 → 成片各段都按 1920×1080 原生满幅渲染（两端都不加滤镜、不裁、不旋转、无窗口 / 模糊底）；存储帧确实是竖拍时才做竖窗 / 模糊底填充。
- **用户说「横屏」「正对我」「正对观看者」时**先怀疑素材朝向判错了，而不是换画布 / 加窗。方向被否一次后要重新验证素材真实朝向，别只改画布。只换画面布景时音频链可逐字节不变（母版音频 md5 相同就复用同一份门禁 JSON），但响度 / 漂移 / 复听门禁 / VFR 帧映射仍要在新成片上重测。
- **封面真帧、抽帧验收图**也从自然朝向的源帧取（不要从 autorotate 的侧倒画面裁）；交付前抽帧（含用户截图时刻）逐张目检每段画面正向。

## 2. 字幕识别（Fun-ASR-Nano-2512 必须首选；Paraformer/Whisper 仅备选）

**路线优先级（2026-12 用户明确要求：Nano 是最好的，必须优先用）：**

1. **Fun-ASR-Nano-2512（默认主路线，必须首选）**——FunASR 旗舰 0.8B；文本最完整、术语最准、标点最全。**每一部片子都先跑它**：`nano_transcribe.py`（2.3）已支持 61 分钟级长音频（FunASR 内置切块 + 字级时间戳合并），直接一条命令出 JSON + SRT。
2. **paraformer-zh + fsmn-vad + ct-punc + 热词**——只作备选：Nano 环境不可用时兜底，或需要第二套字符时间与 Nano 交叉核对字幕边界。
3. **Whisper large-v3**——仅备选/交叉核对（Nano 环境不可用、或需要更密的词级时间时）；会吞虚词、数字型号转中文。
4. **FireRedASR2S（Kaggle）**——没有本地 GPU 或要一条龙处理长片时用；标点好，但术语不可靠。

> **2026-12-13 用户口径：转写/复听/紧剪只用 FunASR，不单独跑 VAD，不用 Whisper 长跑。** `fsmn-vad` 只在 `nano_transcribe.py` 内部做切块步骤，**不要**另行运行独立 VAD（技能已不保留 VAD 二轮路线与脚本，别再写 `vad_json.py`）（实测会把电脑卡死；用户原话「VAD 会让电脑卡，funasr 不够吗」「funasr 比 vad 还省」）。**不要**用 Whisper large-v3 做全片/大段审计（CPU 上 13 个 45s 片段 20 分钟没跑完、GPU 又被占满拖住 4K 渲染）；Whisper 只在 Nano 环境不可用或确需短片段词级时间兜底时、小范围 GPU 使用。并行审校/校对子代理只做纯文本审计，**禁止自行启动 whisper/funasr/vad**。

> RK3399 接线句实测（6 路）：「接线端子 / 转接连接一下 / 插到这个位置」——Fun-ASR-Nano 全对且标点最完整；Whisper large-v3 与带热词 Paraformer 也对；FireRed「节点单词」、SenseVoice「机械端子」、无热词 Paraformer「机线端子」均错。Nano 的 CTC 字级时间比 Whisper 系统性晚 0.3–0.5s。

### 2.1 Kaggle FireRed（无本地 GPU / 长片备选）

用 `kaggle-kernel-runner` 技能推 kernel，模型走 FireRedASR2S 四段式（Kaggle 远端 GPU 管线内部步骤，不在本机跑 VAD）：
**FireRedVAD（切语音段）→ FireRedASR2-AED（识别）→ FireRedLID（语种）→ FireRedPunc（标点）**。

- 中文长录音识别质量明显好于 whisper 系，标点可直接用。
- **copy-kernel 技巧**：`kernel_sources` 挂别人的公开 kernel，只把自己的 notebook 推上去，避免把几十 G 的工作目录打成 dataset。
- 一次跑完拿 SRT；时间戳来自 VAD 分段，句间空隙偏保守（会把停顿算进句子），后面剪的时候以句子边界为准即可。

### 2.2 本地 FunASR（GPU，不上传素材）

素材不方便上传、或要快速迭代时，用本机 FunASR：`paraformer-zh`（中文识别）+ `fsmn-vad`（切语音段）+ `ct-punc`（补标点）。

```powershell
pip install -U funasr
# CUDA 版必须显式钉版本：机器上已有 2.11.0+cpu 时，torch==2.11.0 会被满足，pip 直接跳过
pip install torch==2.11.0+cu126 torchaudio==2.11.0+cu126 --index-url https://download.pytorch.org/whl/cu126
python -c "import torch; print(torch.__version__, torch.cuda.is_available())"   # 要 +cu126 / True
```

```powershell
python scripts/funasr_transcribe.py --src input.mp4 --out funasr.json --srt lecture.srt `
  --device cuda:0 --hotword "张三 STM32H743 红外模块"
```

- 模型首次运行从 ModelScope 自动下载并缓存；`disable_update=True` 防止联网自检拖慢启动。
- 输出 JSON：`text` + `timestamp`（**非标点字符**的字级毫秒时间戳）。标点由 `ct-punc` 生成、没有时间戳；对时间轴时只数非标点字符，不要按字符串下标。长音频末尾可能缺**几十个字**的时间戳：先算 `非标点字数 − len(timestamp)`，>20 就不要拿它做重定时（4.2.3 改用 Whisper 词级兜底）；`funasr_transcribe.py` 只按最后一个时间戳收尾，对出 SRT 够用，对重定时会把末尾几条字幕压成 0.02s/负时长。
- `--hotword` 传空格分隔的人名/术语，专名错字明显减少。
- `--srt` 直接出字幕：按句末标点断句、逗号优先切到 ≤42 字，**句内停顿 >2s 自动断开**（`--pause-split`，0 关闭）；短于 0.6s 的 cue 拉到 0.6s。
- `--start/--end` 只转一段做冒烟测试；同时出 SRT 时会把 start 偏移加回原片时间轴。
- 实测（RTX 3050 8GB，torch 2.11.0+cu126，funasr 1.4.29）：2 分钟片段 2.8s、5 分钟片段 15.3s（约 20× 实时），显存 3.7–5.3GB；同一 40 分钟源片在 CPU 上（funasr 1.4.16）要 221.9s。
- 定位：**FunASR 主转写路线**（先用它出文本；Whisper 仅备选交叉核对）。字幕时间轴优先用这里的字符级时间戳；三源不一致处就是术语纠错重点。

### 2.3 FunASR 旗舰：Fun-ASR-Nano-2512（默认主路线，必须首选）

`paraformer-zh` 只是轻量款。FunASR 当前开源旗舰是 **Fun-ASR-Nano-2512**（0.8B，2025-12，SenseVoice 编码器 + Qwen3-0.6B 解码器；更强的 7.7B Fun-ASR 闭源）。**除非 Nano 环境不可用，每部片子都必须先用它转写。**

```powershell
# 长音频（几十分钟）一条命令：FunASR 内置切块 -> <=30s 分块 -> Nano -> 合并字级时间戳
python scripts/nano_transcribe.py --src input.mp4 --out nano.json --srt lecture.srt --device cuda:0
```

```python
r = AutoModel(model="FunAudioLLM/Fun-ASR-Nano-2512", device="cuda:0",
              disable_update=True, disable_pbar=True).generate(input="clip.wav")[0]
# 输出：text（带标点）/ text_tn / timestamps（与 text 逐字对齐，秒）/ ctc_timestamps
```

- 依赖：transformers ≥5（要能 `from transformers import Qwen3ForCausalLM`）；**torchvision 必须与 torch 对齐**（torch 2.11 → torchvision 0.26.0+cu126），否则 `operator torchvision::nms does not exist` 会连带 Qwen3 导入失败。本机已验证可用：torch 2.11.0+cu126 / torchvision 0.26.0+cu126 / transformers 5.1.0 / funasr 1.4.29。
- 实测（RTX 3050 8GB）：27s 片段 12.7s、10s 片段 4.7s；显存 ~3GB，模型加载 ~85s。每次启动都要重载模型（~84 s）：一部片子通常要跑 2–4 次 Nano（源片、母版、成片预演/复听），用 4.3.1 预演把成片侧压到一次，能省一轮加载 + 数分钟转写（2026-12-20 实测，耗时均已含加载：66 分钟源片 94 块 345 s、8 分钟成片 21 块 193 s；首次运行还含模型下载，源片那次加载 199.7 s）。
- 长音频实测（RTX 3050 8GB，2026-12-15）：23:20 成片音轨 1400.28s → 59 块，模型加载 93.2s，总耗时 337.3s（约 5.6 分钟；块均 4.1s，约 5.7× 实时）；90 分钟源片 167 块约 13 分钟。所以「成片复听门禁」（4.3）每条片子重跑一次 Nano 是几分钟级的可承受成本，不要省这一步。
- `timestamps` 与 `text` 逐字对齐（含标点，标点不给时间）；`nano_transcribe.py` 只保留非标点字、写成下游通用的 `[[start_ms, end_ms], ...]`。
- 输出带字级 CTC 时间戳，但比实际发音系统性偏晚 **0.3–0.5s**：字幕边界如仍不准，再用 Paraformer+热词（2.2）的字符时间交叉核对；只有 Paraformer 也不可用时才退回 Whisper 词级时间戳。
- **Nano 字级时间不能当重定时锚点**（2026-12-16 实测）：在紧剪后的连续口播音频上，Nano 的字级时间近似均匀（约 200ms/字，字时长 184–217ms，164s 音频里仅 4 处 >50ms 间隙），不跟真实停顿；按它铺字幕再链式顺延，中段会提前 1–3s、片尾滞后。Nano 只用于**文本、补充漏字和跑门禁**；重定时锚点用 Paraformer-zh（`retime_para.py`，4.2.4）。
- 长音频必须分块（SenseVoice 编码器单窗 ~30s）：`nano_transcribe.py` 用 fsmn-vad 取语音段、合并成 ≤30s 块，超长单段在能量最低点切，块间补静音 pad；产物 JSON 与 `funasr_transcribe.py` 完全兼容，`cutplan.py` / `audit_words.py` / `retime_from_cut_asr.py` 直接可用。
- 实测术语句：RK3399「接线端子 / 转接连接一下 / 插到这个位置」全部正确（Paraformer-zh 要带 hotword 才对；SenseVoice、FireRed 会错）。
- 字级时间戳还能当第二证据源：与 Paraformer 字符时间、能量门控一起判断剪点是否落在静音里（见 4.1）；Whisper 时间仅在备选时使用。

## 3. 字幕纠错

分三轮，不要一次改完：

1. **术语表替换**：先让模型/人列出片子里出现的专有名词（芯片型号、接口名、缩写），逐条对。
2. **规则替换**：`patch.py` 里维护 `RULES` 列表，每条 `(错误, 正确)`，用**ASCII 边界**匹配：
   ```python
   r'(?<![A-Za-z])' + re.escape(bad) + r'(?![A-Za-z])'
   ```
   **不要用 `\b`**——Python 把 CJK 也当 `\w`，`\bgpio\b` 在中文旁边永远不匹配。
3. **独立审校**：让另一个上下文（或 workflow 里的对抗性 agent）拿着「原文 + 疑似错点」逐条裁决，只输出 `(错, 对)`。人工只看它确认的条目。
   已被拒改的口语（"真真的""两三根线"）保留原样，别过度纠正。

### 3.1 他/她 指代审核（必做）

**ASR 对 tā 一律输出「他」**，女角色的指代不审核就会烧进成片，用户一眼就能看出来（2026-12-09 红楼梦36 成片：凤姐台词「工资减半，和他无关」应为「和她无关」，被用户当场指出，只能重烧）。所以每部片子定稿前都要过他/她清单：

```powershell
python scripts/pronoun_scan.py --srt lecture.patched.srt
```

- 列出全部含「他/她」的 cue；有已知人名同句出现的，按 `--names` 性别表额外打 `WARN`。
- **逐条看指代再定**：转述句的「他」先找上一句的主语；同一句两个 tā 可能指不同性别的人（「王夫人的辈分比她高一辈」= 她指凤姐，不是王夫人）。
- **指代跟着成片走**：剪掉的停顿会让两句连读，代词归属以连读后的语义为准（源片时间轴上分开的两句，成片里可能是一句话）。
- 人物性别按片子的实际人物定；泛指的「喜欢的人」这类可不改或改写回避。
- 改 `lecture.patched.srt` 后必须重跑 4.2/5.1 的字幕链（retime → srt2ass → check_ass）再重烧，不要只改 ASS。

产物给用户前，`python -m py_compile` 一遍，并按字节确认没有 `\x08`（heredoc 吃反斜杠的典型症状）。

### 3.2 校对禁整句重写 + raw→patched 差分门禁（必做）

**事故（红楼梦38，2026-12-15）**：`corrections.json` 用 142 条**整句 `replace`** 改错（`apply_patch.py` 直接覆盖整条 cue 文本，不保留原句），把句首分句/残句当作废话删掉——「昨天晚上下了雨，」「既然要写菊花的那种清高的话，」「霜清纸帐来新梦，」「在现在大家应该还是很重视吧，」「清高，」「也是应该是当时是押韵的，」等 **6 处真内容静默消失**；raw Fun-ASR-Nano 稿（`lecture.srt`）里其实全都有。整条删除 4 条（`corrections.json` 的 `delete`）是故意的，没问题。

规则：

1. **禁整句 replace**：每处修改是最小 old→new 精确替换，写成 `apply_vN_fixes.py` 的 `REPL = [(old, new), ...]`：
   - 应用前先 `shutil.copyfile` 备份上一版 `plan/edited_v{N-1}.srt`（校对稿同理）；
   - 每条 old 必须**恰好命中 1 条 cue**（`assert len(hits) == 1`），命中 0 或多条就停；
   - 需要拆条/补句时按「旧条截短 + 插入新条」做（红楼梦38：供菊「霜清纸帐来新梦，」07:16.76–07:18.78、菊梦「中龙空龙，」16:20.47–16:22.18），最后统一把条间 >0.04s 的空隙闭合到 0.04s；
   - 改完重跑 `srt2ass.py` → `check_ass.py`，不要只改 ASS。
2. **校对稿生成后先过 raw→patched 差分门禁**（`lecture.srt → lecture.patched.srt`，与最终成片门禁 4.3 是两道不同的关）：

```powershell
python scripts/raw_patched_diff_gate.py lecture.srt lecture.patched.srt `
  --delete 12,391,478,479 --min 2
```

   - 逐 cue 按时间对齐，把 raw 有、校对稿没有的 ≥`--min` 字连续片段全部列出（含同音改字；红楼梦38 跑出 74 条待人工确认）。退出码 1 = 有未解释差异，**不能继续往下剪**。
   - `--delete` 传有意整条删除的 raw cue 序号（1 起）；默认只豁免纯语气词（嗯/啊/呃/哦/哎/诶/就是/那个/这个），`--no-whitelist` 全部报出，`--allow` 追加豁免词。
   - 逐条确认每个列出片段：同音改字/缩写/代词修正 → 放行；**内容被删** → 回 raw 原文复核并补回。诗句残句要逐字对原诗补全（raw「一枝秋霜侵纸帐来新梦」→ 校「霜清纸帐来新梦」），绝不能默默删掉。
3. 这门禁只管「校对稿 vs 源片 ASR」；**最终裁判是 §4.3 成片复听门禁**（对成片音轨重跑 ASR 对照字幕时间轴，零白名单）。
4. **回目/诗题/长引文按实际念的位置归属**：raw 把前后两次念的分成两条时不要合并；用源片/成片 Paraformer 字符时间 + 实际听感核对每半句落在哪一条。2026-12-20 红楼梦42-43：开场第一次回目只念到「潇湘子」，「雅谑补馀香」30 s 后才念；旧校对稿把两半并进开头一条，开头一条显示 3.6 s 却没念完、cue 3 晚 0.6 s，剪辑后才发现，只能拆条重定时。
5. **定稿字幕先过标点 lint**（`python scripts/srt_lint.py plan/edited.srt`，`--strict` 把 warning 也当失败）：抓重复标点（`。。`/`，，`/`？？`/`！！`/`、、`）、错配（`，。`/`。，`）、行首标点、空条、终点 ≤ 起点、条间重叠、首尾空白；**0 error 才进 `srt2ass.py`**。2026-12-20 红楼梦42-43：补丁给 raw 已带「。」的句子再追加「。」→「办生日。。」，烧完抽帧才被肉眼发现、只能重烧，lint 一行就拦住。

## 4. 剪辑表（口播驱动，剪到最短）

**默认策略：把所有无语音空档压到 0.3 秒以内（前后各 0.15s），不做"统一保留 1.5 秒"这种预设。**
出片后再逐段看被剪掉的是什么，只把真的缺信息的部分加回去。出片后如果用户仍觉得「空隙大」「空的间隔还得缩短」或字幕对不上，按 4.2 做第二轮：用 4.2.2 的 50ms RMS 能量紧剪（不依赖 VAD/ASR 时间戳）。然后成片音轨重识别 + 字幕重定时。

```powershell
python scripts/cutplan.py --srt lecture.patched.srt --out-dir plan --drop 885.73:1209.7 --gap 0.30 --pad 0.08
```

- `--drop` 是整段丢弃的区间（失败重拍等），可给多个 `a:b,b:c`。
- 合并相邻句子：间隔 ≤0.12s 直接并成一段。
- 纯语气词剔除：`嗯/啊/呃/那个/就是/然后/对对/ok/即系...`（脚本内置表，可按人补）。
- 产物：`segments.json`（区间表）、`edited.srt`（重定时后的字幕）、`plan.md`（剪掉了哪些、各多长）。

**同时产出「加回菜单」**：把每个被删空档的源时间、时长、画面内容（聊天天窗 / 终端 / 电视播放 / 手拍板子特写）和它在成片里的插入点列出来，让用户按缺失点加回。加回时给 2.5–4.5 秒。

> 经验值：一份 53 分钟、546 条字幕的录屏，纯语音只有 ~983 秒（16:23）。剪到最短约 18:22。

### 4.1 补回：词级完整性审计（出片前后都做）

最短剪辑天然会吃掉句子边界上的半句话；ASR 的置信度过滤还会整段丢口播。判断「缺没缺」不能靠听，要靠词级审计：

1. **边界重听**：每个被剪空档前后各 0.6s 提升 +12dB 后重听；或对整条源片重跑 ASR 拿词级时间戳。
2. **强制关掉丢句过滤**：faster-whisper 默认 `no_speech_threshold=0.6` 会把低置信度的整段讲课丢掉（实测一次漏 61.2s 真实内容）。审计必须 `vad_filter=False`、`no_speech_threshold=1.0`、`word_timestamps=True`。走 Kaggle 的 large-v3 也行，但同样要关过滤。
   > **2026-12-13 口径**：不再对长片全片跑 Whisper 审计（CPU 极慢、GPU 占满拖卡渲染）；改用 Fun-ASR-Nano 的字级时间戳做同口径覆盖率检查（与 4.2.3 同一份 `funasr_cut2.json`；`--start/--end` 只跑短片段的 Whisper 兜底仅限确需词级时间时）。
3. **逐词覆盖率**：把每个词的时间戳映射到剪辑表，算「被保留时长 / 词总时长」，<50% 的全部标出来（源时间、词、覆盖率）。
4. **甄别假阳性**：Whisper 常把一个词的时间戳拉长到跨过停顿，看起来「词被剪了」其实完整。对可疑区间算 **50ms RMS 剖面**——有语音能量才是真洞；全静音就是词被拉长。
5. **加回**：真洞写成 `RAW_ADD`（强制加回，不受能量门控）并进剪辑表；词内微孔（<0.2s）用 `BRIDGES` 填。加回后**重新跑字幕重定时**，不要手工挪字幕。
6. **验收**：对加回过的句子在成片里再跑一遍 ASR，逐条确认“原话在成片里有”。边界区间要和段末对齐（`456.3` 落在段末 `456.2667` 之外就永远验不到）。

```powershell
python scripts/audit_words.py --src input.mp4 --segments plan/segments.json --out audit/words.json
```

> 实测：围城5 一次补回 99.4s（61.2s 来自置信度过滤 + 38.2s 来自边界截断），成片从 8:54 回到 10:43，字幕 119 条。

### 4.2 第二轮紧剪：字幕对不上 / 空隙太大时，按「成片音轨」重识别再重定时

适用：第一轮紧剪出片后，用户说「字幕时间对不上」「空隙太大」「空的间隔还得缩短」，或你统计发现字幕空白多、句内还剩大段无字。

**路线（2026-12-13 起唯一路线；2026-12-16 补：重定时锚点用 Paraformer）**：二轮紧剪用 4.2.2 `tighten_energy.py` 的 50ms RMS 能量口径，**不依赖、不运行独立 VAD，也不跑 Whisper**。4.2.3 在新成片音轨上跑**两套 FunASR**：`nano_transcribe.py` 定文本 + 复听门禁，`funasr_transcribe.py`（Paraformer-zh）提供重定时的字符时间锚点（Nano 的字级时间在紧剪音频上近似均匀，不能当锚点，见 2.3）。

**根因**：第一轮字幕时间是源片 ASR 经剪辑表映射来的；剪点一变（加回 / 再剪 / 停顿处理不同），字幕就会整体或局部偏。**不要用整体缩放修**。正确顺序是：先把残余空闲按能量口径再剪掉 → 在**新成片音轨**上重跑 ASR → 把已校对文本对齐到新时间轴 → 闭合字幕空隙。

#### 4.2.1 诊断：两类 ASR 吃不掉的残余空闲

- **句间停顿**：句与句之间的静音（ASR 字级时间戳在这些时间没有字）。
- **字级时间戳拉长盖住的真空**：ASR 会把一个词的起止拉长跨过停顿，1.5–2.4s 的全程静音仍落在「词内」被算作有字；只能按 50ms RMS 能量找（4.2.2）。
- 判真空看 50ms RMS，不要看字幕是否在显示（`close_sub_gaps.py` 会把前一条字幕延长到下一句，2.3s 空档里仍可能有字幕），也不要只看 ASR 时间戳。

#### 4.2.2 能量紧剪（`tighten_energy.py`，二轮默认且唯一路线）

```powershell
python scripts/tighten_energy.py --plan plan/segments.<current>.json --wav cut_current.wav `
  --thr-db -35 --min-len 0.30 --pad 0.12 --fps 30 `
  --out plan/segments.round3.json
```

- **`--plan` 与 `--wav` 必须同一版成片**：plan 是这一版成片的源时间剪辑表，wav 是它的 16k 单声道；拿旧 plan 配新 wav 会错位。
- 切掉每段 ≥ `min-len`、RMS 低于 `thr-db` 的真空，前后各留 `pad`；本片用 0.12 → 最大停顿约 0.24s。
- `pad` 按用户口径选：0.15 → 最大停顿约 0.30s（默认，保留自然句读）；0.12 → 约 0.24s（用户明确嫌空，本片）；0.10 → 约 0.20s（极紧，句读感明显变弱）。
- 只切能量真空，不依赖 ASR/VAD；切完仍要按 4.2.3–4.2.4 重识别、重定时（`retime_para.py`），并抽帧验收。
- `--gaps-out` 只列本轮新删的真空（按旧剪辑表拆成源时间片段：跨旧剪辑边界会有多行、`insert_at_out` 相同），插入点是新成片时间；时间轴变了，旧菜单作废，必须重算。
- 时间轴再变一次，旧加回菜单的插入点又作废：新菜单把每轮被删区间分别记录下来（`round` 列），插入点按新 keep 区间重算，不要直接沿用旧 CSV。
- 实测（让Agent监督Agent，382.8s）：能量口径收回 84.9s → 297.8s，残余 **≥0.4s 空档 0 处**（≥0.3s 仅 3 处 0.9s）。
- **先测底噪再选 `--thr-db`（2027-01-02 教训）**：`tighten_energy.py` 现在每次打印本片 50ms RMS 的 `p10/p20/p30` 分贝分位，并在 `--thr-db` 低于 `p20` 时输出 `WARNING`。**不要把 −35dB 当死值**：实测有一片房间底噪在 −33dB（`p20=-33.5dB`），−35dB 低于底噪，1～4s 的停顿在 −33～−30dB 徘徊时只被切掉零星深谷；正确阈值在**底噪峰之上、语音核之下**（底噪 −33dB 用 `−31~−32dB` + `pad 0.10~0.12`）。也不要抬到 −28dB 以上把轻声/气声当静音。
- **验收看声音停顿、不看字幕间隙**：`retime_para` 会把前条字幕尾巴延到下一条前 0.04s，字幕不闪≠声音没停——**禁止拿 `sub_gap_stats`「字幕空白 0」或字幕条间 0.04s 间隙当空档验收**。必须在成片音轨上实测 50ms RMS 停顿分布（`≥0.4s` 真空 = 0），门限取本片底噪之上（如 −32dB）。
- 验证：脚本打印段数/总长/删除量；再用 `render_split.py`（**不带 `--ass`**）渲一版无字幕母版，确认音画与总长。

#### 4.2.3 在新成片音轨上重识别（FunASR：Nano 定文本 + Paraformer 定时间）

```powershell
ffmpeg -y -v error -i cut_round2_clean.mp4 -vn -ac 1 -ar 16000 cut_round2.wav
# ① 门禁/文本：Fun-ASR-Nano（必跑，4.3 用）
python scripts/nano_transcribe.py --src cut_round2_clean.mp4 --out funasr_cut2.json `
  --srt cut_round2.srt --device cuda:0
# ② 时间锚点：Paraformer-zh（必跑，重定时用它的字符时间）
python scripts/funasr_transcribe.py --src cut_round2_clean.mp4 --out cut_para.json `
  --device cuda:0 --hotword "人名 术语"
```

只取时间戳：成片音轨的识别文本会有同音错字（围城6 的人名几乎全错），**字幕文本仍用人工校对稿**。`nano_transcribe.py` 的 JSON（`text` + 字级毫秒 `timestamp`）与 `funasr_transcribe.py` 完全兼容；**Nano 提供漏字证据（4.3 门禁），Paraformer 提供重定时锚点（4.2.4）**。**不要用 Whisper 对长片做重识别。**

**Paraformer 时间戳口径**：每个汉字一个时间戳（CIF 字符级），每段连续 ASCII 字母数字（如 `Codex`、`0.3` 中的数字）一个时间戳——对齐时要按「汉字 1 个、ASCII 串 1 个再均分到各字符」拆（`retime_para.py` 的 `para_chars()` 已处理）。实测紧剪成片上 Paraformer 字级时间跟得住停顿：97 处字间停顿，79 处对上 50ms RMS −40dBFS 的真实能量空隙（偏差约 −0.04/−0.09s）。

**FunASR 长音频末尾可能缺字级时间戳**：先数一下 `text` 的非标点字数与 `timestamp` 条数。Nano 差几十字时，`retime_from_cut_asr.py` 会把末尾几十个字全压到最后一个时间戳（本片 56 字，末 6 条字幕塌成 0.02s / 负时长）——这正是**不要用 Nano 重定时**的又一理由；Paraformer 版 `retime_para.py` 对缺失尾部按 0.2s/字外推并打印 `timestamps N used M`。delta > 20 才考虑小范围 Whisper 词级兜底（`full_transcribe.py --start/--end` 只转末段），不要整片跑 Whisper，也不要手调末尾字幕。

#### 4.2.4 重新对齐校对稿（`retime_para.py`，锚点 = Paraformer 字符时间）

> **事故（2026-12-16，让Agent剪视频）**：成片交付后用户报「字幕和声音不同步」。旧流程用 Nano 时间 + `retime_from_cut_asr.py` 链式顺延（下一条起点 = 上一条终点 + 0.02），而 Nano 在紧剪音频上字级时间近似均匀，误差一路累积：中段最多提前约 3.1s、片尾滞后约 1.2s。当时复听门禁 PASS，因为门禁也是 Nano 时间——**同一套时间自证，发现不了漂移**。改用 Paraformer 字符时间重定时后，首字相对条起点中位 +0.080s（p10..p90 都是 +0.080），条起点紧跟能量停顿中位 −0.01s。

**二轮只是删掉非口播停顿 / 打字间隙（句内发声没动）→ 首选字幕按帧精确平移（2027-01-02 实证最稳）**：把上一版用户/门禁认可的字幕时间通过源帧整数映射平移到新时间轴（只扣被删区间），不在新音轨重跑模糊匹配——避免 Paraformer 重识别后 token 重排带来的英文/同音字错配：

```powershell
python scripts/map_srt_through_plan.py --srt plan/edited_prev.srt `
  --old-segments plan/segments.prev.json --new-segments plan/segments.round3.json `
  --out plan/edited_mapped.srt
# 它用逐帧整数映射数组（不用手拼插值结点），默认断言新分段源槽位 ⊆ 旧分段（防把已剪废稿加回）；映射后仍须过 §4.3 门禁与 4.2.6 独立同步验收。
```

**确需重新 `retime_para.py` 对齐**（文本/句界本身变了）用下面命令；`retime_para.py` 已升级：默认 `--local-window 8.0` 局部游标窗口约束（限制在单调游标附近匹配，防英文分词 / 同音字大块 `replace` 把字幕起点拽后 1 秒；`--local-window 0` 退回旧全局行为），`replace` 跨度与空洞插值不再横跨大空隙拉伸，且 `min-dur` 不再把前条终点撑过下一条起点（输出零重叠），结尾打印语言区分的压缩句提示。

```powershell
python scripts/retime_para.py --srt lecture.cues.srt --para cut_para.json `
  --out plan/edited_v3.srt --report retime_para_report.csv --total 164.233 `
  --lead 0.08 --tail 0.16 --gap 0.04
```

- 校对稿/手排换行稿的每个非标点字符用 difflib 对齐到 Paraformer 字流；等长块取 Paraformer 字时间，替换块按跨度均分，缺失块按相邻锚点插值；**字幕文本不动**。脚本打印相似度、匹配率低的条（<60% 精确匹配，多半是术语被 ASR 听错，属正常）与新时长。
- 每条：起点 = 首字时间 − `lead`（0.08）；终点 = 下一条起点 − `gap`（0.04，短停顿由前一条覆盖不闪字，同时让 0.04s 衔接处被门禁覆盖）；末条 = 末字时间 + `tail`（0.16，`--total` 封顶）。
- `--report` 留每条的 old/new 时间、位移、raw 字时间、匹配字数，便于抽查。
- **不要**先挪字幕再剪：每改一次剪点，重跑这一步。
- 旧 `retime_from_cut_asr.py`（Nano 时间）只在 Paraformer 不可用时兜底，且重定时后必须再跑 `sync_diag_para.py` 核对（能跑 `sync_diag_para.py` 就说明 Paraformer 可用，直接用 `retime_para.py`）。

#### 4.2.5 闭合字幕空隙（`close_sub_gaps.py`，仅用于 `retime_from_cut_asr.py` 路线）

`retime_para.py` 的输出条间已闭合（gap 0.04），直接进 4.2.6 验收，**不需要**再跑 `close_sub_gaps.py`。下面这段只适用于 Paraformer 不可用、退回 Nano 重定时时：

```powershell
python scripts/close_sub_gaps.py --srt dialogue_retimed2.srt --asr funasr_cut2.json `
  --out dialogue_final2.srt --hold-max 2.2 --min-meaning 4
```

- 间隙 ≤ `hold-max`：把前一条延长到「下一条起点 −0.06s」，不让字幕提前消失。
- 间隙里有 ≥ `min-meaning` 个实字：按 ASR 时间戳**补一条**（脚本自动加「，」）。围城6 补了 2 条：「他就说我不进去了，」（68.50–70.26）、「唐小姐是……」（409.26–410.70）。
- **补出来的文字是 ASR 原文，必须人工改**：围城6 脚本原样输出「他们就说我不进去」，对照前后句改成「他就说我不进去了，」。补条只解决「有没有」，不解决「对不对」。
- 围城6 效果：字幕空白 108.1s → 8.1s，有语音空白 2.7s（基本都是 0.06s 换条间隔），>0.6s 空档只剩 1 处 0.75s（无语音）。

#### 4.2.6 验收

```powershell
# ① 独立字幕偏晚硬门禁（强烈建议提供 --ctc-json = 同一音频短窗 Nano CTC tokens，非 retime 同源）：
python scripts/sync_diag_para.py --srt plan/edited_v3.srt --para cut_para.json --wav cut_round2.wav `
  --ctc-json chk/short_ctc_tokens.json --gate --out plan/sync_diag.csv
# ② 字幕字保留反向核查（防「字幕写了但音频被剪了」）：
python scripts/check_keep_coverage.py --old-segments plan/segments.prev.json `
  --new-segments plan/segments.round3.json --tokens-json chk/short_ctc_tokens.json
python scripts/qa_cut_drift.py --out cut_v3.mp4 --src input.mp4 --segments plan/segments.round3.json --windows 20
```

- **`sync_diag_para` 自证红线（2027-01-02 血泪教训）**：`retime_para` 的条起点 = 它匹配字时间 − `lead`，再拿**同一个** `--para` 算 `para first char - cue start` 必然 ≈ `lead`（中位 +0.080s），**错配 1 秒也全绿**（实测里根后 `mind who...` 字幕比真实首字晚 0.75s、`sync_diag` 仍报 +0.080 全绿）。此外旧版 `sync_diag_para` 本地 `para_chars` 还有两处 bug（`ts[j][0]` 先于判界执行、越界兜底返回单浮点数崩溃）——现已改为直接复用 `retime_para` 的 `PUNCT/load_para/para_chars`。
- **独立 `--ctc-json` + `--gate` 判据（硬门禁，exit 1 即 FAIL）**：独立 `--ctc-json` 用同一音频短窗 Nano CTC 字流直接和 SRT 对齐（不复用 `retime` 结果），检查：`late_ctc`（「该条最早匹配字时间 − 条起点 < `--late-thresh`（默认 −0.30s）」的条数 ≤ `--max-late-cues`，默认 5）+ `neg_windows`（每 20 条一组的偏移中位 <0 的组数 ≤ `--max-neg-windows`，默认 0）+ `compressed`（语言区分压缩句数 = 0：中文 `<0.10s/字`、英文 `<0.12s/词` 或 `<0.03s/字母`）。不加 `--gate` 保持旧行为只打印、exit 0。
- **短窗 Nano CTC tokens 怎么拿（不单独加载 VAD、不用 Whisper）**：直接对成片 16k wav 按 **20s 窗 / 16s 步长**切定长块（只取每窗中段 `[ws+2s, we−2s]` 归属区间的 token，首末窗取到边界，避免接缝重复），调 `AutoModel(model="FunAudioLLM/Fun-ASR-Nano-2512").generate(input=clip)` 读返回的 **`ctc_timestamps`**（每项自带 `token`/`start_time`/`end_time`（秒，相对块首，加上块起点 `ws`）/`score`），过滤掉 `token` 全空白或 `score<0.2`，存成 `{"tokens":[{"token","s","e","score"}]}`。**不要拿 `nano_transcribe.py` 拼好的 JSON 直接当字时间锚点**：它内部遇到 `timestamps` 与文本长度不齐的块会把字按 `end_time/N` 均匀铺开（实测一部片 1258/4184 字都是假等步长），且块间补标点逗号导致自写解析错位。空 `' '` token 也常在敲击声上触发，不当独立口播锚点。
- **残余空档验收看声音 RMS（不看字幕间隙）**：在成片音轨 50ms RMS 上统计低于「底噪之上阈值」（如本片底噪 −33dB 用 −32dB）的连续段，目标 **`≥0.4s` 为 0**、≥0.3s 只剩零星。`sub_gap_stats.py` 只看「字幕条之间有没有字没显示」（辅助项，有语音空白为 0 即可），不能用来证明停顿短。
- `qa_cut_drift` 音画漂移 ≤1 个采样点（≤0.0625ms）；最后按 6.3 抽帧（含用户反馈时段）看烧录。**时间轴变了，章节条按 11.3 用新总长/边界重生成，且 `上传信息.txt` 里的章节 `mm:ss` 行同步重算，成片文件名 `_4K_XXmYYs` 时长标签若过时也要换成实际时长并移除旧名文件（保证 `上传` 仍恰好 7 个文件）。**

#### 4.2.7 键盘打字 / 非口播响声去除（字幕驱动保留 `cut_nonspeech_by_subs.py`，2027-01-02 用户原则）

用户原话：「我键盘打字你都录进去，我都没说话，你干嘛放进去？」「这没有字幕，是没有识别出字幕的，你就不要加进去不就行了吗？」

**为什么能量与常规 ASR 流程都切不掉打字（实测）**：
- 机械键盘敲击峰值 **−8～−15 dB**（比说话还响），50ms RMS 中位可达 −25dB——`tighten_energy.py` 不可能把它判为静音。
- FunASR 内部 `fsmn-vad` 也把 **97% 时长**划为语音段（打字触发 VAD），不能靠 VAD 分段挑打字。
- **最坑的一环：Paraformer 会把键盘连击幻觉成中文假字**（实测连点被识别成「十十十十十」「嗯」「是」「去」）。用「被删高能量段给 Paraformer 复核、听到字就补回」的防漏规则，会**亲手把打字段加回来**——**严禁这样做**。同理 Nano CTC 的 `' '` 空格 token 也会在轻敲上触发，不当保护锚点。
- **也别自写逐字插值对齐**：同音字/英文 token 对不上时把未匹配字线性塞进相邻字缝，会把短句压成 0.12s（16 字压进 0.28s），烧完才发现。按**字幕句/子簇跨度**对齐物理上不会压扁。

```powershell
# --ctc-json 传 4.2.6 说的短窗 Nano CTC tokens JSON；或加 --run-ctc 让脚本自己调 Fun-ASR-Nano 跑（不加载独立 VAD）
python scripts/cut_nonspeech_by_subs.py --wav cut_current_16k.wav --srt plan/edited_prev.srt `
  --segments plan/segments.prev.json --ctc-json chk/short_ctc_tokens.json `
  --split-gap 0.70 --gap-keep 0.24 --tighten --thr-db -32 --tighten-pad 0.10 `
  --out plan/segments.round_nonspeech.json --srt-out plan/edited_round.srt --report plan/nonspeech_report.json
# 若只要纯跨度切分（不叠加 tighten）去掉 --tighten 即可；随后按新分段渲染（画面取同源 v==a）并做 4.3 门禁与 4.2.6 验收
```

- **规则**：① 只把 `score>=--ctc-score-min`（默认 0.2）的非空格 CTC token 分给最近的字幕句（距离 >1.2s 丢弃）；② 句内相邻 token 起点间隔 >`split-gap`（默认 0.70s）切开成子簇（句中夹的长停顿/打字也切）；③ 相邻两句边界取「上句末字音峰与下句首字音峰的中点」（单调不减），各子簇严格夹在各自界内 → **互不重叠、不会跨句挤字**；④ 只保留每个子簇的发声跨度，子簇间隔 ≤`gap-keep`（默认 0.24s）原样保留，> `gap-keep` 的中间整段切掉只留 `gap-keep` 气口（前后各 `gap-keep/2`）；⑤ 新源槽位严格与旧分段源槽位求交集（重录/露骨/旧 `explicit_drops` 零混入）并检查每个子簇核心保留 ≥85%（不足自动补回，分母只算旧分段槽位）；⑥ 文本不动生成新 SRT（用精确逐帧映射），过「中文/英文最小时长」硬断言（不过拒绝写文件）与 `srt_lint`。
- 切完在报告 `residual_pauses` 里核对残余声音停顿（−35/−32dB ≥0.4s 应为 0），并再跑 `check_keep_coverage.py` 与 §4.3 零白名单门禁。**用户在成片试听确认前，宁可多保 1～2s 自然停顿也不要把可疑人声切掉；但如果用户在试听后仍指出某几秒有打字，按时间点定位该段的源区间做定点 `explicit_drops` 剪掉再重出。**

### 4.3 成片复听门禁（必做，硬门槛；2026-12-15 用户明确要求）

> 用户原话：「**应该是剪辑后 再一次 funasr，对比字幕时间轴是否缺失，只要时间轴少了就不行**」；随后明确「**只要时间轴少了 就是漏了**」——**没有任何白名单**。

**任何成片交付前**（首剪、补回、改字幕、重剪、重烧后都算），必须对**成片本身**再跑一次 Fun-ASR-Nano，把成片 ASR 与将烧录/交付的字幕逐字、逐时间对比。**ASR 时间轴上有、字幕时间轴上没有（哪怕只有 1 个字的漏字/口吃/语气词/笑声/口头语）→ 就是漏了，不合格，不得交付**；成片有语音而字幕时间轴没覆盖更是漏。

背景（红楼梦38，2026-12-15）：校对稿用 `corrections.json` 整句 `replace` 改错，142 处覆盖里有 6 处真内容被静默删掉（raw ASR 全有：昨天晚上下了雨 / 既然要写菊花的那种清高的话 / 指彭泽 / 在现在大家应该还是很重视吧 / 中龙空龙 / 清高 等），成片烧完、用户拿飞书妙记一比才暴露。**只对源片校对稿做 raw→patched 差分不够，必须对着「成片音轨重识别的结果」验。**

```powershell
# ① 从成片抽 16k 单声道（没改音频时 md5 不变，可直接复用上次的 cut_nano.json）
ffmpeg -y -v error -i out.mp4 -vn -ac 1 -ar 16000 chk/cut_16k.wav
# ② 成片音轨重跑 Fun-ASR-Nano
python scripts/nano_transcribe.py --src chk/cut_16k.wav --out cut_nano.json --srt cut_nano.srt --device cuda:0
# ③ 门禁对照（默认 --min-missing 1：少 1 个字也 FAIL；无白名单）
python scripts/cut_asr_timeline_check.py --nano cut_nano.json --srt plan/edited.srt `
  --out cut_timeline_check.txt
```

`cut_asr_timeline_check.py` 查 5 项，**exit 0 才算 PASS**：

1. **文本缺失**（硬失败，零白名单）：字幕字符流 vs 成片 ASR 字符流 SequenceMatcher，`insert`（ASR 有、字幕没有）≥1 字全部列出（带成片时间 + 邻近字幕条）。唯一非缺失例外是**词序/增删对调**：同一串字在字幕邻近（±20 字内）以 delete 出现（如 ASR「新的一种」vs 字幕「一种新的」、ASR「能还」vs 字幕「还能」），单列为「词序对调」，不算缺失。
2. **时间轴覆盖**（硬失败）：每个 ASR 字的中点必须落在某条字幕条 `[start−0.02, end+0.02]` 内；**只要有任何一个 ASR 字未被覆盖（未覆盖 ASR 字 > 0）就 FAIL**，并列出未覆盖时间段。
3. **字幕条间空隙里有语音**（硬失败）：相邻两条字幕之间有空隙、中间却有 ASR 字中点 → FAIL。
4. **替换差异**（人工看）：`replace` 且 ASR 侧字数 ≥ 字幕侧（如诗词同音字、把「她自己」听成「他自己」）——逐条确认是 ASR 错还是字幕错（同音替换、代词修正不算缺失），不阻塞 exit code 但报告里要有结论。
5. **时间对齐统计**：等字匹配的 ASR 首/末字时间 vs 字幕条起止差中位数（参考：红楼梦38 起点 +0.11s，终点 −0.54s，与 Nano 字级时间偏晚 0.3–0.5s 一致）。

**没有白名单**：口吃重复、句首语气词、笑声、口头语、用户定稿措辞都不豁免。处理方式是把 ASR 听到的原话写进字幕（如红楼梦38 v7：被不 / 勉勉 / 然后 / 亭所呃枕霞 / 负重重吧啊 / 重重和 / 不错 / 哈哈，以及单字的 的 / 嗯 / 啊 / 能 / 他 / 是 / 歌 / 做 / 也 / 想 / 栽 / 呢 / 者 / 位 / 呃 等全部写进对应字幕条）；若要删掉这些口吃/语气词，则必须剪音频（重跑剪辑→重识别→重定时→重渲）。「新的」属词序对调（ASR「新的一种」vs 用户定稿「给人一种新的情绪」），由第 1 条的对调判定处理，不算缺失。

**门禁 PASS ≠ 字幕同步，门禁 PASS 也 ≠ 没剪掉字**（2026-12-16 / 2027-01-02 两次教训）：① 门禁只查 ASR→SRT 覆盖，`alen=0` 的删字（SRT 写了但音频被剪掉）不算缺失——紧剪/删段后必跑 `check_keep_coverage.py --old-segments ... --new-segments ... --tokens-json ...` 验「新分段 ⊆ 旧分段源槽位 + 语音 token 核心保留率」；② 门禁查时间覆盖，同步要看独立判据（4.2.6）：`retime_para` 同源 `sync_diag` 的 `first-char-start` 是自证，用 `sync_diag_para.py --gate --ctc-json` 独立短窗 Nano CTC 核验字幕偏晚。

**FAIL 处置**：不得交付。按门禁列出的时间点定位→把漏掉的字符按原话写进对应字幕条（长句拆条只插新条、不改文本；漏句直接补整条；注意字符所在时间必须被该字幕条覆盖，否则调整条边界）→ 必要时补回音频 → 重跑 `srt2ass.py`（`--max-line 21`）→ `check_ass.py` 0 mismatch → 重渲母版/重烧 → 再跑门直到 PASS。**只改了字幕没改音频**：重抽 16k wav 比对 md5 与上一版一致即可复用 `cut_nano.json`，不必再跑一次 Nano。**交付前对上传夹里的最终 SRT 再跑一次门禁**（`--srt <上传夹/…srt> --out cut_timeline_check_vN_delivered.txt`），保证交付的那份就是 PASS 的那份；改字幕重烧后的成片也要抽帧（每个改动 cue ≥1 帧，§6.3）。

#### 4.3.1 门禁预演：烧录前先对「最终音频链」跑一遍（2026-12-20 起必做）

**成片音轨 ≠ 母版音轨。** 2026-12-20 红楼梦42-43 实测：母版 master_v2（−19.70 LUFS）上 Nano 零插入、门禁 PASS；烧录 pass 过完 loudnorm（−14 LUFS）、封装再过了 alimiter 的**成片音轨**上，Nano 在 01:42、05:48 各多切出 1 个字（嗯 / 本）→ 烧完才发现，只能改字幕整片 4K 重烧（~4 分钟）。所以把门禁前移：**烧录前先用与烧录完全相同的音频链（含两遍 AAC 192k）只处理音频，抽 16k wav 跑 Nano 定稿字幕，再一次烧录**。实测（40 s 样本）：音频-only 两遍复刻抽出的 16k wav 与「成片 → alimiter 限幅 mp4」链抽出的 16k wav **md5 逐字节一致**，烧后可直接复用同一份 Nano JSON。

```powershell
# ① 预演：复刻烧录 pass（loudnorm 的 measured_* 换成本片母版第一遍实测值，下面 5 个数是本片值）→ AAC 192k m4a；再复刻封装 pass（alimiter latency=1）→ AAC 192k m4a
ffmpeg -y -v error -i master_v2.mp4 -vn -af "loudnorm=I=-14:TP=-1:LRA=11:measured_I=-19.70:measured_TP=0.24:measured_LRA=4.70:measured_thresh=-29.79:offset=0.70:linear=true,aresample=48000" -c:a aac -b:a 192k chk/preview_a1.m4a
ffmpeg -y -v error -i chk/preview_a1.m4a -vn -af "alimiter=limit=0.8:level=0:latency=1,aresample=48000" -c:a aac -b:a 192k chk/preview_a2.m4a
ffmpeg -y -v error -i chk/preview_a2.m4a -vn -ac 1 -ar 16000 chk/final_preview_16k.wav
# ② 预演 wav 跑 Nano（8 分钟成片约 3–5 分钟）→ 门禁
python scripts/nano_transcribe.py --src chk/final_preview_16k.wav --out chk/cut_nano_final.json --srt chk/cut_nano_final.srt --device cuda:0
python scripts/cut_asr_timeline_check.py --nano chk/cut_nano_final.json --srt plan/edited.srt --out chk/cut_timeline_check_final.txt
# ③ FAIL → 按 4.3 处置改字幕 → retime_para → srt2ass → check_ass → 再审到 PASS；然后只烧这一遍
# ④ 烧完（burn + alimiter 封装 → final_subs_v2c.mp4）抽 16k wav 比 md5：一致则复用 ② 的 JSON，不一致必须对成片重跑 Nano
ffmpeg -y -v error -i final_subs_v2c.mp4 -vn -ac 1 -ar 16000 chk/cut_final_16k.wav
Get-FileHash -Algorithm MD5 chk/final_preview_16k.wav, chk/cut_final_16k.wav | Format-Table Hash, Path
```

- 预演的两遍滤镜串必须与烧录/封装逐字一致（loudnorm 的 `measured_*` 用母版实测值；`alimiter` 必须带 `latency=1`，见 §9）。只改字幕、不重烧成片时不需要重跑 Nano；只有音频链变了才重跑。
- 省下的是一次整片重烧 + 重复 Nano；**最终交付依据仍是 ④ 的 md5 相等或对成片重跑的 Nano**（门禁对象永远是成片音轨）。

#### 4.3.2 插入字裁决：先判真伪，再按零白名单写入（2026-12-20 起）

门禁报 `insert`（ASR 有、字幕没有）时，先花 1–2 分钟判断是**真的漏字/轻声**还是 **ASR 多切**，再改字幕：

1. **数能量音节**：同一段音轨先备好两份字级时间——Nano（门禁用的 `chk/cut_nano_final.json`）和 Paraformer（对同一 16k wav 跑 `python scripts/funasr_transcribe.py --src chk/final_preview_16k.wav --out chk/cut_para_final.json --device cuda:0 --hotword "…"`）——再叠能量条：`python scripts/syllable_map.py --wav chk/final_preview_16k.wav --a 101.0 --b 104.0 --chars PF=chk/cut_para_final.json --chars NF=chk/cut_nano_final.json`（烧后复核把 wav 换成 `chk/cut_final_16k.wav`）。脚本打印 30 ms 能量条 + Para/Nano 字级时间叠加，并自动列出 ≥−30 dB 的能量团个数；JSON 配对按各生产脚本的口径（Nano 每非标点字 1 个时间；Paraformer 每汉字 1 个、每段连续 ASCII 字母数字串共用 1 个时间再均分——`syllable_map.py` 自动识别 `1:1`（纯汉字逐字）/ `unit`（含 ASCII 串）/ `char`（Nano）/ `unit-prefix` 模式，并在每组时间下打印配对数，配不上直接报错）。能量团数 = 字数 → 没有多出来的音节（2026-12-20：「嗯」处只有 10 个音节 =「有点贵族大小姐的傲气」10 字，前一个「有」只是被拉长到 0.33 s；「本」处 = 本来 / 这些 / 钱 5 音节）。**源片对应段**用 §0 抽好的 `asr/source_16k.wav`：Paraformer 时间先跑 `python scripts/funasr_transcribe.py --src asr/source_16k.wav --out asr/paraformer.json --device cuda:0 --hotword "…"`，Nano 时间用 §0 的 `nano.json`，再 `--wav asr/source_16k.wav --chars PF=asr/paraformer.json --chars NF=nano.json`（含 hello / AI 等英文串也能正确配对）。
2. **看 ASR 自洽**：同一段音轨两次 Nano 在同一位置给出**不同的字**（v1b 听成「比」、v1c 听成「本」）→ 典型多切。
3. **升压复听**（只在 2–5 s 短窗）：`python scripts/whisper_words.py --wav chk/final_preview_16k.wav --clips clips.txt --gain-db 8 --prompt "…人名/回目…"`（烧后复核把 wav 换成 `chk/cut_final_16k.wav`，源片对应段用 `asr/source_16k.wav` +20 dB；wav 必须 16 kHz 单声道 16-bit，脚本会对其它采样率直接报错），`clips.txt` 每行 `tag a b`（或 `[cue 33] a b`），看 Whisper 是否听到那个轻声字：句尾轻声「了」（p=0.87）这类是真字；−48～−55 dB 的 0.25 s 气团升压后 Whisper 仍听不到 → 是换气。脚本已自动预载 cublas/cudnn DLL（Windows 上直接 `from faster_whisper import WhisperModel` 会报 `Library cublas64_12.dll is not found`）。
4. **裁决口径**：真的漏字/轻声字 → 按原话写入字幕（如「太漂亮了。」）；多切出的字 → 零白名单规则不变，**照写进字幕**（「刘姥姥，嗯，」「很得体啊，本，本来」），报告注明裁决证据。零白名单的含义：**只要最终门禁用的那份 Nano JSON 里有这个字，就必须写进字幕**——不写，对同一份 JSON 重跑门禁永远 FAIL。「不写」只适用于它只出现在已废弃的早期轮次、而最终接受的那份成片音轨 Nano 里已经没有它（例：alimiter 没带 `latency=1` 的 v1b 在 07:07.70 听出「有」，修正音频链后最终 v1c/v2c 的 Nano 不再听出 → 不写）；是否有这个字以**最终门禁所检查的那份 JSON** 为准。改完重跑门禁直到 PASS；`replace` 差异按「他↔她 / 同音字 / 多字→少字 / 已知幻听」归类过一遍即可。

### 4.4 音画同源：画面必须是原片同一说话时刻的画面（2026-12-27 用户纠正，硬规矩）

**规则（用户原话）**：「我说的对应，就是要原片的说话时间和他放的画面对应」——成片每一段保留的语音，画面必须取自源片**同一时刻**（`v == a`）。带摄像头画中画（右下角出镜人物）的录屏绝不可把画面换成源片其他时刻的 B-roll：换源 = 画面里的人正在说另一时刻的话，口型、表情、手势和实际播出的声音对不上（用户：「右下角的人物和声音完全不对应」）。剪辑表只做「删区间」，不做「音画解耦」；源片自己的屏幕内容（Windows 搜索框、Agent 聊天记录、网页）就是「对应」的画面，不要替它做主换掉。

- **反例（让Agent操作拓竹A1，2026-12-27）**：v1 把 7 组（约 74 s / 29.5%）口播的画面换成源片别处的 B-roll（理由「让屏幕内容对题」）→ 用户「你这个画面和我说的不对应啊」；v2 把「对应」误读为内容对题，扩到 87 段 / 143.6 s（56.9%）+ 末尾链接卡 → 用户「我说的对应，就是要原片的说话时间和他放的画面对应。右下角的人物和声音完全不对应」。v3 全部改回 `v == a`（161 段）、删掉用户点名的口误段、保留片尾链接卡才通过。
- **结构**：剪辑表每条区间只保留一组源时间 `[a0, a1]` / 帧号 `af,bf`，渲染时音频和视频取同一区间（`render_split.py` 那样单输入 `-ss a0 -to a1` 同时出音视频即可；仍要 `-bf 0`、每段 `-frames:v N` 帧精确）。`render_decoupled.py` 这种「音频源 ≠ 画面源」的独立双源渲染只允许用于**画面里没有出镜人物**的纯录屏（软件操作/游戏），口播录屏一律禁用；若有人推荐「把画面换成 B-roll 更对题」，以本规则为准拒绝。
- **验收（必做，逐帧 + 看画中画区域）**：对每一输出帧 k，取源片 `src[af+k]` 及前后 ±3 帧，比较 MSE——整帧缩 96×54 灰度 + 右下角摄像头气泡裁 `crop=760:760:3120:1440` 缩 96×96 灰度（按本片画中画实际位置/大小调框）：**offset 0 必须在最优集合内**（静止画面允许 tie：`mse ≤ 1.03×min + 0.02`；对不满足的帧逐帧打印 7 个 offset 的 MSE 向量，确认 `mse(0) − min ≤ 0.15` 灰阶² 且 `mse(0) ≤ 1` 的噪声级平手）。有动作的帧若峰值不在 0 即画面/声音错位。参考实现：让Agent操作拓竹A1 的 `verify_native_sync.py`（`chk/native_sync_v3.txt`：7514 帧 × 2 信号 = 15028 次比对，15018 次 offset 0 入选，10 次为静止噪声平手）+ `diag_native_sync.py`。目视：从成片抽 6 个采样点做「成片 PiP / 源片同一说话时刻 PiP / 源片 +0.6 s 对照」三行并排（`qa_v3_frames.py` → `qa_final/v3_lipsync_seq.jpg`，前两行应逐格同姿态同口型、第三行明显不同）；烧录后再跑 `check_frames.py --render final.mp4 --segments …`（top-right 裁图：动帧 offset 0 明显胜出，PSNR 45 dB 上下；静态点 ±1 平手正常）。**只抽静态帧看「屏幕内容像不像字幕主题」发现不了口型错位，必须做这项逐帧校验。**
- **删口误/删段**：删一句话 = 删整段源区间（音频 + 画面一起删，见 §4）；删后按 §4.2.3–4.2.4 重定时字幕、§11.3 重算章节条、§9 重测 loudnorm、§4.3 重跑门禁（音频变了不能复用旧 Nano JSON）。字幕改文本照 §3.2：最小替换 + assert 恰命中 1 条 + 全文不再含被删字样。
- **删段后 Paraformer 重定时锚点的坑**：在删过一段的成片音轨上重跑 Paraformer，切点变化可能让它内部 VAD 分块重排，前 ~60 s 的字级时间整体偏早（实测 5 s 桶中位 −0.05…−0.48 s、最小 −2.38 s，句首「我/m/来/提/给」偏 0.4–0.6 s）。先与上一版成片音轨的 Paraformer 逐字对比（按 5 s 桶看差值）：同一段没改的音频**沿用上一版经 sync_diag_para 验证过的 Paraformer 字符时间**，删掉被删区间内的 token、之后 −删除时长（`build_v3_para_anchor.py`）再喂 `retime_para.py`；新跑分只作旁证并在报告注明。重定时后仍要 `sync_diag_para.py`（首字−条起点中位 ≈ +0.080、条起点−停顿结束中位 ≈ −0.11）与 `sub_gap_stats.py`（有语音空白 0）复核。

## 5. 渲染

### 5.1 帧精确分段渲染（推荐）

`trim + concat` 每条区间会多出几毫秒，几百段累计一秒多，字幕越到后面越早。改成「每段独立编码 + 拼接」：

1. `quantize_segments.py`：把每个切点四舍五入到 1/fps 网格（30fps → 1/30s），重叠的合并。
2. `retime_through_plan.py`：用**量化后**的区间表逐 cue 映射字幕（跨界 cue 保留并裁到保留段，整条落在缺口里才丢）。
3. `render_split.py`：并行编码每段（NVENC）+ PCM WAV；视频用 concat demuxer 直接拼、音频用 Python `wave` 写成一个 PCM 文件（避免每段 AAC 的 ~25ms padding），再烧 ASS、混 AAC。
4. 成片帧数 = 计划时长 × fps，一帧不差，**不需要 6.2 的整体缩放**。

```powershell
python scripts/quantize_segments.py --segments plan/segments.json --fps 30 --out plan/segments.q.json
python scripts/retime_through_plan.py --srt plan/patched.srt --segments plan/segments.q.json --out plan/edited.srt
python scripts/render_split.py --segments plan/segments.q.json --src input.mp4 --out out.mp4 --ass plan/edited.ass --workers 2
```

> NVENC 偶发单段失败（返回非 0、stderr 可能为空）：`render_split.py` 每段重试 3 次并打印 stderr 末尾，别整条重来。

**手机 / 相机 VFR 源片：先按时间戳转 CFR，不能按帧序号搬（2026-12-25 拓竹 A1 开箱 v6→v7）**：

```powershell
ffmpeg -y -v error -i raw.mp4 -vf fps=30 -c:v h264_nvenc -preset p5 -rc vbr -cq 17 -b:v 0 -maxrate 25M -bufsize 50M `
  -pix_fmt yuv420p -r 30 -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv -c:a copy -movflags +faststart src_cfr.mp4
```

- **`-vf fps=30`（默认 round=near）**：输出槽 k 取时间上离 k/30 最近的源帧 —— 这是 VFR 源唯一正确的 CFR 化。**不要**「第 m 源帧 → 第 m 帧」的序号搬运（`-fps_mode cfr -r 30` 这类旧写法）：源 PTS 一旦漂移，整段画面会平移 1–2 帧（实测 A 段 a_heavy 源 PTS −41 ms，成片画面晚约 1.2 帧，用户直接听出「感觉有点音画不同步」）。
- **rotation 元数据可能是错的（§1 素材朝向核对）**：判出元数据错后，上面这条 CFR 命令和之后所有读取一律加 `-noautorotate`（放在 `-i` 之前），否则 ffmpeg 按错误方向把画面转侧 90°；60fps VFR 源还要在 `fps=30` 前加 `setpts=PTS+0.008333/TB,`（半帧偏移取最近源帧，2026-12-30 实测；§6.4）。
- 渲染器的「帧号」从此指 **CFR 源的时间槽位**（= 墙钟秒 × 30），源片 ASR 时间轴才能直接映射。原片 VFR 时不能拿原始包序号当槽位：原始第 m 帧的真实时刻是 `pts[m]`，不是 m/30。
- 转完核对帧数 = round(时长 × fps)（A 段 12077 包 → CFR 12076 帧）；音频流拷贝后起始偏移 ≤1 ms 属正常（实测 +0.5～+0.9 ms）。
- **编码/烧录/封装统一加 `-bf 0`**（NVENC、libx264 都认）：`render_split.py` / `render_cut.py` / `render_pieces.py` 已内置。有 B 帧时视频首包 DTS = −0.100 s、视频 elst media_time = 0.1 s；读 edit list 的播放器会裁掉，不读的播放器画面提前 0.1 s（音频 elst 只有 ~21 ms AAC priming）→ 音频相对提前 ~79 ms。`-bf 0` 后首包 DTS=PTS=0、视频 elst media_time=0，不依赖播放器行为。
- **重建会动音频起点**：CFR `fps=30` 重采样把音频起点挪 0.5–0.9 ms，限幅器峰值采样点随之变化 → 成片 TP 会变（v6 −3.0 → v7 −1.9 dBFS），必须重新量 ebur128，确认仍 ≤ −1 dBTP（§9）。

### 5.2 单遍滤镜渲染（filter_complex，旧路径）

```powershell
# 默认走 NVENC
python scripts/render_cut.py --segments plan/segments.json --src input.mp4 --out out.render.mp4 --ass plan/edited.ass

# 只有 OBS 正在录屏、抢不到编码器时才加 --cpu
python scripts/render_cut.py --segments ... --src ... --out ... --ass ... --cpu
```

**默认是 NVENC，`--cpu` 是退路，不是默认。**判断依据只有一条：现在有没有别的程序占着硬件编码器。

| 路径 | 参数 | 适用 |
|---|---|---|
| NVENC | `h264_nvenc -preset p5 -rc vbr -cq 21 -b:v 0 -maxrate 25M -bufsize 50M` | 独显空闲时，快 |
| CPU | `libx264 -preset veryfast -crf 18 -threads 8` + `BELOW_NORMAL_PRIORITY_CLASS` | 只有单编码器、又在录屏时 |

- **单 NVENC 的机器上，OBS 一开录，ffmpeg 会掉到 1 fps。**没有核显时 QSV/AMF 都用不了，只能走 CPU 或等 OBS 停（本技能没有单独的等待脚本，等 OBS 停再跑即可）。
- CPU 路径实测 ~20–25 fps（4K，8 线程），一条 18 分钟成片要解码整条源片，**总耗时 25–35 分钟**。
- **中途长时间不出新帧是正常的**：filter_complex 会顺序解码整条源片，遇到被剪掉的大段（例如 5 分钟）就只解码不输出。想确认还活着，量 CPU 增量：
  ```powershell
  $a=(Get-Process ffmpeg).CPU; Start-Sleep 10; $b=(Get-Process ffmpeg).CPU; $b-$a
  ```
  10 秒里有几十秒 CPU 就是在干活。

### 5.3 字幕样式（默认底部居中）

- **3840×2160 通用**：**120px**、描边 5、底部居中（Alignment 2）、MarginV 180，避开底部聊天/状态栏。72px 在 4K 录屏上用户判定「太小」（2026-12-06），不要再用。
- **右下角有摄像头画中画**：108px 加粗、描边 6、阴影 2、**仍然底部居中**（Alignment 2，左右边距各 160）。不要为了躲摄像头改成左下角——最长 21 字一行居中后离右下气泡仍很远，用户明确要求「尽量居中」。
- 换行 ≤21 字/行，优先两行；单条最短显示 0.8s（重定时后过短的 cue 拉到 0.85s）。
- `srt2ass.py` 支持 `--preset camera-right` 等样式；`--size 120` 可改字号（默认已是 120）。
- **出 ASS 前先 lint**：`python scripts/srt_lint.py plan/edited.srt`（0 error 才继续）；折行 ≤21 字由 `srt2ass.py --max-line 21` 负责。
- **字号先给用户看样张**：正式渲染前挑一段有台词的 10 秒素材，用真实 cue 文本（含最长句）按 120/150/180 各渲一版，抽两帧（短句+长句）拼给用户选。样式争议在样张阶段解决，别等整片渲完再返工（4K 全片重渲 ~30 分钟）。
- **预览帧工具**：`preview_subs.py` 把指定输出时刻正在显示的那条字幕，按给定 ASS 样式烧到源片对应的真实帧上；默认选「最长行 + 3 个分布点」，正好覆盖最长句、两行句和普通句，输出 1600px PNG：
  ```powershell
  python scripts/preview_subs.py --ass plan/preview.ass --segments plan/segments.q.json --src input.mp4 --out-dir preview
  ```
  拼成 2×2 接触表给用户看，确认后再整片渲染。成片抽帧与预览帧的字幕墨迹 bbox 应一致，不一致说明用的不是确认过的那版 ASS。

## 6. 质检 + 字幕对齐

### 6.1 基础质检

```powershell
ffmpeg -v error -i out.mp4 -f null -            # 必须 0 行输出
ffprobe -v error -show_entries stream=duration -of default=nw=1 out.mp4   # 视频流/音频流应等长
ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=nb_read_frames -of csv=p=0 out.mp4   # 应 = 时长 × fps
ffmpeg -hide_banner -i out.mp4 -af volumedetect -f null -   # mean/max 电平
```

静音统计别拿 −45dB 当「数字静音」：安静的呼吸、气声都在 −45dB 以上，会把真实停顿算成有声。数字静音用 **−60dB** 看；分段渲染的成片每段两端都留了 pad，全静音本来就少。

### 6.2 字幕对齐（必查）

两条路线：

- **分段渲染（5.1）**：时间轴天然帧精确，只需用 `check_ass.py` 确认 SRT→ASS 换算没错位，再抽帧看烧录位置。**不要**再做整体缩放。
- **trim+concat（5.2）**：每条区间多出几毫秒（实测 261 段累计 **1.3s**），越到后面字幕越早。用 `measure_drift.py` 互相关测偏移，按 **成片/计划** 比例整体缩放字幕，再重渲。

**用户说「字幕对不上」时先查来源**：如果字幕时间来自源片 ASR、经剪辑表映射，剪点改过就会偏；不要整体缩放，按 4.2 在成片音轨重识别再重定时（锚点用 `retime_para.py` 的 Paraformer 字符时间，并用 `sync_diag_para.py` 对能量停顿验收）。整体缩放只适用于 5.2 的累计毫秒误差，不适用于剪点变化。

**ASS 时间戳是 `H:MM:SS.cc`（厘秒），不是毫秒。**把 SRT 的 `00:01:53,680` 原样写成 `0:01:53.680`，libass 会读成 680cs = 6.8s，字幕整体错位且每条偏移量都不同。换算时 `cs = round(ms/10)`，满 100 进位到秒：

```powershell
python scripts/check_ass.py --srt plan/edited.srt --ass plan/edited.ass
```

条数一致、0 mismatch 才算过；变量偏移会直接提示厘秒 bug。之后必须抽帧看烧录结果（6.3），不能只看时长。

互相关测漂移的注意事项：AAC 编码器会在文件头尾加 padding，4s 窗口的互相关峰值有 **±50ms 量级**的不确定度。先用同一段在旧版成片上标定，两次测出同一个偏移就说明是测量噪声，不是新漂移。真正的帧对齐用 `check_frames.py` 比 PSNR。

### 6.3 抽帧验证（烧字幕必做）

在成片里选 2–4 个有字幕的时刻抽帧，逐张确认：字幕内容对得上该时刻的口播、位置居中不挡关键 UI、没有叠字/截断；**同时核对素材朝向**（§1 素材朝向核对）——每段画面都是自然正向正对观众（手从下方进入、实物文字正向可读），没有侧躺 / 倒立 / 被自动旋转 90°。**凡是改过字幕重烧的版本，每个改动过的 cue 至少抽 1 帧**（红楼梦38 v7 改了 27 条 → 抽 13 帧覆盖全部修改点 + 开头/结尾/章节条），只看旧位置会漏掉新烧坏的字幕。3–4 行字幕的 cue（长句）重点看最后一行没有压到章节条。

```powershell
ffmpeg -y -v error -ss 126.5 -i out.mp4 -frames:v 1 -vf scale=1600:-1 check.png
```

> 曾经出过「时长对、解码 0 错误、但整片字幕偏移 6.8s」的成片——就是 ASS 厘秒 bug，只有抽帧能发现。抽出的帧还要与 5.3 的预览帧对一下字幕位置，bbox 一致才算「烧的是确认过的那版」。 

### 6.4 音画同步复核（手机 VFR 源片 / 用户报「音画不同步」时必做，2026-12-25）

`qa_cut_drift.py` 只管音频 vs 源音频；画面有没有跟着时间走要单独验。三件套（`vfr_sync_check.py`，raws 指向**原始 VFR 文件**，不是 CFR 副本）：

```powershell
# 0) 先量原始 PTS 漂移（第 1 步做过可跳过）：A 段最大偏差 55 ms → DRIFT / 3369 槽会取错帧
python scripts/vfr_sync_check.py pts --raw rawA.mp4
# 1) 帧映射：成片每段抽 8%/50%/92% 三帧，与「槽时刻最近源帧」比 64×36 灰度 MAD
python scripts/vfr_sync_check.py frames --final final.mp4 --raws A=rawA.mp4,B=rawB.mp4,C=rawC.mp4 --plan plan/cut_plan.json
# 2) 音频：成片音轨 vs 原始音轨逐段窗 FFT 互相关（shift ms，+ = 成片音频晚；r）
python scripts/vfr_sync_check.py audio --final final.mp4 --raws A=rawA.mp4,B=rawB.mp4,C=rawC.mp4 --plan plan/cut_plan.json
```

- 计划格式就是 `render_edit.py` 的 `cut_plan.json`：`{"fps":30,"segments":[{"id","src","f0","f1","speed"}]}`（f0/f1 源帧号，输出帧数 = round((f1−f0)/speed)；变速段按 `select='gt(floor(n*q/p),floor((n-1)*q/p))'` 规则反推 slot，`--no-speed-map` 可关）。
- **读法**：`frames` 每行 `OK/TIE/BAD k=… slot=… active=… near=+d(±ms) best=+d [MADs]`；`near` 是时间上离 slot 最近的源帧（CFR `fps=30` 取到的就是它），`best` 是 MAD 最小的源帧：一致 = `OK`；不一致但 MAD 差 ≤0.05 灰阶（静态画面 / 4× 快进里相邻帧几乎相同）= `TIE` 不算错（`--tie` 可调）；否则 `BAD`。没有 BAD 才 PASS（否则退出码 1）。`audio` 的 1× 段 shift 应在 ±2 ms 内（v7 实测 +0.90 ms（A/C）/ +0.50 ms（B），r 0.39–0.92），变速段经 atempo、r 低、几 ms 偏差属正常。
- **实测对照**（拓竹 A1 开箱）：旧 v6 在 a_heavy 3/3 `best −1`（画面晚 1.2 帧，因序号搬运）；v7（`fps=30` CFR + `-bf 0`）66 个采样点 64 OK + 2 TIE + 0 BAD，a_heavy `active=10424 near=+0(−7.7 ms) best=+0`。
- **容器自查**（顺手看）：`ffprobe -v error -show_entries stream=codec_name,has_b_frames,start_time -of default=nw=1 final.mp4` → 视频 `has_b_frames=0`、`start_time=0.000000`；首包 `ffprobe -v error -select_streams v:0 -show_entries packet=pts,dts -of csv=p=0 final.mp4 | head -3` → `0,0` / `512,512` / `1024,1024`（本片视频时间基 1/15360；有 B 帧时首包 DTS 为负、pts≠dts）。要确认视频 elst 可十六进制看 moov：有 B 帧时视频 trak 的 `elst` 是 `media_time=1536`（0.1 s，时间基 1/15360），`-bf 0` 后是 `0`。
- 修法顺序：`build_cfr`（`-vf fps=30`）→ 重渲分段 → 音频 atempo/限幅链（同一套增益）→ mux 加 `-bf 0` → 重跑 frames/audio + elst + ebur128 + 解码 + 抽检 → 覆盖交付并更新 md5。**不要**只重渲视频而不重验音频：CFR 重采样挪动的音频起点、限幅器峰值都会变。

## 7. 真机展示审计 → 补拍清单

**判断口径：观众能不能看见真机在动**（板子、模块、线材、遥控器、手、镊子、电视画面）。
只有 AI 对话、终端滚字、网页表格的**不算**——观众看不到东西真的在动。
**不要**因为文字被裁切、边缘缺字就判"要重拍"。

做法：

1. 按口播把全片切成 10–20 个"主张段"（一段在讲一件事）。
2. 每段取 3 帧（头/中/尾），映射回源片时间：
   ```powershell
   python scripts/sample_frames.py --src input.mp4 --out audit --times 1224,1237,1266 --width 960
   ```
3. 每段判 `有 / 部分有 / 没有`，并写清楚"按口播本该看到什么"。
4. 段多时用 Workflow 并行：一个 agent 拿 3–9 帧 + 口播文案，返回结构化结论（`verdict/physical/device_behavior/what_missing`）。

**产出两份东西**：

- **能加回的**：源片里已经拍到的真机素材（通常就藏在你剪掉的空档里——相机源开着的那几段），列源时间，从原片插回去。
- **要补拍的**：真的没有的，写成 **B-roll 清单**——每条 5–30 秒、静音、按成片顺序排、注明"插在成片哪一句台词下"。不要让用户重讲一遍口播。

判断"缺"的时候先看两个常见原因：
1. 相机源（手机/摄像头那一路）在那几段被关掉了，屏幕上只剩聊天窗口；
2. 口播提到的动作压根没拍（例如说"按遥控器灯在闪"但没有任何灯的画面）。

## 8. 后期追加新素材（多源拼装）

补拍回来的片段要插进已经剪好的成片时，**不要**把成片当底再压一遍（多一次有损转码），直接从长源片重建：

1. **转写**：所有新片段抽成 16k 单声道 FLAC，放进**同一个 Kaggle dataset**，复用 FireRedASR2S kernel（把 notebook 里的 `NAMES` 换成新文件名，逐个跑 CLI，产物复制到 `/kaggle/working/<name>.srt`）。**不要退回本地 faster-whisper**——CPU 上一条 10 分钟素材要跑二十多分钟，而且中文标点不如 FireRed。
   ```powershell
   ffmpeg -y -v error -i new.mp4 -vn -ac 1 -ar 16000 -c:a flac -compression_level 5 new.flac
   kaggle datasets create -p ds_dir
   kaggle kernels push -p kernel_dir
   kaggle kernels output owner/slug -p out --file-pattern ".*\.(srt|json)$"
   ```
2. **统一规格**：手机素材（VFR、1080p HEVC、竖屏）先转成工程规格（如 3840×2160 / 30 fps / yuv420p / 48k 立体声）。竖屏用「模糊背景铺满 + 等比居中」：
   `split=2[bg][fg];[bg]scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,gblur=sigma=28[bgb];[fg]scale=-2:2160[fgs];[bgb][fgs]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30`
3. **收成最短区间**：`tight_windows.py` 把"要保留的时间窗"按字幕切成 ≤0.4 s 间隔的区间。窗口边界必须落在字幕边界上，脚本会把跨界的 cue 打成 `WARN straddles`，照着它调窗口，别让半句话被截断。
4. **按顺序拼**：`build_timeline.py` 吃一个 `seq`（`base` 用成片时间轴区间，`new` 用新素材的区间文件），一次产出 `pieces.json`、整片 SRT（基片字幕 + 新片字幕按偏移重排）和分块表。基片切点要落在**静音处**：先在基片 SRT 里找两 cue 之间的空隙，再看它离剪辑表区间端点有多远。
5. 渲染用 `render_pieces.py --pieces ... --inputs 源片 新片1 新片2 ...`，`src` 索引就是 `--inputs` 的顺序。

> 经验值：三段"起因"素材（159 s + 39 s + 276 s）收成 244 s 开场；GPIO 演示 9:40 只用 99 s；Kodi 成果演示 5:14 只用 141 s。
> 拼完先 `sample_piece_frames.py` 把每个新片段的**中点帧**拉成接触表，专门看有没有黑帧、跑偏的页面、和台词对不上的画面——黑帧和空镜通常就藏在某一段的两三秒里。

## 9. 响度统一（平台标准）

成片按平台口径交付：**整体 −14 LUFS integrated，true peak ≤ −1 dBTP**（抖音/B 站一类的归一化落点）。不同来源的素材电平差很大（手机录音常比录屏低 6–7 dB），先按素材对齐，再用总响度兜底。

1. **逐段测**（只解音频，4K 也很快）：`measure_piece_loudness.py` 对每个 piece 跑 `loudnorm=...:print_format=json`，拿 `input_i` / `input_tp`。
2. **按素材取中位数**作为该素材的静态增益（`gain = −14 − median(input_i)`，再按 `TP ≤ −1` 收紧）。**不要**逐段各自归一化——短片段里带停顿，测出来忽高忽低，一归一反而听得出"忽大忽小"。
3. **总响度兜底**：渲染时在 concat 之后挂 `loudnorm=I=-14:TP=-1:LRA=11,aresample=48000`，保证整片落点。
4. **验收**：`qa_loudness.py` 对成片逐段再测一遍，看中位数和落在 ±3 LU 之外的段数；跨素材的接缝（开场结尾、插入段前后）尤其要看。

**重渲母版后别忘了再归一**：`render_split.py` 只切不归一。若重新分段渲染了母版，烧字幕那一遍必须挂 loudnorm，否则成片会落在源片电平（本片 −18.3 LUFS）。单遍 loudnorm 也可能欠 1 LU（目标 −14 实测 −15.0）：先测，再用两遍 loudnorm（带 `measured_I/measured_TP/measured_LRA/measured_thresh/offset` + `linear=true`）落到 −14.x，必要时补 `volume=-0.3dB` 把 true peak 压到 ≤−1。只改音频时用 `-c:v copy` 重封装，不重编码视频。

**实测落点命令（红楼梦37/38，4K 30fps，766 段母版）**：先对母版音轨测一遍 `loudnorm`/`ebur128` 拿 `measured_*`，烧字幕这遍挂 loudnorm + −0.5dB 余量，再过 `alimiter` 压峰值（视频 `-c:v copy`）：

```powershell
ffmpeg -y -v warning -i master_vN.mp4 -vf "ass=plan/dialogue.ass,ass=plan/chapters.ass" `
  -af "loudnorm=I=-14:TP=-1:LRA=11:measured_I=-16.27:measured_TP=0.22:measured_LRA=5.80:measured_thresh=-26.44:offset=0.43:linear=true,volume=-0.5dB,aresample=48000" `
  -c:v h264_nvenc -preset p5 -rc vbr -cq 21 -b:v 0 -maxrate 25M -bufsize 50M -pix_fmt yuv420p `
  -c:a aac -b:a 192k -movflags +faststart final_subs_vN.mp4
ffmpeg -y -v warning -i final_subs_vN.mp4 -c:v copy `
  -af "alimiter=limit=0.8:level=0:latency=1,aresample=48000" -c:a aac -b:a 192k -movflags +faststart final_subs_vNb.mp4
# 验收：ffmpeg -hide_banner -nostats -i final_subs_vNb.mp4 -vn -af ebur128=peak=true -f null - 2>&1 | tail -14
# 漂移：python scripts/qa_cut_drift.py --out final_subs_vNb.mp4 --src input.mp4 --segments plan/segments.round3.json --windows 20
```

结果：−14.7 LUFS integrated / true peak −1.5 dBFS / LRA 4.9 LU（v5/v6/v7 三版完全一致）。**只改字幕重烧后**：抽 16k 单声道 `ffmpeg -i 成片.mp4 -vn -ac 1 -ar 16000 chk/cut_vN_16k.wav` 与上一版 md5 比较，一致即可证明音轨逐字节未变，直接复用上一版的 `cut_nano.json`（见 4.3）。

- **`alimiter` 必须带 `:latency=1`**（2026-12-20 实测）：默认 `latency=false` 时封装出的成片整体滞后 **+5.00 ms**（`qa_cut_drift.py` 直接报 lag +5.00 ms），`latency=1` 后漂移 0.06 ms（1 个 16k 采样点）。封装后必跑 `qa_cut_drift.py`，漂移 >1 个 16k 采样点（0.0625 ms，与交付前自检的「≤1 个采样点」同一门槛）不交付。
- 红楼梦42-43 实测（不加 `volume` 余量）：母版 −19.70 LUFS / TP +0.24 / LRA 4.70 → 烧录 pass 挂 `loudnorm=I=-14:TP=-1:LRA=11:measured_I=-19.70:measured_TP=0.24:measured_LRA=4.70:measured_thresh=-29.79:offset=0.70:linear=true,aresample=48000` → −14.2 LUFS / TP −0.7 → alimiter `limit=0.8:level=0:latency=1` → **−14.4 LUFS / LRA 3.3 / TP −1.6 dBFS**。
- **重建音频链后 true peak 必须重测**（2026-12-25 拓竹 A1 开箱 v7）：CFR 用 `-vf fps=30` 重采样后音频流拷贝起点从 +0.0 ms 变成 +0.9 ms，同一套分段增益 + `volume=6.1dB,alimiter=limit=0.55:attack=5:release=50:level=0:latency=1` 的成片 −14.3 LUFS / LRA 8.4 不变，TP 却从 v6 的 −3.0 变成 −1.9 dBFS（仍 ≤ −1 ✓）。凡是改了视频重采样或音频起点，都对最终 mp4 重跑 `ebur128=peak=true` 再看 TP。

> 实测：录屏源 I≈−24 LUFS、手机源 I≈−29~−30 LUFS，按素材中位数分别 +8 / +14 / +15 dB，总响度再归一到 −14。

## 10. 迭代成本：把「重渲一次 30 分钟」降下来

长片（20 分钟+ 4K）每返工一次都是半小时起步，能前置的全部前置：

1. **文字审计在渲染前**：全片 SRT 分 4–5 块并行审（同音词、叠字、技术词），只报「clear/likely」两级，逐条对照当前 SRT 校验命中再改。实测一次抓出 32 条，30 条可用。
2. **样式样张在渲染前**：见 5.3，10 秒真实素材 + 最长 cue，按候选字号各渲一版给用户选。
3. **母版/字幕分离**：先渲一版**不烧字幕**的母版（音频做满响度），字幕定稿后单独一遍 `-c:v` 重新编码烧 ASS（音频 `-c:a copy`；前提是母版已归一，否则这一遍要挂 loudnorm，见 §9）。文本/样式改动只触发这一遍，不再重跑多源 trim/concat 与响度链。**实测耗时（红楼梦38 4K 766 段）**：重渲母版 `render_split.py` 约 17 分钟、烧字幕+NVENCC 约 10 分钟、alimiter remux 秒级——改字幕重烧前先确认母版还在（母版 680MB 可留到交付确认后再清理），否则要多花 17 分钟重渲母版。
4. **HyperFrames 的定位**：3 分钟以内的 HTML 图文解说、标题卡、示意图动画用它（见 hyperframes 技能）；20 分钟真录屏剪辑仍用 ffmpeg + ASS，不要为了「新流程」把整片搬进浏览器渲染。

## 11. 底部章节进度条（三段式）

十几分钟以上的成片加一条贴底的章节进度条：观众既知道「看到哪了」，也知道「还剩几个章节」。
样张见 `assets/chapter_bar_sample.png`（v6 成片 10:00 处，第二章高亮状态）。

> **章节标题必须先问用户（2026-12-20 用户要求）**：按内容把全片分成几章、每章叫什么，先拟好整套方案（章数 + 每章标题，通常 4–8 章、标题尽量 ≤6 字；`chapter_bar.py` 不截断长标题，宽度按「章节秒数/总长×3840」估算、60px 字号每字约 60px——红楼梦37 首版 8 章长标题在 191px 的窄段溢出并与后章重叠，改成 7 章短标题才放下）列给用户确认或修改；**用户点头之前不生成 `chapters.ass`、不烧进成片**。用户改名后按 11.3 用定稿标题重生成并重烧。

### 11.1 规格（4K 3840×2160）

| 元素 | 规格 |
|---|---|
| 条带 | 画面最底部，高 **96px**、离底 2px；底色/透明度可配（v6 用黑色 40% `\alpha&H66&`） |
| 章节宽度 | 按各章真实时长等比例（不是三等分），条带本身就是时间地图 |
| 分隔线 | 章节边界处 4px 宽，普通标题色 + 50% 透明（`--sep-alpha 80`） |
| 章节标题 | 60px Microsoft YaHei 加粗；未到章节用 `--fg`（通常白），**当前章节用 `--active`**，标题在各自段落内居中 |
| 章节下划线 | 当前章节底部 6px `--active` 色条，左右各内缩 10px，只在当前章节显示 |
| 进度线 | 条带最上沿 6px `--active` 色，宽度 = 总宽 × 已播/总长，**每秒一个事件**推进 |

**颜色由剪辑者自己定，不要固定，也不用去取画面主色**：`--active` 按片子的气质和你要的视觉重点选一个强调色
（信息条要跳出来、又要压得住画面），`--fg` 通常白，`--band-color/--band-alpha/--sep-alpha` 按画面明暗调。
v6 用的是金色 `#FFD700`（ASS `&H00D7FF&`）+ 白色标题，这只是其中一种选择；下一条片子重新决定，不要照抄。

- 条带压住的是原画面最底部 96px，先确认没有关键 UI（聊天输入框/状态栏）。
- 进度线放条带最上沿、标题居中，两者不会互相遮挡；1 秒一格的粒度在 4K 上足够顺滑，整条 ASS 只有 ~1 500 个事件（几十 KB）。

### 11.2 生成

```powershell
python scripts/chapter_bar.py --duration 1467.433 `
  --boundaries 503.20,1224.60 `
  --titles "起因 · 电视盒子自由度低|改造 · Linux板子+红外模块|成果 · Kodi 影音机" `
  --active FFD700 --fg FFFFFF --band-color 000000 --band-alpha 66 `
  --out plan/chapters.ass
```

- `--boundaries` 是内部章节边界（不含 0 和总长），`--titles` 用 `|` 分隔，数量 = 章节数；`--titles` 必须是用户确认过的章节标题。
- 颜色：`--active` 当前章节色（剪辑者按片子气质自定）、`--fg` 普通标题色、`--band-color/--band-alpha` 条带底色与透明度、`--sep-alpha` 分隔线透明度。示例里的 `FFD700` 只是 v6 的选择，不是默认风格。
- 默认按 3840×2160、96px 条带、60px 字号；其它分辨率只改 `--width/--height`，纵向位置按底部相对计算。
- 产物是独立 ASS，**和字幕分开**：字幕改稿不用重生成进度条。

### 11.3 烧录与重新生成

烧在字幕之后、滤镜链最末：

```
[vc]ass='plan/program_scaled.ass',ass='plan/chapters.ass'[vs]
```

**时间轴一变就必须重算**：`--duration` 用新总长，`--boundaries` 从新章节时长重算。
实例（v6→v7 插回 11.133s）：总长 1456.30→1467.43，B2 1213.47→1224.60，B1 不变仍 503.20；
像素边界 X1 仍 1317、X2 3205，事件数 1468→1479。**只改字幕不改进度条，会导致高亮章节和实际内容错位。**

验收：在三个章节各抽一帧只裁底部 140px，确认「当前章节金色+下划线、其它白色、进度线位置≈时间比例」。

## 12. 边栏固定 SVG 人物（剧情驱动）

适用：讲解/剧情类成片，画面一侧有稳定空白带（录屏左侧文件列表、文档页边），希望人物跟着内容演，但不加真人、不加背景。围城6 实装：881.3s / 26439 帧，左侧 560×760 条带，方鸿渐、唐晓芙常驻，苏文纨按剧情探头；固定形象见 `assets/svg_characters_idle.png`，成片样张见 `assets/svg_story_sample.png`，参考实现 `scripts/svg_story/`。

**这是剧情类专用加法**：只在明确要「角色跟着剧情演」时用；笔记/读书类录屏的页边动效默认不要人物（用户明确说过「不是旁边有个小人」），不要拿这套当通用动效模板。

### 12.1 固定形象

- 每个角色在 `art.py` 里只画一次：固定脸型、发型、服装、配色、比例；全片共用一套坐标（560×760，脚底 y=740）。换节拍只换状态参数，**不重画人物**，否则脸型、衣服会逐段漂移。
- 状态参数：眼睛 `open/closed/happy/wide/teary/heart`，眉毛 `neutral/raised/angry/sad`，嘴 `smile/grin/open/frown/wavy/shout/small`，手臂 `down/up/wave/hips/shrug/letter/point/chest/face/glasses/hair`，道具 `letter/bundle/rain/sparkle/anger/tear/ring/bubble/dash`。全部是矢量图元，不引入位图。
- 线稿直接画在透明画布上，不加底色、卡片或环境背景；人物只占边栏，不压字幕与章节条。
- 换片时只改角色函数与配色，`scene_svg()` / `render()` / 节拍骨架不动。

### 12.2 节拍表

- `story.py` 的 `BEATS` 是唯一剧本：37 项 `{name, start, end, fang={...}, tang={...}, su={...}}`，覆盖全片，切点跟口播内容走，不是固定间隔。
- 数值参数 x/y/scale/rot/look 在节拍边界做 0.45s smoothstep 过渡；表情等离散状态在边界切换。底层再叠呼吸（±2.2px / 6s）、眨眼（0.14s / 5.6s）和 19s 循环的空闲小动作（推眼镜/耸肩/撩头发），避免人物像静态贴图。
- 对白气泡 `BUBBLES` 只给关键词（写信、假学历、不进去了、退信、再见），按台词时间出现；雨、怒气、戒指、飞信封等效果挂在节拍上，不对每句台词都做。
- 先 `python story.py preview` 出 20 张 stills 拼接触表，表情和构图在静帧阶段定稿，再渲染 2.6 万帧。

### 12.3 渲染与叠加

每帧 `scene_svg()` → cairosvg 560×760 RGBA PNG（`overlay_story/f%05d.png`），多进程按帧区间分块（6 个 worker 左右）。叠在**无人物母版**上（字幕、章节条已烧好），只做一次 overlay：

```powershell
ffmpeg -i master_nochars.mp4 -framerate 30 -i overlay_story/f%05d.png `
  -filter_complex "[1:v]format=rgba[ov];[0:v][ov]overlay=0:1302:shortest=1:format=auto,format=yuv420p[v]" `
  -map "[v]" -map 0:a -c:v h264_nvenc -preset p5 -rc vbr -cq 21 -b:v 0 -c:a copy out.mp4
```

- 4K 位置：画布脚底 740 + overlay y 1302 = 成片脚底 **2042**；章节条顶 2062，留 20px；字幕起点 ≥786、下缘约 1980，和 x 0–560 的人物带不重叠。
- **绝不能在已带人物的版本上再叠**（否则人物叠两遍）。音频 `-c:a copy`，成片音轨 MD5 必须与母版一致。

### 12.4 质检

- 10 个节拍点对比母版同一帧的人物区（x 0–560，y 1302–2062）：变化像素 > 2 万才算人物真的在演；同一批抽帧里人物区变化应随节拍不同，不是每帧一样。
- 字幕区（约 x 700–3140，y 1700–2000）mean < 2、p99 < 10；章节条区（y ≥ 2062）mean < 2；音频 MD5 与母版一致；全量解码 0 错误；帧数 = 总长 × 30。
- `story_sheet.py final` 出成片接触表，逐格看人物、字幕、章节条三者不打架。

### 12.5 踩坑

- 人物脚底压到章节条：脚底 2042 对条顶 2062 只有 20px；画布高度或 overlay y 一改就要重算。
- 每个节拍重新生成人物会导致脸型/衣服漂移；固定形象只能改状态参数。
- 渲染 2.6 万张 PNG 后再 overlay，不要在 4K 滤镜链里逐帧画 SVG（慢一个数量级）。
- PNG 序列必须给 `-framerate 30`，`shortest=1` 防止尾帧多出；多进程按帧段分块，每块只写自己的帧文件。
- 先 preview 后全量：表情词表和构图在 stills 阶段改，成本是秒级，不是半小时。

## 13. 交付封面（三比例必备）

每条成片交付都要带三张封面：**16:9（1920×1080）、4:3（1440×1080）、9:16（1080×1920）**，不是可选项。投抖音主页/小红书时再加一张 **3:4（1080×1440）**。

- 每张一个 HyperFrames 工程（`covers/cover169|cover43|cover916/`）：`index.html` 是完整文档，root 上写 `data-no-timeline` 和 `data-width/data-height`，尺寸与目标画幅一致。
- 出图：`npx hyperframes snapshot covers/cover43 --at 0 --no-end --output covers/out43`，取 `frame-00-at-0s.png`；三张分别出，不要用一张裁三份。
- 文案：主标题 6–8 字 + 一句钩子；一个主特征占画面 40%+，不塞小字，缩到 320px 宽仍要读得清（主特征必须大、显眼，宁可删字也不要缩小）。**封面主标题 / 视频标题的文案先列候选给用户确认（§15），确认前不出图。**
- AI 背景（Codex image_generation 或 ChatGPT 生图）：prompt 写明 `16:9 landscape` / `4:3` / `vertical 9:16`，并写 `no text, no letters, no Chinese characters, no watermark`；同时指定 `left half / upper-left / top third mostly empty` 给标题留白。中文大字交给 HyperFrames 排版，AI 生成的汉字容易糊。
- 出图后全尺寸逐字验字，错字重出；验过的原图用 `scripts/resize_covers.py` 缩到平台标准尺寸并命名成 `covers/cover_169.png` / `cover_43.png` / `cover_916.png` / `cover_34.png`（3:4 可选；`--thumb-dir covers/thumb` 另出 320px 缩略图验可读性），再由 `package_delivery.py` 复制进 `上传\<stem>_封面_16x9.png` / `_4x3` / `_9x16` / `_3x4`——交付目录不再有 `03_封面/` 子目录（见「交付目录」）。
- **抖音双尺寸（2026-12-08 用户指出「抖音竖屏封面比例不对」）**：信息流竖版是 9:16（1080×1920）；个人主页/作品墙是 **3:4（1080×1440）**，平台会从 9:16 中间裁掉上下各 240px。投抖音主页或小红书时单独出一张 3:4（AI 按 3:4 重排：主体在上、三行标题在下，不放边缘），文件名带 `_3x4`。
- **ChatGPT 全 AI 封面（图上直接出中文，2026-12-09 用户要求「让 ChatGPT 生成封面，写到技能」）**：Codex CLI 的 `image_generation`（`codex features list` 确认 `image_generation stable true`）能一次生成「背景 + 中文标题」成品，红楼梦 34–35 四张全部用它出。流程：
  1. 每个比例写一个 prompt 文件，画幅写第一句：`16:9 landscape (1920x1080)` / `4:3 (1440x1080)` / `vertical 9:16 (1080x1920)` / `portrait 3:4 (1080x1440)`。
  2. 标题逐字列出（含换行与颜色），并写死 `only the exact characters specified above, no other Chinese characters anywhere, no red seal, no stamp, no watermark, no English words, no pinyin`。
  3. 运行 `codex exec --skip-git-repo-check -C . - < prompt_169.txt`。成品在 `~/.codex/generated_images/<session-id>/exec-*.png`（日志开头有 `session id:`）。**默认四比例并行一次出，不要串行**（2026-12-27 用户：「这个有必要串行吗？」——串行只是旧脚本「扫 generated_images 目录按 mtime 找最新图」的将就写法，没有别的原因）：每个比例起一个 `codex exec` 进程、各写各的日志 `codex_<ver>_<tag>.log`，跑完从各自日志的 `session id:` 去 `generated_images/<session-id>/` 取自己的 png；同一个只读 covers 目录 3 个并行实测全部成功（192–267 s，并行总耗时约 3–5 分钟，串行约 8 分钟）。若日志报 `tls handshake eof`，先查对应 session 目录是否已出图再决定是否重跑（2026-12-08 曾报错但图已生成）。只有标题文案还没跟用户确认、或刚改过文案没把握时，才先出 16:9 + 9:16 验字后再补 4:3 + 3:4。**模型用目录里最新最强的那个**（2026-12-27 用户「用那个最强的最新的模型」）：`codex debug models`（或 `~/.codex/models_cache.json`）看目录 priority/description——当天为 `gpt-6.3-astra`（"Our most capable and intuitive model"），调用 `codex exec --skip-git-repo-check -m gpt-6.3-astra --effort high -c approval_policy="never" -i … -`。模型目录跟 CLI 版本走：npm 全局 CLI 停在 0.164.0 时目录里没有 6.2/6.3，强传 `-m gpt-6.3-astra` 会报 `model_not_found / model_not_in_accessible_catalog`；先 `codex update` 升到 0.180.0（装完命令可能不退出，`npm ls -g @openai/codex` 确认版本后 TaskStop 即可）。0.180.0 弃用 `-c model_reasoning_effort`（改用 `--effort high`），且默认 approval on-request 会让 exec 里的命令立即被拒、甚至挂住无输出，加 `-c approval_policy="never"`；有的比例会连出 2–5 张候选，取该 session 目录里最后一张。
  4. **Codex 自报「某字字形有误」不可信**：本次 16:9 / 4:3 / 9:16 它都说「黛」错了，实际 2× Lanczos 放大逐字核对全部正确。必须自己裁标题/副标题区放大验字，以肉眼为准。
  5. 模型输出是原生比例（如 1672×941、941×1672），交付前用 Lanczos 缩放到平台标准尺寸（1920×1080 / 1440×1080 / 1080×1920 / 1080×1440）：`python scripts/resize_covers.py --out-dir covers --thumb-dir covers/thumb --in 169=covers/raw/cover_169_v1_raw.png --in 43=covers/raw/cover_43_v1_raw.png --in 916=covers/raw/cover_916_v1b_raw.png --in 34=covers/raw/cover_34_v1_raw.png`，产物即 `covers/cover_169.png` / `cover_43.png` / `cover_916.png` / `cover_34.png`（`package_delivery.py` 的源文件名）。
  6. 验字发现错字时：先重跑生成（改 prompt 强调该字），仍错再退回「AI 背景 + HyperFrames 排字」。
  7. **实物截图作参考（2026-12-19 用户规则，适用于所有 Codex / ChatGPT 生图）**：除「讲解书」类纯原理/概念讲解（没有对应实物）外，**一律要附上实物截图**；电子相关内容**必须**有实物截图。做法：先从源片/成片抽帧（`ffmpeg -ss T -i src -frames:v 1`）挑 2–3 张能展示实物全貌的帧、裁掉人手/腿脚/杂物，再 `codex exec --skip-git-repo-check -C covers -i ref1.jpg -i ref2.jpg -i ref3.jpg - < prompts/ref_prompt_<tag>.txt`（`-i` 要在 `-` 之前，prompt 走 stdin；**参考图一次最多 5 张**——2026-12-27 拓竹 A1 底盘封面给 7 张报 `referenced_image_paths must contain at most 5 paths`，codex 仍会硬出但用了哪几张不可控，prompt 里的 Photo 编号要与实际张数一一对应；多个 `codex exec` 可并行，见第 3 条）。prompt 写明 `the attached photos are real frames from this video … the source of truth for the still life`，列出必须保留的真实物件，并写 `Remove the person completely — no legs, no feet, no hands`。实测（DIY 告别片）：模型会把真实面包板/杜邦线/线圈炮/3D 打印机器人/键盘/电池组按实物重排并重打暖光；纯文字直出只会画出想象中的通用模块。16:9 / 4:3 若标题偏小，加「FILLING the left half … line 1 spanning about 85-90% of the left half」再出一版。**换封面里的对象时**（2026-12-27 用户「封面图的小车换成真实小车」：v1 封面上的小车是 AI 从 FreeCAD 截图画出的紫色 CAD 全息爆炸图）务必把旧对象的参考帧从 `-i` 撤掉、只带新对象的实拍参考，并在 prompt 里点名不要旧对象（「Do NOT draw any CAD hologram…」）；源片摄像头画中画（圆窗，4K 帧裁 1300×1300）也是可用的实物参考帧来源（本例真实平衡车只在源片 19.5–25.0 s 画中画里出镜）。
8. **实拍 / 开箱 / 产品类封面：AI 版 + 成片真帧版，两版全出给用户选（2026-12-25 用户要求；拓竹 A1 开箱的 AI 版曾被一句「这封面不真实」打回）**：实拍类只出 AI 摆拍有返工风险，只出真帧版又少了 AI 的视觉冲击——**默认两版各出四比例，一起给用户挑**，用户选定哪版再按哪版交付，不要自己替用户二选一。
   - **A. AI 版**（按上面「ChatGPT 全 AI 封面」流程，配第 7 条实物参考）：用成片真帧当参考（`-i` 2–3 张：整机+成品、手持成品特写、开箱瞬间；prompt 写明 `these photos are real frames … the source of truth`，去掉人手），Codex CLI 出 169 / 43 / 916 / 34（可并行，见第 3 条），逐字验字 → `resize_covers.py --out-dir covers/ai --thumb-dir covers/ai/thumb --in 169=… …` 缩到标准尺寸，产物留档在 `covers/ai/cover_<tag>.png`（缩略图 `covers/ai/thumb/`）。拓竹 A1 那次的教训：AI 把真机重排成「棚拍摆件」——屏幕 UI、机身姿态、物件摆放都和实拍对不上，被用户一句「这封面不真实」打回；做 AI 版要尽量贴参考帧（保留真实配色、屏幕 UI、摆放角度，别换场景/重打光），否则就是白出一版。
   - **B. 真帧版**：从交付成片抽 3 张真帧 `ffmpeg -y -v error -ss T -i 成片.mp4 -frames:v 1 covers/final_frames/fXXX.png`——**整机+成品+屏幕**（主角帧，16:9/4:3 满幅 + 竖版横幅）、**手持成品特写**、**开箱瞬间**；底部有章节条时脚本默认保留顶部 1026 行（@1080，章节条从 y=1030 起，避免进度条进封面）。一条命令出四比例 + 320px 缩略图：
     ```powershell
     python scripts/real_frame_covers.py --printer covers/final_frames/f6390.png --piece covers/final_frames/f7419.png `
         --box covers/final_frames/f780.png --line1 "拓竹 A1 开箱" --line2 "从拆箱到打出第一件" --out-dir covers/real
     ```
     - 16:9 / 4:3：整机真帧满幅（4:3 居中裁 x=1000；169 按高度放大到 1080 再居中裁 1920），左上两行标题压顶部黑色渐变蒙版；字号 150/140（4:3 为 140/128）、描边 10/9，Noto Sans SC Black（`C:/Windows/Fonts/NotoSansSC-VF.ttf` + `set_variation_by_name('Black')`），第一行白、第二行金 `FFC818`，黑描边 + 高斯阴影。
     - 9:16 / 3:4：深色标题栏 368 / 348 px（居中两行标题 + 底部 6 px 金线）+ 整机横幅（1080×770 / 1080×540）+「成品｜纸箱」两格（540×770 / 540×540），6 px 分隔。
     - 可调 `--gold --font --weight --printer-cx --piece-cx --box-cx --clean-h --ratios`；4K 帧（W=3840）自动按宽度缩放坐标。
   - **落盘与选版**：两版同尺寸同命名，分别留档在 `covers/ai/` 与 `covers/real/`；用户选定一版后把该版四张复制成 `covers/cover_169|43|916|34.png`（`package_delivery.py` 读的就是这组名），另一版留在 `covers/` 子目录并在剪辑报告里记两版 md5。**两版都要**放大验字（`covers/zoom/`）+ 320px 缩略图目检（主标题可读、无错字）。
   - 只有纯讲解 / 概念 / 剧情类（没有实拍可用）才只出 AI 版。

## 14. 动效增强版（AI 编导 + ASS 叠加）

适用：成片已烧字幕，用户要「加动效」「让某个模型来剪」「看看动效效果」。不重剪口播，只在成片上叠一层动效。
2026-12 实测：Kimi K3.1 Pro 为 6:22 成片设计 40 个动效一次通过，用户认可并固化成本节。

### 14.1 流程

1. **准备输入**：成片字幕（`dialogue_final.srt`，编号即 cue）+ 全片联络表（`ffmpeg -vf "fps=1/14,scale=480:270,tile=4x7"`）+ 8–10 张关键帧（1280 宽）。
2. **设计**：`ask_llm_effects.py --srt dialogue_final.srt --frames-dir frames/ --template prompt_template.md --out kimi_plan_raw.txt --no-thinking`，模型输出 JSON（cue/offset/duration/type/文案/region/理由）。
3. **校对**：抽对应时刻帧核对 callout region 是否真圈住目标 UI；把踩进字幕带的框改到安全区；flash 挪进静音空档。
4. **编译**：`compile_effects.py --srt dialogue_final.srt --plan kimi_plan.json --out plan/effects.ass --manifest effects_manifest.json`。
5. **渲染**：在**已烧字幕的成片**上叠 ASS（不要在母版上）：`ffmpeg -i final_v2.mp4 -vf "ass=plan/effects.ass" -c:v h264_nvenc -preset p5 -rc vbr -cq 21 -b:v 0 -maxrate 25M -bufsize 50M -c:a copy final_fx.mp4`。音频 `-c:a copy`，不重跑 loudnorm。
6. **质检**：`qa_frames.py --video final_fx.mp4 --manifest effects_manifest.json --out-dir qa`，接触表逐格看；全解码 0 错误、帧数一致。
7. **交付**：交付目录按「交付目录」口径只留 `上传\` + `原始录屏\`——4K 动效版成片放进 `上传\`（文件名带 `_动效版`），不放 1080p 预览；`effects.ass`、方案 JSON、`动效清单.md`（逐条时间/类型/文案/设计理由）留在 `Agent-Videos\<项目>\` 工程目录。

**时间轴重剪后怎么同步**：动效按 cue 编号锚定，只要字幕条数/编号不变，直接拿**新字幕 SRT** 重跑第 4 步编译，再按第 5 步叠在新成片上；`动效清单.md` 的时间由脚本按新 SRT 重生成；不要重跑 LLM 设计。实测 6:22 → 4:57.8 二轮紧剪后，同一份 40 条方案仍编译出 146 个事件，重渲后抽帧 40/40 命中。

### 14.2 9 种原语在 ASS 里的实现

| 原语 | 实现要点 |
|---|---|
| pop_card | 圆角矩形两层绘制（`\p1` + 贝塞尔角；深色填充 `\1c&H33140E0A&`，金描边 `\bord3\1a&HFF&`）+ `\fad`；文字 `\an7` 绝对定位 |
| stamp | 240px 金字，`\fscx55` 起步 + `\t(0,150,\fscx114\fscy114)` + `\t(150,260,\fscx100\fscy100)` 两段回弹 |
| checklist | 一张卡片 + 每项独立事件错峰 0.55s 淡入；✓ 金色、条目白色 |
| callout_box | 金描边矩形（region 归一化→像素，y1 夹到安全下界）+ 标签卡 + 指示线 |
| arrow_label | 标签卡 + `m..l..` 线 + 三角箭头（atan2 算角度） |
| compare | 单事件两行：`\N` 换行 + 行内 `\c` 覆盖（× 红 / ✓ 金） |
| underline | `\org(中心)` + `\fscx0→100` 展开，y≈0.779H（字幕带上沿之上） |
| chapter_flash | 全屏白矩形 `\alpha&H50&` + `\fad(120,180)`，只放静音间隙 |

默认字号（4K，用户 2026-12-08 要求「动效的字要大些」后定档）：卡片主文案 **120**、副文案 64、清单 92、对比 96、盖章 240、标签（框选/箭头）60；字幕是 108，动效主文案不小于字幕。

### 14.3 Kimi / Moonshot 实测要点

- 端点 `https://api.moonshot.cn/v1/chat/completions`；`.ai` 域不吃同一把 key。
- 模型 `kimi-k3.1-pro-highspeed`：1M 上下文，图像按 data URL 塞 `image_url`；关键帧 1280 宽足够。
- **默认思考且 effort=max**：实测 `max_tokens=16384` 全烧在 reasoning，`finish=length`、正文为空 → 用 `"thinking": {"type": "disabled"}`。
- temperature 约束：thinking 开只许 1；关只许 0.6（400 报错会明说）。
- 长输出走 `stream: true` 的 SSE 逐块读，避免整段读超时。
- 输出偶发用 `items` 代替 text/subtext（compare），编译器两种都接。

### 14.4 ASS 落地两个必踩的坑

- **Dialogue 行必须 10 个字段**（Layer,Start,End,Style,**Name**,MarginL,MarginR,MarginV,Effect,Text）。少一个 Name 字段，libass 会把 override 块当正文画出来（实测满屏 `\pos(0,0)\bord0...` 字面文字）。
- **抽帧核对必须 `-copyts`**：`-ss` 在 `-i` 前会把 PTS 归零，ASS 事件一个都不命中，接触表全是空叠加。

### 14.5 验收

- 每条动效中点附近抽帧：文案对、位置对、不压字幕带 / 人像；框选与参考帧 UI 对齐；flash 在静音处；同一时刻无两卡重叠。
- 全解码 0 错误、帧数 = 时长 × fps；音频未重编码（响度沿用字幕版）。

## 15. 交付后自动更新标题（必须，2026-12-09 用户要求「剪好视频，自动更新标题」；2026-12-20 补：标题文案先问用户）

**标题文案由用户定（2026-12-20 用户要求「每章节标题和视频标题都必须先问我」；同日补充「你只需要问我章节和标题名」——只问这两样，不问交付形态/丢弃区间）**：出封面、定成片名之前，按片子内容拟 2–4 个视频标题候选（主标题 6–10 字 + 照例的斜杠回数后缀「／红楼梦N回」，如「凤姐戴绿帽，其假看官瞧／红楼梦44回」，风格见 §13 封面文案规则），连同章节标题整套方案（§11）一起列给用户，用 AskUserQuestion 或文字请用户选/改；**用户确认之前不出封面、不定成片名、不烧章节条**。用户自写主标题照用原话。**视频标题照例是「主标题／红楼梦N回」**（2026-12-20 用户：「标题后面照例是斜杠红楼梦几回」）：成片名 / SRT / 封面文件名用全角 `／`，上传信息.txt 标题行用半角 `/`，封面 = 主标题（两行）+ 顶行小字「红楼梦N回」；N 按实际讲授范围核验。红楼梦44 首次交付只用了用户原话主标题、漏了后缀，用户补充后 `retitle_v1.py` 改名返工（成片/SRT/封面字节未动，无需重烧）。红楼梦42-43 剪辑者自己拍板了「攒金庆寿，撮土为香／红楼梦42-43回」和 6 章标题（开场·金兰契|母蝗虫|凑份子|凤姐算计|尤氏还钱|宝玉祭金钏），烧完交付后被用户纠正。

用户选定后，定剪并验收通过时自动同步更新三处，不等用户再问：

- **成片名**：`主题_核心内容_版本_时长.mp4`（如 `红楼梦34-35_一双旧手帕喜悲笑惧愧_4K_6m38s.mp4`），时长按最终成片取到 0.1s。
- **范围核验（2026-12-09 用户当场质疑「你确定是32回？」）**：标题/封面里的回数、集数、章节范围必须按**实际讲授范围**核验——以讲师自报的回目（开场 + 逐回）+ 屏幕回目帧为准；前情回顾、「前面两回中」「后文」预告、片尾滚到的下一回都不算覆盖。本次讲座开场 00:59 自报「三十四回」、54:11 自报「三十五回」，32–33 只是前情、36 只在片尾滚动，正确范围是 **34–35 回**，曾误标 32–36（照零散提及扩大范围）导致四张封面和全部文件名返工。
- **会话标题**（Claude 桌面端）：调用 `mcp__ccd_session_mgmt__set_session_title`（`session_id: "self"`），格式 `主题 + 核心内容 + 紧剪 + 时长`（如「红楼梦34-35 宝玉挨打之后 紧剪 6:38」；主题已含回数，不重复「／红楼梦N回」后缀）。应用自动生成的标题会被直接替换；用户手动改过的标题会先弹确认，如实告知。
- **一致性**：封面主标题、会话标题、成片名三者同一套文案；任何一处改名，其余两处同步改。上传夹不放旧版（新版覆盖同名文件，旧版 md5/字节数记进工程目录 `剪辑报告.md`）；归档/清理按「交付目录」口径。
- **时机**：定剪、响度、字幕、封面全部验收通过之后，写交付报告之前；报告引用的标题与成片名用同一字符串。

## 16. 片尾链接卡：用户提到的链接 → 片尾「链接 + 二维码 + 怎么用」（2026-12-27 用户要求）

**规则（用户原话）**：「以后要记住我说过的链接都在视频末尾以二维码和链接的形式出现，单独告诉观众怎么去弄」。只要口播、画面或需求里提到一个给观众用的链接（GitHub 仓库、文档、下载页、工具官网…），成片**片尾必须加一张链接卡**：写明链接地址（看得见、可复制）+ 二维码 + 「怎么用」1–3 步，单独告诉观众去哪里、怎么弄。示例：让Agent操作拓竹A1 片尾卡 = 标题「Bambu Printer MCP」+ `https://github.com/DMontgomery40/bambu-printer-mcp` + 大二维码 + 三步（扫码进仓库看 README → 把链接复制给 Agent，说「安装这个 MCP」→ 打印机开局域网+开发者模式，按 README 填 IP/访问码）。

- **链接逐字抄自源片**：从源片帧里（浏览器地址栏 / README / 聊天记录）抄 URL，不凭记忆写；用户没明说具体 URL 时，先核对源片帧（截一帧读地址栏），拿不准就在出卡前把 URL 发给用户确认。卡片上写清仓库/工具名、一句话用途、可复制链接。
- **出卡**：`python scripts/end_link_card.py --url <URL> --title <工具名> --subtitle <一句话> --steps "第一步|第二步|第三步" --footer <补充/指路> --out plan/endcard_xxx.png --preview plan/endcard_xxx_preview.jpg`。输出 3840×2160 PNG：深绿渐变 + 拓竹绿强调 + 白色二维码卡（左栏：标签 / 标题 / 副标题 / 等宽粗体链接 / 编号步骤；右栏：二维码 + 「扫码打开链接」；底部小字指路「安装演示见 mm:ss 起」）。脚本自动从 4K / 1080p / 720p 三档缩图**回读二维码**（cv2.QRCodeDetector）确认可扫，回读不过直接退出；回读≠真机，有条件用手机再扫一次。二维码 `qrcode`（ERR_CORRECT_M、border=4 静区、整数像素/模块，4K 下 ≥ 18 px/模块；48 字符 URL 约 41 模块 × 24 px）。
- **版式**：左栏文字宽 ≤ 二维码卡左边 − 80 px，链接/步骤字号自动收缩到一栏内；步骤一条 ≤ 25 字、最多 3 步；卡上没有字幕和章节条（字幕 ASS、章节条 ASS 都停在原时长），卡上文字全部烧死在 PNG 里。
- **烧录：在烧录 pass 里叠卡，不要单独 concat 卡段**（SPS/PPS/时基不一致会花或音轨断层）：

  ```powershell
  ffmpeg -y -v warning -i master.mp4 -loop 1 -framerate 30 -i plan/endcard_mcp.png -filter_complex "[0:v]tpad=stop_mode=clone:stop_duration=6[v0];[v0][1:v]overlay=0:0:format=yuv420:enable='gte(t,252.366667)'[vbg];[vbg]ass=plan/dialogue_v1.ass,ass=plan/chapters.ass,format=yuv420p[v];[0:a]loudnorm=I=-14:TP=-1:LRA=11:measured_I=...:linear=true,aresample=48000,apad=pad_dur=6[a]" -map "[v]" -map "[a]" -t 258.366667 -c:v h264_nvenc -preset p5 -rc vbr -cq 21 -b:v 0 -maxrate 25M -bufsize 50M -pix_fmt yuv420p -r 30 -bf 0 -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv -c:a aac -b:a 192k -movflags +faststart final_subs_vN.mp4
  ```

  - **`tpad=stop_mode=clone` 必须先加**：overlay 的主输入一 EOF 整条滤镜链就停，不续主画面卡片根本叠不上。tpad 克隆最后一帧 6 s，overlay 用 `enable='gte(t,<原时长>)'` 把卡片盖上去（用 6 位小数，如 `252.366667`）；`format=yuv420` 防 overlay 协商成 rgb。
  - **`apad=pad_dur=6` 必须配 `-t <总时长>`**：apad 不封顶会一直补静音；`-t` = 原时长 + 卡片秒数（6 位小数），总帧数 = 总时长 × fps（例：7571 + 180 = 7751 帧 = 258.366667 s）。响度 `measured_*` 仍填母版原段实测值（片尾是静音，ebur128 门控不计入 I，实测 I / LRA / TP 不变）；`alimiter=limit=0.8:level=0:latency=1` 封装 pass 照旧。
  - 字幕 ASS / 章节条 ASS / 交付 SRT **都不加卡片段**（最后事件停在原时长，卡片上无字幕、无章节条）。
  - 烧后验收：`nb_frames = 原帧数 + 卡片帧数`、`-t` 后的时长对上、卡片中点抽 1 帧 + 从成片缩到 1080p 回读二维码、全解码 0 错误、`ebur128`、`qa_cut_drift.py`。复听门禁：音轨 = 原成片音轨 + 尾部静音，交付 mp4 抽 16k wav 与原预演 wav 比**前缀 md5**（前 N 个采样逐字节一致即可复用 `cut_nano.json`；不一致就对成片重跑 Nano）；`qa_cut_drift.py --segments plan/segments.round3.json` 仍只覆盖原段。
- **连带更新**：成片变长了 → `package_delivery.py` 自动时长标签（如 `_4K_4m18s.mp4`；旧时长 mp4 先清出 `上传\`）、会话标题、`上传信息.txt`（写明片尾有链接卡：链接 + 二维码 + 怎么用）、`剪辑报告.md`、记忆。
- 回归：2026-12-27 让Agent操作拓竹A1 首次实装（`end_link_card.py` 出 `plan/endcard_mcp.png`，二维码 41 模块 × 24 px（4K）；4K / 1080p / 720p 回读全 OK；burn pass 叠加 7571 → 7751 帧 = 4:18.37；片尾 6 s 静音，前缀音频 md5 与原预演一致）。同日 v3（音画同源 + 删口误段 1.9 s，§4.4）复用同卡与同命令：`enable='gte(t,250.466667)'`、`-t 256.466667`、loudnorm 换 v3 母版实测（−21.59/−1.69/3.80/−31.67/0.46）、`-bf 0`、`alimiter latency=1` → 7514 + 180 = 7694 帧 = 4:16.47，交付件 4K/1080p/720p 回读全 OK。

## 17. 隐私打码与 OCR 回扫（用户要求给手机号 / 工号 / 账号等打码时；OCR 首选 rapidocr 3.10.1 + PP-OCRv6 small）

**触发**：用户要求给手机号、工号、账号、地址等打码（2026-12-27 投诉中国移动退 120 块，用户原话「所有我关于手机号的都要打码。包括182 1576」——号码被拆成 `182` `****` `1576` 三段，每一段都要遮；同页工号 `OP2649182` 一并遮）。**遮挡做在源片阶段**（`src_cfr.mp4 → src_redacted.mp4`，之后剪辑 / 渲染全部用 `src_redacted.mp4`，成片自然继承），不要在最终烧录 pass 里补叠。**打码后必须全帧 OCR 回扫，PASS 才可交付。**

### 17.1 OCR 引擎：首选 rapidocr 3.10.1 + PP-OCRv6 small（2026-12-28 用户定稿）

- 首选 **`rapidocr==3.10.1`（内置 PP-OCRv6 small det+rec ONNX）+ `onnxruntime==1.26.0`**，CPU。旧栈 `rapidocr_onnxruntime 1.4.4`（PP-OCRv4）只作回退。选型与 50 帧对比见工程 `调研/OCR选型调研.md`（v6-small：OP 12/12、蓝头 6/6 且多尾 0 从 6/6 降到 2/6、底部 9/9、红屏手机 / 工号误报 0、2 线程 mean 0.99 s/帧，吞吐为旧栈 1.83×）。
- **独立 venv，不要装进 FunASR / torch 的系统 Python**（会打架）：

  ```powershell
  python -m venv 调研/venv_ocr
  调研/venv_ocr\Scripts\python.exe -m pip install rapidocr==3.10.1 onnxruntime==1.26.0
  # 跑 OCR 脚本一律用这个 venv 的 python；显式 OCR_ENGINE=v6small / --require-v6small 时导不到 v3.x 会直接报错拒绝回退 v4
  # （2027-01-02 起硬规则；OCR_ENGINE=auto 才允许回退）。多进程 spawn worker 一律在日志打印 engine=v6small 并用 verify_redaction --expect-eng v6small 核验。
  ```

  venv 约 300 MB，留在工程 `调研/venv_ocr` 复用（代码 / 环境留工程目录，不进交付夹）。
- **RapidOCR 3.x API 要点**（`scripts/ocr_engine.py` 已封装 `make_engine(threads, preferred=None, strict=False)` → `(eng, name)` 与 `run(eng, name, img)` → `[{text, score, box[8]}]`；环境变量 `OCR_ENGINE=v6small` 现在为**严格模式**：导不到 `rapidocr 3.x` 直接抛 `RuntimeError` 拒绝回退 `legacy`（防止系统 Python 起的 spawn worker 悄悄用 PP-OCRv4 跑完还没人发现）；只有 `OCR_ENGINE=auto`（默认未指定）才允许回退）：

  ```python
  from rapidocr import RapidOCR
  from rapidocr.utils.typings import LangDet, LangRec, ModelType, OCRVersion
  eng = RapidOCR(params={
      "Global.log_level": "warning", "Global.use_cls": False,
      "EngineConfig.onnxruntime.intra_op_num_threads": threads,
      "EngineConfig.onnxruntime.inter_op_num_threads": 1,
      "Det.ocr_version": OCRVersion.PPOCRV6, "Det.model_type": ModelType.SMALL, "Det.lang_type": LangDet.CH,
      "Rec.ocr_version": OCRVersion.PPOCRV6, "Rec.model_type": ModelType.SMALL, "Rec.lang_type": LangRec.CH})
  ```

  - 枚举参数**必须传 Enum**（`OCRVersion.PPOCRV6` / `ModelType.SMALL` / `LangDet.CH` / `LangRec.CH`），传字符串报 TypeError；`Global.use_cls=False` 跳过方向分类（录屏帧都是正的，省时间）。
  - 返回对象 `.boxes`（无框时为 `None`）/ `.txts` / `.scores`；框是 4 点多边形，展平 8 浮点 `[x,y]*4`；`--scale` 缩图 OCR 时坐标要除以 scale 还原到全分辨率。
  - 旧栈 `rapidocr_onnxruntime` 返回 `(res, elapse)` 元组，`ocr_engine.run` 已归一成同一格式。

### 17.2 流程（五步）

1. **敏感窗口全帧 OCR 定位**：源片先转 CFR（§5.1）；粗扫 `scripts/ocr_scan_par.py --src src_cfr.mp4 --out-dir redact/ocr_scan --n-frames N --step 6 --scale 0.75` 或密集全帧扫 `scripts/ocr_dense.py --src src_cfr.mp4 --out-dir redact/ocr_dense --windows "0:N" --workers 5 --threads 2`（本案 1485 帧），看 `s%05d.json` 的 `frame`（CFR 源帧号）定位敏感文字出现在哪些帧。抽查单帧用 `scripts/ocr_pick.py --src src_cfr.mp4 --frames 4372,4400 --out redact/pick/p.json [--crop x0,y0,x1,y1]`。敏感窗口 = 命中帧 ± 缓冲、并到切点之外（滑动 / 转场帧常没有字但必须扫）。
2. **定遮挡框**（`plan/redact_plan.json`）：每框 `{label, tag, f0, f1, rect:[x0,y0,x1,y1]}`（矩形含端点像素，源帧号含 f0/f1），`color` **随应用底色选且必须不透明 `t=fill`**：深色/手机 App 用 `"0x18181A"`，白底笔记软件（如 Obsidian）用 `"0xFFFFFF"` 融入纸面不突兀。**宁可多遮不可漏遮**：
   - 每条敏感信息给**整条版式带**的框（全宽 `0..W` 或整行），不要贴着字贴小贴纸。红米 K80 1080×2400 竖屏实测：页面顶部蓝头号码用整宽带 `[0,288,1079,400]`；通知行「温馨提示 182****1576」按该帧实际行位置 `[0,y0-20,1079,y1+20]`。
   - **滑出半截的残字帧**（页面上滑 / 下滑中，蓝头只剩顶部 y250..264 一条残字，如 f6218 / f6244 / f6287；通知行逐帧上移 f6290–6293）：**任何 OCR 都读不出残字** → 不能靠 OCR 兜底，换更高的整宽带 `HDR_SLIDE=[0,250,1079,400]`，通知行逐帧各一框（每帧一个框，不吝啬框数）。
   - 只按「字符墨迹」贴框是错的：抗锯齿边缘、半透明过渡帧也是盲区。
   - 同一条信息在多个页面 / 时段出现（选月份页、检测中、完成页、回看）→ 逐段分别建框，用 tag 归类（`op_header`/`op_bubble`/`phone_header`/`phone_slide`/`phone_notice`）。本案 22 框。
3. **重渲源片**：`python scripts/render_redaction.py --src src_cfr.mp4 --out src_redacted.mp4 --plan plan/redact_plan.json`（默认写 `plan/redact_filter.txt` 并用 `-filter_script:v` 传入，防几百个框超 Windows 命令行长度上限；h264_nvenc `-bf 0 -r 30`、音频 copy；`--cpu` 走 libx264；`--color 0xFFFFFF` 可覆盖框色）。`t=fill` 不透明，禁止半透明 / 淡入淡出。
4. **打码后像素回扫**（扫的是**打码输出本身**，不是把 plan 框套回源片）：**大批量帧优先用「单趟 ffmpeg 预抽 JPG + 纯读图 OCR」**（实测单趟 8 线程 ffmpeg 抽 2416 张 4K JPG 仅 **59 秒**；反之 6 个进程各开 `cv2.VideoCapture` 默认多线程解码 4K 会起几十个解码线程互相抢 CPU 上下文切换，回扫慢一倍不止；别用 `-hwaccel_output_format cuda` + 多 `between` 的 `select` 抽帧，会阻塞）：

  ```powershell
  # 大批量：先一条 ffmpeg 抽精确帧号到 f_{n:06d}.jpg（支持 --windows a:b,c:d --step N 或 --frames 列表/@文件），再纯读 JPG 跑 OCR
  python scripts/extract_verify_frames.py --src src_redacted.mp4 --out-dir verify_frames --windows "4372:4548" --step 1 --threads 8
  <OCR venv python> scripts/ocr_dense.py --frames-dir verify_frames --out-dir redact/ocr_verify --windows "4372:4548" --workers 5 --threads 1 --require-v6small
  # 小批量直接扫视频也可以（脚本已设每个 OpenCV 解码器 1 线程避免抢核）：ocr_dense.py --src src_redacted.mp4 --out-dir redact/ocr_verify --windows ... --require-v6small
  ```

  `ocr_dense.py` 每帧写 `s%05d.json`（含 `"eng"` 字段、已有跳过可续跑、done 计数收尾防竞态），回扫窗口覆盖敏感时段全帧（含滑出残字帧、滚动帧、过渡帧）。
5. **门禁 + 合框复查**：

  ```powershell
  python scripts/verify_redaction.py --dir redact/ocr_verify --plan plan/cut_plan.json `
    --windows "4372:4548,6082:6523" --phone-digits "182,1576" --id-strings "2649182,649182,49182" `
    --benign "备案号,ICP,10086,2026,Copyright" --out redact/verify_report.txt
  ```

  - **通用关键词 / 正则打码门禁（人名、敏感句、坐标、『映射』句等非手机号目标）**：不用再自写门禁壳（自写壳最容易漏同行合框、或扫不全报 missing），直接用 `--target-words` / `--target-regex`：

    ```powershell
    # 无 cut_plan.json（或自定义抽样步长）时：--plan "" --expected-step N 按 --windows 计算应扫帧号，missing 仍硬卡
    <OCR venv python> scripts/verify_redaction.py --dir redact/ocr_verify --plan "" --windows "4372:4548,6082:6523" --expected-step 1 `
      --target-words "姓名甲,关键句" --target-regex "某.{0,2}词" --expect-eng v6small --glob "s*.json" --out redact/verify_kw.txt
    ```

  - **PASS（exit 0）口径**：`missing=0` + `PHONE_HITS=0` + `ID_HITS=0` + `MERGED_HITS=0` + `TARGET_HITS=0` + `TARGET_MERGED_HITS=0` + `ENG_MISMATCH=0`。**`pass` 与 `missing=0` 必须同时看**：`missing>0`（覆盖不全）本身就是 FAIL，绝不能拿「已扫帧 0 命中」当成验收通过。`--expect-eng v6small` 遇到 JSON 里 `"eng"` 为 `legacy` 会计 `ENG_MISMATCH` 并 FAIL；JSON 没有 `eng` 字段时不会误报。
  - PHONE 正则同时查：字面片段（`--phone-digits` 的 `182` / `1576`——号码拆框后单框读不全，字面片段照样抓）、11 位手机号、`182****1576` 掩码式、首 / 尾残段（`1[3-9]\d****`、`****1576`）。ID 同样：`(?i)OP\s*\d` + 字面工号（含截断尾段 `649182` / `49182`）。
  - `ANY_DIGIT_OTHER`（≥5 位纯数字带 `--benign` 之外）**只是 INFO**：逐条看是不是状态栏（y1≤110）/ 页脚（y0≥2300 的 ICD / 备案号）等无害数字，不是就当漏打码处理。v6-small 回扫 120 条全在状态栏「C4:114110日3」与页脚；旧栈同 401 帧只有 1 条。
  - **同行合框复查**（`verify_redaction.py` 内置）：同一行（中心差 ≤0.6×行高、水平间隙 ≤80px）的多个框合并成一串再跑正则——防「`182` / `****` / `1576`」拆框漏检；自定义 `--target-words` / `--target-regex` 同样走合框（含去空格匹配，中文名拆成「黎君」「婷」两框也能抓中，`--target-regex` 支持可重复传多个正则）。报告 `verify_report.txt` 留工程并记引擎。
  - 报告 `redact/verify_report.txt` 整份留工程，剪辑报告记数字与引擎（`eng=v6small`）。

### 17.3 验收与实测（2026-12-27/28 投诉中国移动退 120 块，红米 K80 1080×2400 竖屏 30fps）

- 50 帧 bench（v6-small，2 线程）：mean 0.99 s/帧（init 0.71 / warm 1.52）；OP 12/12 exact-both（头 + 气泡）；蓝头 6/6（多余尾字 0：旧栈 6/6 → v6 2/6）；底部 9/9；FP 手机 0 / 工号 0；残字帧 0（读不出）；中性帧误报 0。
- 401 帧打码后回扫（敏感窗口 7 段并集，v6-small 5 进程 × 2 线程）：墙钟 207 s ≈ 0.52 s/帧（旧栈同 401 帧 476 s）；`verify_redaction.py`：`files=401 kept_covered=398 expected=398 missing=0 PHONE_HITS=0 ID_HITS=0 MERGED_HITS=0 ANY_DIGIT_OTHER=120` → **VERIFY PASS**。
- 回扫帧来源可以是打码后的源片 / 成片，也可以是按 `plan/redact_plan.json` 从 CFR 源重建的帧（`调研/prep_redacted_frames.py`：ffmpeg `select` 抽窗口帧 + PIL 按框 paste `0x18181A`，与实拍参考帧平均差 1.5–1.8/255）——**必须是从输出重建的像素，绝不能是原图 + plan 标注**。
- 重剪 / 重定时改了 kept 帧范围（`plan/cut_plan.json` 变了）→ 回扫与 `verify_redaction.py` 用新 plan 重跑（已扫的 `s%05d.json` 有缓存可续）；改 `redact_plan.json` 则必须重渲 `src_redacted.mp4` 并重扫。

### 17.4 红线（踩过的坑）

- **VLM 绝不可当打码门禁**：Qwen3-VL-2D 在已打码帧上按「找手机号」的引导式 prompt 会**编造**号码（输出 `137****5555` 之类）；门禁 = 打码后画面本身的 OCR 回扫。
- **残字 / 半透明过渡是 OCR 盲区**：滑出半截的顶部残字所有 OCR 都读不出——靠 OCR 命中找漏会漏；必须按「整条版式余量」把残字帧、滑动帧、过渡帧一并盖住，回扫窗口给全。
- **多进程收尾竞态（已修）**：worker 发完 `done` 消息后进程仍短暂存活，旧主循环 `if kind == "done": running = [p for p in running if p.is_alive()]` + `while todo or running: q.get()` 让单 worker / 单任务永久阻塞（日志停在最后一个 task 的 done、没有 DONE 行，401 个 JSON 其实都写完了）。修法：按收到的 `done` 条数退出（`while n_done < len(tasks)`）+ `q.get(timeout=1.0)`，`Empty` 时才 `running = [p for p in running if p.is_alive()]`，且只有 `not running and not todo` 才 break（`scripts/ocr_dense.py` 已内置）。
- 打码框必须盖在**源片**上：只在最终烧录 pass 叠框，重剪 / 改字幕重烧 / 章节条 / 片尾卡任何一条输出链都可能绕过它。
- 打码不是「打一次就完」：成片抽帧复查（§6.3）仍要抽敏感时段帧目检——黑块盖住整行、不是盖住半个字。

- **OCR 严格引擎与断点缓存一致性**：`--require-v6small` / `OCR_ENGINE=v6small` 不允许回退 v4；续跑复用旧 JSON 前先确认旧 JSON 是同一引擎、同一视频像素产生的（换引擎或重渲过视频就清缓存重扫；本次混进过 v4 缓存也混进过跨版本帧号，全清重跑才干净）。纯读 JPG 的 OCR 流程里，**模块顶层严禁任何文件/抽帧副作用代码**（全部放进 `main()` 并由 `if __name__ == "__main__":` 调用）——Windows `spawn` 子进程 import 主模块会重跑顶层代码，若顶层有抽帧/移动 JPG，子进程会重新抽帧互相覆盖同名文件造成数量断言失败。
- **分块裁切重叠要 >800px，且送 OCR 的图不能涂白**：左右分块如 `0..2200` + `1640..3840`（重叠 560px 以上、不小于任何目标词宽度；整行长句定位时重叠 >800px 更好）——接缝劈开经纬度/词语会让单框正则漏匹配（实测 `x=1850` 劈开 `31.077275` 与 `121.605986` 漏过一轮）。若用「涂白右下角摄像头圆窗」来加速静态复用，**只能涂在差分比对副本上，不能涂在传给 `ocr_run` 的图上**——涂在输入图会让那块矩形成为 OCR 盲区，必须另跑不涂白补扫；干脆不涂白、差分图也不涂白做静态复用最稳。
- **打码可重建性文件别提前删（返工救命）**：用户完全定稿前，**务必保留** `plan/redact_plan.json`、打码 `redact_filter.txt`（filter 脚本）、整数源帧分段表 `segments.*.json`（含 `q_frames` 或精确源秒 `intervals`）以及补充白框 JSON。即使清理政策删掉了中间母版 `.mp4`，也能按源槽位把所有打码重出成「带全部打码、无字幕」的母版再重烧一次字幕（画面音画同源 `v==a`、字幕只烧一次）。不要图省事在已烧字幕的成片上叠白框把字幕盖出洞；若不得不临时在成片补遮，用区间裁剪 ASS 重绘字幕只是权宜，最终交付优先走「源帧重出全打码母版重烧」。

## 踩坑清单

| 坑 | 表现 | 解法 |
|---|---|---|
| **TaskStop 杀不掉孙进程** | 重新渲染后文件有 8 万条 NAL 错误 | 旧的 `ffmpeg` 还活着，两个进程并发写同一文件。渲染务必用**独立文件名**，质检通过再改名；杀之前确认没有残留 ffmpeg |
| 中途长时间不出帧 | 同一帧卡好几分钟，`speed` 一直掉 | 正常：在解码被剪掉的大段。量 CPU 增量确认在干活 |
| ASS 路径带冒号 | filter 解析失败 | `path.replace(":", "\\:")`，路径统一转 `/` |
| **ffmpeg 参数写在输出文件之后** | 编码参数被静默忽略（`-v error` 连 trailing option 警告都吞掉），烧字幕回落到默认 libx264 CRF23，NVENC 根本没生效 | 所有 `-c:v/-preset/-crf/-pix_fmt` 必须放在输出路径之前 |
| `\b` 对中文无效 | `\bgpio\b` 匹配不到"用gpio控制" | 用 `(?<![A-Za-z])` / `(?![A-Za-z])` |
| heredoc 吃反斜杠 | 正则静默变异 | 多行脚本一律 Write 写文件再执行 |
| 字幕位置挡内容 | 底部压住网页 UI | 3840×2160 用 `MarginV 180`、字号 120（或 108 摄像头版）、描边 5–6 |
| ffmpeg 与 OBS 抢 NVENC | 渲染掉到 1 fps | 切 CPU 路径，或等 OBS 停 |
| 时长对不上 | 计划 1102.8s，成片 1104.1s | trim+concat 的量化误差；改用 5.1 分段渲染，或按 6.2 比例缩放 |
| **ASS 厘秒当毫秒写** | 字幕整体错位，越往后偏得越离谱（`.680` 被读成 6.8s） | `ms→cs` 换算并进位；`check_ass.py`；6.3 抽帧 |
| **`no_speech_threshold` 默认过滤** | 成片少整段口播，字幕里没有对应句 | 审计时 `vad_filter=False`、`no_speech_threshold=1.0`、`word_timestamps=True` |
| **`pip install torch==X` 换不了 CUDA 版** | 机器已有 `X+cpu`，`==X` 被满足，pip 什么都不做，`torch.cuda.is_available()` 仍 False | 显式 `torch==2.11.0+cu126 torchaudio==2.11.0+cu126 --index-url https://download.pytorch.org/whl/cu126`，装完先验证 |
| **FunASR 默认跑 CPU** | 40 分钟源片 221.9s，显卡闲着 | `device="cuda:0"`；RTX 3050 8GB 上 5 分钟片段 15.3s |
| **FunASR 标点没有时间戳** | 按字符串下标对 `timestamp`，字幕越往后越偏 | 只对非标点字符计数（`funasr_transcribe.py` 已处理） |
| 句子边界剪掉半句 | 边界处的词听不全 | 4.1 词级覆盖率审计，`RAW_ADD` 强制加回 |
| cue 跨过剪掉的缺口 | 字幕提前消失或整条丢句 | 逐 cue 映射：起点落缺口→贴下一段开头；终点落缺口→收上一段末尾；整条在缺口才丢 |
| **剪完字幕整体/局部偏** | 字幕时间来自源片 ASR，剪点一改就偏 | 按 4.2 在成片音轨重识别 + `retime_para.py`（Paraformer 字符时间）重定时，**不要整体缩放**，**不要用 Nano 字级时间当锚点** |
| **字幕和声音不同步（用户报）** | 中段提前约 3s、片尾滞后约 1.2s，门禁却 PASS（2026-12-16 让Agent剪视频） | 根因：Nano 在紧剪音频上字级时间近似均匀 ~200ms/字、不跟停顿，旧 retime 链式顺延；门禁同用 Nano 时间而漏检。修法：Paraformer 字符时间重定时（`retime_para.py`），`sync_diag_para.py` 看「首字−条起点≈+lead、条起点−停顿结束≈0」；门禁 PASS ≠ 同步 |
| **弱音节被当成静音漏字** | 门禁报缺 1 字「也」（1:45.58「当然也少不了封面」），10ms RMS 包络只有 −22dB 鼓包（邻近 −13dB） | 0.2s 级能量看像静音；按原话补回（`apply_patch_v4.py`），以门禁 + 10ms 包络为准，不靠粗粒度能量否定 |
| **ASR 时间戳把停顿拉长盖住** | 字级时间戳把 1.5–2.4s 真空算成「词内」，按 ASR 剪切不掉，用户仍嫌空 | 用 `tighten_energy.py`：50ms RMS、−35dB、≥0.30s、前后留 0.12s |
| **FunASR 文本比 timestamp 多几十字** | 重定时末尾塌成 0.02s / 负时长 | 数 delta，>20 改用 Whisper 词级时间戳（`full_transcribe.py` → `whisper_to_funasr.py`） |
| **补出来的字幕文字是错的** | `close_sub_gaps.py` 用成片 ASR 原文补条 | 补条后逐条对照前后句人工改；ASR 只信时间 |
| **时间轴变了加回菜单/章节条没重算** | 插入点、章节边界全部错位 | `--gaps-out` 重生成菜单；`chapter_bar.py` 用新总长/边界（11.3） |
| **`--gaps-out` 把已剪历史空档算进菜单** | 菜单总时长 675s，本轮实际只删 26.7s | 现版两个 tighten 脚本只列本轮删除量；旧版输出别直接用 |
| **重渲母版没挂 loudnorm** | 成片掉到源片电平（本片 −18.3 LUFS），单遍 loudnorm 还欠 1 LU | 烧字幕那遍挂 loudnorm；两遍 + `measured_*`，必要时补 `volume=-0.3dB` |
| NVENC 单段偶发失败 | 渲染中断，stderr 可能为空 | 每段重试 3 次并打印 stderr 末尾 |
| Whisper 词时间戳拉长 | 误判「这个词被剪了」 | 对可疑区间算 50ms RMS 剖面，有能量才是真洞 |
| 互相关测漂移 ±50ms | 以为字幕漂了，越校越乱 | 先在旧版成片同段标定；帧对齐用 `check_frames.py` 比 PSNR |
| 只看时长验收字幕 | 错位成片被放过 | 6.3 抽 2–4 帧看烧录内容与位置 |
| **kaggle kernels output 下整包** | 几百 MB 起步、可能好几 G（kernel 的 working 里是 clone 的仓库和模型） | 加 `--file-pattern ".*\.(srt\|json)$"`，或用 API `list_kernel_session_output` 只取要的文件 |
| Kaggle dataset 建不了 | `You are not allowed to create a dataset as this owner` | `dataset-metadata.json` 的 id 要用**登录用户名**（`kaggle config view` 的 username），不是显示名 |
| 新片段里混进黑帧/空镜 | 某一段两三秒全黑，混剪时不易发现 | 拼完用 `sample_piece_frames.py` 把每个新片段的中点帧拉成接触表，逐格看 |
| 竖屏 / VFR 手机素材直接拼 | concat 报参数不一致或音画不同步 | 先 `normalize_phone.py` 转成工程规格：`fps=30` 强制 CFR，竖屏走模糊背景填充 |
| **改时间轴后进度条没重算** | 章节高亮/分隔线位置和内容对不上，越到后面越偏 | 用新总长和章节边界重跑 `chapter_bar.py`；插入/删除片段后 B 边界通常也要改 |
| **ASS Dialogue 少一个字段** | override 代码被当正文画在屏幕上（满屏 `\pos(0,0)\bord0...`） | Dialogue 必须 10 个字段，Style 后要有 Name 字段（留空也要留逗号） |
| **抽帧核对 ASS 全空** | 接触表里一个动效都看不到，误以为滤镜没生效 | `-ss` 在 `-i` 前会把 PTS 归零，抽帧必须加 `-copyts` |
| **Kimi k3.1-pro 正文为空** | `finish=length`、reasoning 几万字符、content 空 | 默认思考太吃 token：`"thinking":{"type":"disabled"}` + temperature 0.6，或把 max_tokens 提到 64k |
| **时间轴重剪后动效没同步** | 动效还停在旧 cue 时间，和新字幕错位 | 用新 SRT 重跑 `compile_effects.py` 再叠在新成片上；cue 编号不变就不用重跑 LLM |
| **成片有语音但字幕时间轴缺失**（校对稿整句替换吃掉内容 / 补条漏句） | 飞书妙记/人耳能听出少句，字幕里根本没有对应条；源片 raw ASR 却是全的 | 按 4.3 对**成片音轨**重跑 Fun-ASR-Nano + `cut_asr_timeline_check.py`，文本缺失/未覆盖 ASR 字/空隙语音任一 >0 不得交付；零白名单，少 1 个字（口吃/语气词/笑也算）都按原话写进字幕 |
| **设白名单放过口吃/语气词/笑声** | 门禁显示 PASS 但字幕时间轴仍缺字（红楼梦38 v6 曾白名单放过 9 处，用户明确否决） | 门禁无白名单（`--min-missing` 默认 1）；漏掉的字按原话写进字幕，或剪掉对应音频重跑全链路 |
| **整句 replace 式校对静默删内容** | `corrections.json` 把 142 条整句重写，6 处真内容被删且无人发现；raw→patched 差分脚本 `raw_patched_diff_gate.py` 可拦但当时没跑 | 校对禁整句覆盖：只做最小替换并保留原句；改完先跑 raw→patched 字符级删除审计（3.2），再按 4.3 过成片复听门 |
| **改字幕重烧时母版已被清理** | 只能从源片重渲母版（766 段 4K 约 17 分钟），再烧录约 10 分钟 | 母版留到交付确认后再删；改字幕前先确认 `master_vN.mp4` 还在，或先按 §5.1 重渲母版 |
| **上传文件名全角 ／ 被当路径分隔符** | `os.path.getsize('上传/…／红楼梦38回_4K_23m20s.mp4')` 报 FileNotFoundError（其实 ／ 是文件名一部分，不是子目录） | 用 `os.listdir(up)` 取完整文件名再 `os.path.join`；交付/校验脚本按实际文件名匹配 |
| **只改字幕重烧后抽帧还抽旧位置** | 修改过的 cue 没检查到，烧坏的字幕/压条没发现 | 每个改动过的 cue 至少抽 1 帧 + 首尾/章节条各 1 帧（6.3） |
| **成片音轨 ≠ 母版音轨（Nano 多切字）** | 母版上门禁 PASS，loudnorm 后的成片音轨上 Nano 在停顿边缘多切 1 个字（嗯 / 本），烧完再改要整片重烧（2026-12-20 红楼梦42-43） | 烧录前按 4.3.1 用最终音频链（两遍 AAC + alimiter 复刻）预演门禁；insert 字按 4.3.2 数能量音节裁决（同一位置两次听成不同的字 = 多切；多切也按零白名单写入字幕） |
| **`alimiter` 默认 `latency=false`** | 成片整体滞后 +5.00 ms（`qa_cut_drift.py` 报 lag 5.00 ms），换 `latency=1` 后 0.06 ms | `alimiter=limit=0.8:level=0:latency=1`；封装后必跑 `qa_cut_drift.py`，漂移 >1 个采样点不交付 |
| **补丁造成重复标点「。。」** | 给 raw 已带句号的句子再追加句号，日志里看不出，抽帧才被肉眼看到 | 定稿前 `srt_lint.py`（0 error 才进 `srt2ass.py`） |
| **faster-whisper 找不到 cublas64_12.dll** | 短片段升压复听报 `Library cublas64_12.dll is not found or cannot be loaded` | `os.add_dll_directory` + `ctypes.WinDLL` 预载 nvidia/cublas/bin 的 cublasLt64_12/cublas64_12、cudnn64_9；`whisper_words.py` 已内置 |
| **视频标题漏了「／红楼梦N回」后缀** | 红楼梦44 只用了用户自写的主标题「凤姐戴绿帽，其假看官瞧」交付，用户：「标题后面照例是斜杠红楼梦几回」 | 视频标题照例「主标题／红楼梦N回」（成片名/文件名全角 ／、上传信息标题行半角 /、封面主标题 + 顶行「红楼梦N回」）；改名只动文件名 / 上传信息 / manifest，成片不必重烧（§15） |
| **章节标题 / 视频标题自己拍板** | 剪辑者按内容拟了 6 章标题和成片名直接烧录、出封面，用户：「每章节标题和视频标题必须先问我再决定」（2026-12-20） | 先拟候选（章节：几章 + 各章标题整套方案；视频标题：2–4 个）→ 用户选定 → 再烧章节条 / 出封面 / 定成片名（§11、§15） |
| **问得太多** | 拿交付形态/整段丢弃/重拍判据去问用户，用户：「你只需要问我章节和标题名」（2026-12-20） | AskUserQuestion 只问章节标题（整套方案，可带起止时间）+ 视频标题（2–4 候选，可留 Other）；其余按默认口径自己定，报告里说明 |
| **用户指出字幕错字（同音/近音）** | 红楼梦44 同日三次：cue 2「饿→乐」「杯→悲」、cue 62「出去→出气」；悲/杯 五套 ASR 全部写「杯」，去/气 ASR 听混，独立审校还曾以「共振峰 qù」拒绝「出气」被用户推翻 | **用户母语听感是最终裁判**：照改，不拿 ASR 投票/共振峰反驳；每处 `apply_vN_fixes.py` 最小替换（old 恰好 1 条）→ raw→final 差分 → retime_para → srt_lint → srt2ass → check_ass → 门禁（既有 `cut_nano_final.json`）PASS → 重渲母版（同源同剪辑表字节数相同）→ 烧录/封装 → 16k wav md5 不变即复用门禁 JSON → 改动 cue 抽帧目检 → `package_delivery.py` 覆盖同名上传文件；门禁里列为替换差异（不阻塞），证据写进报告 |
| **手机 VFR 按帧序号转 CFR**（2026-12-25 拓竹 A1 开箱，用户「感觉有点音画不同步」） | 有口播的 a_heavy 段成片画面比声音晚约 1.2 帧（源 PTS −41 ms）；源片标称 30 fps、avg_frame_rate 30.00，看不出来 | CFR 用 `-vf fps=30` 按时间戳重采样，不按帧序号搬；`vfr_sync_check.py pts --raw` 先量（dev(k)、节奏段、index-identity 错帧数：该片 3369/12077 槽会取错）；槽位 = 时间 × fps 而非原始帧号（§1、§5.1、§6.4） |
| **成片带 B 帧 + edit list** | `has_b_frames=2`、视频首包 DTS −0.100 s、视频 elst media_time=0.1 s；不读 elst 的播放器画面提前 0.1 s → 音频相对提前 ~79 ms | 所有编码/烧录/封装加 `-bf 0`（`render_split` / `render_cut` / `render_pieces` 已内置）；验收 `has_b_frames=0`、首包 pts=dts、视频 elst media_time=0（§6.4） |
| **VFR 源片只信 avg_frame_rate** | avg 30.0019 正常，PTS 已漂到 −55 ms（A 段 4:02 起 104 s 走 30.017 fps） | 看 `vfr_sync_check.py pts` 的 dev(k)/节奏段；手机录像帧节奏偶发切换，不是坏包也不是掉帧 |
| **实拍类只出 AI 棚拍摆件封面（不出真帧版）** | 用户：「这封面不真实」——屏幕内容与摆放都不是实拍；反过来只出真帧版又少了 AI 版可选 | 实拍/开箱/产品类**两版全出**给用户选：AI 版（成片真帧作参考、贴真实配色/UI/摆放）+ 真帧排版版 `real_frame_covers.py`（`covers/ai/` 与 `covers/real/` 留档，§13 第 8 条） |
| **重建视频链后不重验音频** | CFR 重采样后音频起点 +0.9 ms，限幅峰值采样点变了，TP 从 −3.0 变 −1.9 dBFS | 重建链路后对最终 mp4 重跑 `ebur128=peak=true` + `vfr_sync_check.py audio`（1× 段 ≤1 ms） |
| **音画解耦换 B-roll → 右下角人物口型对不上**（2026-12-27 用户两次纠正） | 带摄像头画中画的录屏把口播画面换成源片别处的 B-roll：画面里的人正说另一时刻的话，口型/表情/手势与声音完全不同步（v1 7 组 74 s → 用户「画面和口播不对应」；v2 误读为内容对题、扩到 87 段 143.6 s → 用户「我说的对应是原片说话时间和原片画面对应，右下角人物和声音完全不对应」） | 每段画面 = 该段语音的源片同一时刻（`v == a`），只删区间不换画面，源片自己的搜索框/聊天记录照用；交付前逐帧 native-sync 校验（offset 0 最优，整帧 + PiP 裁图）+ PiP 三行对照目检 + `check_frames.py`（§4.4）；只核「屏幕内容像不像字幕」发现不了口型错位 |
| **删段后直接拿新跑 Paraformer 重定时** | 剪口误删掉 1.9 s 后重跑 Paraformer，其 VAD 分块重排，前 60 s 字级时间整体偏早（中位 −0.05…−0.48 s、最小 −2.38 s） | 未改音频沿用上一版已验证的 Paraformer 字符时间：删掉被删区间 token、其后平移 −删除时长（`build_v3_para_anchor.py`）再 `retime_para.py`；新跑分对照后仅作旁证（§4.4） |
| **打码只贴 OCR 命中框 / 半透明纸带** | 滑出半截的残字、过渡帧半透明时号码透出（2026-11-29 小纸带漏 GPS 同款） | 整幅不透明（`t=fill`）盖整条版式带、覆盖完整时段；残字 / 滑动帧换更高的整宽带并逐帧给框（§17.2）；打码后再全帧 OCR 回扫 |
| **回扫门禁只按单框正则** | 号码被 OCR 拆成 `182` / `****` / `1576` 多个框，逐框正则全不中 | PHONE 正则含字面片段 + 掩码模式 + 首尾残段；`verify_redaction.py` 内置同行合框复查（中心差 ≤0.6×行高、间隙 ≤80px） |
| **VLM 当打码门禁** | Qwen3-VL-2D 引导式 prompt 在已打码帧上编造 `137****5555` | VLM 只可当辅助描述，绝不可当门禁；门禁 = 打码后画面的 OCR 回扫（§17） |
| **rapidocr 3.x 参数传字符串** | `TypeError`（OCRVersion / ModelType / LangDet 要求 Enum） | 传 `OCRVersion.PPOCRV6` / `ModelType.SMALL` / `LangDet.CH` / `LangRec.CH`；`ocr_engine.py` 已封装 |
| **OCR 跑在系统 Python 上 / 静默回退 v4** | 自写壳子进程在系统 Python 下跑，`ocr_engine` 旧版悄悄回退 `legacy`（PP-OCRv4） | `OCR_ENGINE=v6small` / `--require-v6small` 现在严格报错拒绝回退；用 OCR venv 跑 + 日志核对 `engine=v6small` + `verify_redaction --expect-eng v6small`（§17.1） |
| **拿字幕条间 0.04s 当无空档证据、阈值低于底噪** | `retime_para` 用前条字幕盖住停顿 → 字幕空白 0 但声音停 1～4s；本片底噪 −33dB 而阈值 −35dB 切不到 | 阈值按 `tighten_energy` 打印的 `p10/p20/p30` 底噪分位上调到 −31/−32dB；验收在音轨实测声音 50ms RMS 停顿（≥0.4s=0），不看字幕间隙（4.2.2/4.2.6） |
| **让 Paraformer 复核被删段来防删字 → 键盘声被救回** | 打字峰值 −8～−15dB 高过说话，Paraformer 把连击听成「十十十十十」「嗯」「是」→ 复核补回把打字段又加回 | 禁用删段后 Paraformer 补回；用字幕句/子簇跨度保留 `cut_nonspeech_by_subs.py` 切非字幕间隔，子簇核心保留率与 `check_keep_coverage` 在源槽位层面验（4.2.7） |
| **`retime_para` 自证式 `sync_diag` 全绿却字幕偏晚** | 起点本就 = 匹配字 − `lead`，再减一次恒等于 `lead`；英文 token/同音字错配把起点拽后 0.75～1.33s（里根后 `mind who...`） | `retime_para` 已加局部窗口约束与零重叠；验收必须 `sync_diag_para --ctc-json <短窗 Nano CTC> --gate` 用独立字锚查 `late_ctc/neg_windows`，或只删非口播间隙时用 `map_srt_through_plan` 平移上一版好字幕（4.2.4/4.2.6） |
| **自写逐字插值对齐 / 手拼插值结点** | 未匹配字被压进邻字缝（16 字 0.28s）或手拼 `np.interp` 结点跳过同刻起点 → 真说话被错切映射 | 用子簇跨度（`cut_nonspeech_by_subs.py`）或逐帧整数映射工具 `map_srt_through_plan.py`；烧 4K 前先过 `srt_lint` + 语言时长下限 + `check_keep_coverage` + 门禁（4.2.4/4.2.7） |
| **`spawn` 顶层抽帧副作用 / 6×`VideoCapture` 解码抢 CPU** | 子进程重跑顶层抽帧互相覆盖 JPG 致数量不齐、`missing` 上千；多进程默认多线程 4K 解码互相抢核导致 OCR 慢 | 副作用代码全进 `main()` + `__main__` 保护（`ocr_dense` 已合规）；先 `extract_verify_frames.py` 单趟 ffmpeg 抽 JPG（2416 帧 59s）再 `--frames-dir` 纯 `imread` 跑 OCR（§17.2/17.4） |
| **多进程 OCR 主循环收尾竞态** | worker 发完 done 消息进程还在 → 旧 `is_alive()` 过滤后 `q.get()` 单 worker 永久阻塞，没有 DONE 行 | 按 `done` 计数 + `q.get(timeout=1.0)`，`Empty` 且 `not running and not todo` 才 break（`ocr_dense.py` 已修） |
| **rotation 元数据错 → autorotate 把自然画面转侧 90°**（2026-12-27 PCB 共地 rotation=90；2026-12-30 换个电池 A rotation=−90） | 按元数据自动旋转后桌面 / 人侧躺（竖屏成片、横屏竖窗成片里电池标签文字侧着）；用户「横屏的 不要竖屏」「正对我」「正常人看电脑视频难道要侧着头」「要正对我」「记住所有都是正对观看者」 | 以 `-noautorotate` 存储帧为准：`ffmpeg -noautorotate -ss T -i raw -frames:v 1` 抽帧并与 autorotate 并排看；手臂从哪边进 + 多个实物印刷文字 + 与另一段同向 + `orient_sweep.py` 全时间线扫描。元数据错 → CFR 重建与读取一律 `-noautorotate`，原生横屏就满幅，不造竖窗（§1） |
| **信单个 logo / 文字判朝向、或造竖窗凑横画布** | 手机侧躺在桌上时 realme 开机 logo 在 autorotate 竖帧里恰好正立 → 误判素材是竖拍，做成竖屏 / 居中竖窗 + 模糊底，用户仍嫌侧着 | 朝向按「正对观看者」判（手自下进入、桌面俯拍上远下近、多个标签正向）；存储帧是原生横屏 → 两段都 1920×1080 满幅；「正对我」/「正对观看者」≠「把竖屏物摆进横画布」（§1、§6.3） |

## 脚本

都在 `scripts/`，全部 argparse，`python <脚本> -h` 看参数。

| 脚本 | 用途 |
|---|---|
| `cutplan.py` | SRT → 最短口播剪辑表 + 重定时 SRT + 加回菜单（跨界 cue 裁到保留段） |
| `audit_words.py` | 词级完整性审计：边界词覆盖率 + 50ms RMS 甄别真假漏词 |
| `tighten_energy.py` | 二轮能量紧剪：50ms RMS 低于阈值的真空切到前后各留 pad，映射回源/帧对齐；不依赖 VAD/ASR；启动打印 `p10/p20/p30` 底噪分位，`--thr-db` 低于底噪时打 `WARNING`（4.2.2） |
| `cut_nonspeech_by_subs.py` | 字幕驱动去打字/非口播声（§4.2.7）：按字幕句分配 CTC token → >0.7s 切子簇、句间首末字音峰中点划界（零重叠不压句）→ 只留子簇发声跨度，非字幕间隔切到 `--gap-keep`；严格旧槽位子集 + 核心保留补回；`--run-ctc` 或 `--ctc-json` 给短窗 Nano CTC；可选 `--tighten` 串官方 `tighten_energy.py`；SRT 同步帧映射且语言时长硬断言 + `srt_lint` |
| `retime_para.py` | 重定时工具：默认 `--local-window 8.0` 局部游标约束对齐 Paraformer 字时间（防全局大块错配拽起点），`replace`/空洞插值封顶，`min-dur` 不再撑出重叠；`--local-window 0` 回旧全局版；输出 SRT + report + 压缩句警告（4.2.4） |
| `map_srt_through_plan.py` | 把上一版字幕时间按逐帧整数映射数组平移到新分段（只扣被删区间，跨删点严格单调）；默认拒绝含旧分段之外源槽位的新分段；只删非口播间隙时重定时首选（4.2.4） |
| `check_keep_coverage.py` | 反向保留门禁（§4.3）：`--old-segments`/`--new-segments` 验新源槽位 ⊆ 旧（防已剪内容混入），可选 `--tokens-json` 验每个语音 token 核心源槽位保留率 ≥`--min-token-keep`（默认 0.85）且丢失 ≤`--max-lost-tokens`（默认 0）；PASS exit 0 / FAIL exit 1 |
| `sync_diag_para.py` | 字幕同步诊断 + 可选硬门禁：复用 `retime_para` 解析（修复界 bug），打印原 5 项统计 + CSV；加 `--ctc-json`（短窗 Nano CTC）用独立字流算偏晚 `late_ctc` 与负中位窗口 `neg_windows`，加 `--gate` 超 `--max-late-cues/--max-neg-windows/--max-compressed` exit 1（4.2.6） |
| `retime_from_cut_asr.py` | 旧路线（Nano 时间，仅 Paraformer 不可用时兜底）：difflib 等长锚点 + 插值；Nano 时间在紧剪音频上均匀，慎用 |
| `close_sub_gaps.py` | 闭合字幕空隙：短空档延长前一条，有实字的空档补条 |
| `sub_gap_stats.py` | 字幕空白统计：总空白 / 有语音空白 / 最大空档 |
| `cut_asr_timeline_check.py` | **成片复听门禁（零白名单）**：成片音轨 ASR(JSON) vs 字幕 SRT，查文本缺失(≥1 字)/未覆盖 ASR 字/空隙语音/词序对调/替换差异/时间对齐；exit 0=PASS，exit 1=FAIL（4.3） |
| `raw_patched_diff_gate.py` | 校对稿门禁（3.2）：raw ASR SRT → 校对稿 SRT 的字符级差异审计；`--delete` 有意删除 cue、`--no-whitelist` 关闭语气词白名单、`--allow` 追加豁免；有未解释差异 exit 1 |
| `qa_cut_drift.py` | 成片 vs 源片音频互相关，验证分段剪辑的音画映射漂移 |
| `funasr_transcribe.py` | 本地 FunASR GPU 转写（Paraformer 备选）：音视频 → 16k wav → Paraformer-zh + fsmn-vad + ct-punc → JSON（字级时间戳）+ SRT |
| `nano_transcribe.py` | **默认首选** Fun-ASR-Nano-2512 长音频转写：FunASR 内置切块 → ≤30s 分块 → Nano → 合并字级时间戳 → 与 funasr 兼容的 JSON + SRT |
| `full_transcribe.py` | faster-whisper 全量词级转写（`vad_filter=False`、`no_speech_threshold=1.0`），用于 ASR 备选/交叉核对与重定时兜底 |
| `whisper_to_funasr.py` | Whisper 词级 JSON → FunASR 字级时间戳 JSON，供 `retime_from_cut_asr.py` 使用 |
| `whisper_words.py` | 短片段 Whisper large-v3 仲裁（词级时间 + `--gain-db` 升压复听，2–5 s 窗口专用）；自动预载 cublas/cudnn DLL（4.3.2） |
| `syllable_map.py` | 30 ms 能量条 + Para/Nano 字级时间叠加 + 能量音节团计数，裁决门禁 insert 是真字还是多切（4.3.2） |
| `quantize_segments.py` | 切点量化到 1/fps 帧网格，冲突合并 |
| `retime_through_plan.py` | 按量化后的剪辑表逐 cue 重定时（跨界保留，整条在缺口才丢） |
| `render_split.py` | 帧精确分段渲染：每段 NVENC（`-bf 0`）/PCM + concat + 烧 ASS |
| `check_ass.py` | SRT/ASS 事件时间一致性，抓毫秒写进厘秒的 bug |
| `check_frames.py` | 成片帧 vs 源帧 PSNR，验证帧级对齐 |
| `render_cut.py` | 按 segments.json 切/拼 + 烧 ASS（NVENC 或 CPU，`-bf 0`） |
| `srt2ass.py` | SRT → ASS，4K 中文样式 |
| `srt_lint.py` | 定稿 SRT lint：重复标点、错配标点（`，。`/`。，`/`。？`/`！。` 等）、行首标点（每一行）、空条/空 SRT、重叠、首尾空白（每一行，含末条末行）、半角标点（含 `.`）夹汉字、引号括号配对；0 error 才进 `srt2ass.py`（3.2） |
| `preview_subs.py` | 把字幕按指定样式烧到真实源帧，出样式预览图（不渲染整片） |
| `retime.py` | 按成片/计划时长比重算字幕时间轴 |
| `measure_drift.py` | 音频互相关测字幕漂移 |
| `gap_audit.py` | 列被剪空档 + 用帧差分类画面内容 |
| `sample_frames.py` | 按时间批量抽帧（真机审计用） |
| `tight_windows.py` | 把「保留时间窗」按字幕收成最短区间（跨界 cue 会 WARN） |
| `build_timeline.py` | 按 seq 拼 基片区间 + 新素材，产出 pieces.json 和整片 SRT |
| `render_pieces.py` | 多输入任意顺序切开重拼 + 烧 ASS + 逐素材增益 + 总响度（`-bf 0`） |
| `end_link_card.py` | 片尾链接卡（§16，2026-12-27 新增）：`--url` + `--title` + `--subtitle` + `--steps "a|b|c"` + `--footer` → 3840×2160 PNG（标题 / 可复制链接 / 二维码 / 怎么用），自动 4K·1080p·720p 回读二维码自检（cv2），`--clip` 可出静音卡段（整段烧录用 §16 的 tpad+overlay+apad，不要 concat） |
| `ocr_engine.py` | OCR 引擎工厂（§17）：`make_engine(threads, preferred=None, strict=False)` → `(engine, name)`、`run`；默认 `auto` 可回退 `legacy`，但显式 `OCR_ENGINE=v6small` / `preferred='v6small'` / `strict=True` 在导不到 `rapidocr 3.x` 时**直接抛 RuntimeError 拒绝回退 v4**；须用 OCR venv 的 python 跑 |
| `ocr_dense.py` | 密集 OCR（§17）：`--src` 扫视频 或 `--frames-dir` 读预抽 JPG（`f_{n:06d}.jpg`）+ `--out-dir --windows "a:b,c:d"`；`--require-v6small` 强制 v6small 禁回退；每帧 `s%05d.json` 含 `"eng"` 字段（已有跳过可续跑）；视频模式默认每 OpenCV 解码器 1 线程防抢核；done 计数收尾（防竞态） |
| `extract_verify_frames.py` | 单趟多线程 ffmpeg 把 `--windows a:b --step N` 或 `--frames 列表/@文件` 的精确帧号一次抽成 `f_{n:06d}.jpg`（`--q` 默认 2、`--threads` 默认 8，自动核对张数不符不移动半批）；写 `manifest.json`；配 `ocr_dense.py --frames-dir` 大幅提速（2416 张 4K 实测 59s） |
| `ocr_scan_par.py` | 粗扫（§17）：`--src --out-dir --n-frames N --step 6 --scale 0.75` 抽样 OCR + 静态画面复用（diff <0.15），快速定位敏感文字出现在哪些时段 |
| `ocr_pick.py` | 单帧 / 抽帧 OCR 抽查（§17）：`--src --frames 4372,4400 --out pick.json [--crop x0,y0,x1,y1]`，打印 text / score / bbox |
| `render_redaction.py` | 按 `plan/redact_plan.json` 出打码源片（§17）：每框 `drawbox ... t=fill enable='between(n\,f0\,f1)'` 不透明（`--color` 或 `plan.color` 覆盖，白底应用用 `0xFFFFFF`），默认写 filter 文件并用 `-filter_script:v` 传入防命令行超限；h264_nvenc `-bf 0` 音频 copy；`--cpu` 走 libx264 |
| `verify_redaction.py` | 打码回扫门禁（§17）：既支持手机号 `--phone-digits/--id-strings` + `--plan`，也支持通用 `--target-words`（逗号分隔）/ `--target-regex`（可重复）+ `--windows`（无 plan 时配 `--expected-step` 算 expected）；`--glob`（默认 `s*.json`）、`--expect-eng v6small` 校验 JSON `eng`；PASS = `missing=0` + 各单框与同行合框（去空格匹配）命中全 0 + `ENG_MISMATCH=0`；exit 0/1 |
| `normalize_phone.py` | 手机素材转工程规格（CFR、竖屏模糊填充） |
| `measure_piece_loudness.py` | 逐段测响度并给出到 −14 LUFS 的增益 |
| `qa_loudness.py` | 成片逐段响度验收 |
| `measure_drift2.py` | 多素材版字幕漂移检测 |
| `scale_srt.py` | 按系数整体缩放字幕时间轴 |
| `sample_piece_frames.py` | 每个新片段中点抽帧成接触表 |
| `chapter_bar.py` | 底部三段式章节进度条：比例章节 + 当前章金色高亮/下划线 + 每秒进度线，输出独立 ASS |
| `svg_story/art.py` | 边栏固定 SVG 人物库（围城6 参考实现）：560×760 透明画布，表情/手臂/道具全矢量 |
| `svg_story/story.py` | 剧情节拍状态机：37 节拍 + 0.45s 过渡 + 呼吸/眨眼 + 多进程出 PNG 序列（`preview` 出静帧） |
| `svg_story/qa_story.py` | 人物叠加验收：人物区变化、字幕区/章节条区无入侵、音频 MD5、帧数、解码 |
| `svg_story/story_sheet.py` | 节拍点接触表（母版+overlay 或成片） |
| `effects/ask_llm_effects.py` | 把编号 SRT + 参考帧发给多模态 LLM（Kimi 兼容 OpenAI 接口），产出动效 JSON 方案 |
| `effects/compile_effects.py` | 动效 JSON → ASS 叠加层（8 种原语、安全区夹取、manifest） |
| `effects/qa_frames.py` | 每个动效中点抽帧拼 2×3 接触表（内置 `-copyts`） |
| `package_delivery.py` | 一条命令打包交付夹：`上传\`（成片 `<stem>_4K_<时长>.mp4` / SRT / 四比例封面 / 上传信息）+ `原始录屏\` 硬链接 + `delivery_manifest.txt`（md5+字节；时长标签自动取整）；先校验全部输入（含 `--stem`/`--tag` 文件名合法性）再落盘，`<base>` 下除 `上传\`/`原始录屏\` 外的任何项、以及两夹里不属于本次的文件或目录（例如过期的旧时长 mp4）默认报错（`--allow-extra` 放行） |
| `resize_covers.py` | 把验过字的原始封面按 Lanczos 缩到 1920×1080 / 1440×1080 / 1080×1920 / 1080×1440 并命名 `covers/cover_169\|43\|916\|34.png`（`--thumb-dir` 出 320px 缩略图；不给 3:4 时顺带删掉上次留下的 `cover_34.png` 及缩略图），供 `package_delivery.py` 使用（§13） |
| `real_frame_covers.py` | 成片真帧 + 标题排版直接出四比例封面 + 320px 缩略图（真帧版，与 AI 版并列出、给用户选，`--out-dir covers/real`）：169/43 整机真帧满幅 + 左上两行标题（白/金，Noto Sans SC Black，描边+阴影+顶部蒙版），916/34 深色标题栏 + 整机横幅 +「成品｜纸箱」两格；`--clean-h` 裁章节条、4K 帧自动缩放坐标（§13 第 8 条）；与拓竹 A1 交付封面逐字节一致 |
| `vfr_sync_check.py` | 手机/相机 VFR 音画同步三件套（2026-12-25）：`pts` 原始包 PTS 漂移体检（dev(k)=pts−k/fps、区间直方图、节奏段、异常间隔、index-identity 错帧数 → DRIFT/OK）；`frames` 成片帧 vs 原始「槽时刻最近源帧」64×36 灰度 MAD 比对（按 `cut_plan.json`，全 OK 才 PASS，exit 1 否则）；`audio` 成片音轨 vs 原始音轨逐段 FFT 互相关（shift ms + r，1× 段 ≤2 ms 才 PASS）（§6.4） |
| `orient_sweep.py` | 素材朝向扫描（§1，2026-12-30 新增）：`--raw --plan --outdir --mode pieces\|timeline\|both --total 秒`；用 `-noautorotate` 读存储帧，按剪辑 plan（`pieces[]` 的 `src/f0/N`）每片段中点一帧 + 全片每 30 s 一帧，出带标签接触表 `sheet_pieces_XX.jpg` / `sheet_timeline_XX.jpg`（`pieces_pcNNN.jpg` / `timeline_tlNNNN.jpg` 单帧留存），用来确认全时间线都是自然正向、没有中途翻转 |

`cutplan.py` / `srt2ass.py` / `retime.py` 用 546 条真实字幕跑过，产出的剪辑表（261 段 / 1102.8s）和字幕校正结果与手工版本逐字节一致。
`retime_from_cut_asr.py` / `close_sub_gaps.py` / `sub_gap_stats.py` / `qa_cut_drift.py` 用围城6 真实工程回归：重定时 SRT 与成片同源，空隙统计 8.1s、音画漂移 0.06ms。`tighten_energy.py` 用「让Agent监督Agent」回归：382.8→297.8s（170 段），残余 ≥0.4s 空档 0，漂移 0.06ms，`--gaps-out` 只含本轮删除量（86.8s），不把已剪历史空档算进菜单。
`svg_story/` 四件是围城6 的**参考实现**（人物、节拍表都是该片的），复用方式是把整个目录拷到新工程，改 `art.py` 的角色函数/配色、`story.py` 顶部 `FPS/TOTAL/NFRAMES/OUTDIR` 与 `BEATS/BUBBLES`、`qa_story.py` 的路径/边界；坐标与叠加流程不动。
`effects/` 三件用 6:22 成片真实方案回归：Kimi K3.1 Pro 设计的 40 个动效编译出 146 个事件，40/40 抽帧命中、未压字幕/人像；交付 4K 与 1080p 两版。
`raw_patched_diff_gate.py` / `cut_asr_timeline_check.py` 用红楼梦38 真实工程回归：raw→patched 审计（`lecture.srt` 494 → `lecture.patched.srt` 490，`--delete 12,391,478,479`）flag 74 条与旧版逐字节一致；成片复听门禁 v5 缺失 16 处 → v6 白名单 9 处（被用户否决）→ v7 零白名单 `--min-missing 1` 文本缺失 0、未覆盖 ASR 字 0、空隙语音 0、词序对调 2、替换差异 255（人工确认均为同音/代词/改写，非缺失）。
`retime_para.py` 用让Agent剪视频真实工程回归：`lecture.cues.srt` + `chk/deliver_para.json` 输出与交付 `plan/edited_v3.srt` 逐字节一致（48 条，相似度 0.917，765 个时间戳全用上）；`sync_diag_para.py` 在该片验收：首字−条起点中位 +0.080s（p10..p90 +0.080），条起点−停顿结束中位 −0.01s。`sync_diag.py`（Nano 版诊断，留在工程目录）对照：旧 Nano 重定时 SRT 对 Paraformer 的 dS 中位 −0.120s、p10 −1.135、p90 +0.818、极值 −1.801/+1.342。
`syllable_map.py` / `whisper_words.py` / `srt_lint.py` / `package_delivery.py` / `resize_covers.py`（2026-12-20 新增）回归：`syllable_map.py` 在红楼梦42-43 源片 `asr/paraformer.json`（含 hello / AI 两段 ASCII 串，2218 ts / 2218 units / 2223 chars，unit 模式）逐字对上 `retime_para.para_chars`（2223 字 0 mismatch），窗口 3390.8–3393.3 得「而且做的很得体啊本来这些钱」；`asr/nano.json`（含 ってね，2069 ts，char 模式）2069 字 0 mismatch；`chk/cut_para_final.json`（1969 ts / 1969 units / 1969 chars）报 `1:1` 模式；合成 ASCII-run 样例的 unit / `1:1` / char 模式都把时间正确落到各字；`srt_lint.py` 在 `edited_v3.srt` 报 1 error（cue 39「。。」）、`edited_v5.srt` 0 error 0 warning（`--strict` 也 PASS），空 / 纯空白 SRT 报「空 SRT」FAIL，合成样例抓出「？。」「！。」与第 2 行行首「，」、末条末行尾随空格报 ERROR、「好的.」报半角 `.` 紧贴汉字 WARN（只 1 error + 1 warning），且不误报「？！」「！？」；`package_delivery.py` 在临时目录跑通（四比例封面映射、原始录屏硬链接 samefile、ffprobe 自动时长标签 0m40s、manifest md5、源=目标时跳过不报 SameFileError、夹里有过期文件 / 过期子目录 / base 层多余项都报错而 `--allow-extra` 放行且不进清单、`--stem` 含 `/`/`:`/首尾空格/结尾点与 `--tag` 含 `|` 都在创建目录前拒绝、缺 raw / 封面在落盘前退出、dur_tag 180.5→3m01s）；`resize_covers.py` 四比例输出 1920×1080 / 1440×1080 / 1080×1920 / 1080×1440 与 320px 缩略图、缺 3:4 跳过并删掉旧的 `cover_34.png` 及缩略图；两脚本合计 32 项检查全 PASS；`whisper_words.py` 在 GPU 上自动预载 DLL 输出词级时间，48 kHz wav、坏 clips 行、越界区间都在加载模型前报错退出；4.3.1 音频-only 两遍 AAC 预演与「成片 → alimiter 限幅 mp4」链抽出的 16k wav md5 一致（40 s 样本）。
`vfr_sync_check.py` / `real_frame_covers.py`（2026-12-25 新增）用拓竹 A1 开箱真实工程回归：`vfr_sync_check.py pts` 在 A 段（12077 帧 / 402.5 s，90 kHz tick）报 64.2% 恰 3000 tick、k=7281→7282 长帧 4401 tick（48.9 ms）、k 7298–10377 节奏段 3079 帧 2998.30 tick（30.017 fps）dev +10.6→−47.6 ms、k 10407–11656 回到 3000 tick 但 dev 钉在 −38～−41 ms、k 11669→11670 长帧 4440 tick（49.3 ms）、最大偏差 55.04 ms @ t=344.24 s、index-identity 3369/12077 槽取错帧（最多 1.65 帧）→ DRIFT；B（24188 帧）/ C（35804 帧）最大偏差 10.06 / 10.02 ms、0 槽取错 → OK；`frames` 对交付 v7 mp4 跑 22 段 66 点：64 OK + 2 TIE（b_screen_on k=137、c_mid4 k=109 两处静态画面 MAD 打平）+ 0 MISMATCH → PASS（a_heavy k=88/547/1006 `active=10424/10883/11342 near=+0(−7.7/−7.8/−6.2 ms) best=+0`；旧 v6 同三点 `best −1`），`audio` 1× 段 +0.90 ms（A/C）/ +0.50 ms（B）、r 0.39–0.92，与旧工程脚本逐段一致。`real_frame_covers.py` 用 `covers/final_frames/f6390,f7419,f780.png` 重出 169/43/916/34 四张交付封面和 320px 缩略图，md5 与交付件逐字节一致（03331757…/608d39ab…/c460ba56…/8f8627a0…）。`render_split.py` / `render_cut.py` / `render_pieces.py` 加 `-bf 0` 后 py_compile 通过（真实渲染未重跑）。
`retime_para.py` / `sync_diag_para.py` / `map_srt_through_plan.py` / `check_keep_coverage.py` / `tighten_energy.py` / `cut_nonspeech_by_subs.py` 及 OCR 5 脚本（2027-01-02 升级）在 11–12 月名句总结片真实工程做了 **20 项正反例回归全 PASS**：把当时里根后晚 0.75～1.33s 的坏字幕对原 v3 音频跑 `sync_diag_para --ctc-json --gate` 正确判 FAIL（`late_ctc=38`、`neg_windows=7`，抓出 `mind who...` −0.66s），修好后的字幕 PASS（`late_ctc=2`、`neg_windows=0`）；旧无 `--gate` 模式仍 exit 0 且 CSV 236 行不变；`retime_para` 局部窗口与 `--local-window 0` 全局两模式均零重叠且非标点文本零变化（注：默认改局部窗口后，12-16 旧「逐字节一致」复现需显式 `--local-window 0`）；`map_srt_through_plan` 自映射误差 0.00000s 且拒绝超集；`check_keep_coverage` 同时间轴恒等 PASS、删掉 4/5 段后抓出丢 token FAIL、超集分段 FAIL；`tighten_energy` 在 −35dB 下按实测 `p20=-33.5dB` 正确发底噪 WARNING；`cut_nonspeech_by_subs --tighten` 端到端输出过 `srt_lint` 与 `check_keep_coverage` 且残余 ≥0.4s 停顿 = 0；系统 Python 下 `OCR_ENGINE=v6small` 正确抛错拒绝回退 legacy；`extract_verify_frames` + `ocr_dense --frames-dir --require-v6small` 出 `eng=v6small`；`verify_redaction` 老拆框手机号命中/干净 PASS（0/1/1），新 `--target-words "黎君婷"` 抓中「黎君」「婷」同行拆框（`TARGET_MERGED_HITS=1`）与 `--expect-eng` 不符 FAIL、干净 PASS；`render_redaction --cpu --color 0xFFFFFF` 框内像素实测全白。
`ocr_engine.py` / `ocr_dense.py` / `ocr_scan_par.py` / `ocr_pick.py` / `render_redaction.py` / `verify_redaction.py`（2026-12-28 新增，§17）用投诉工信部退 120 块真实工程回归：`ocr_engine.make_engine` 在 `调研/venv_ocr` python 下返回 `v6small`、在 `OCR_ENGINE=auto` 系统 python 下返回 `legacy`（显式 `v6small` 现改为报错拒绝回退）；`verify_redaction.py --dir 调研/results/ocr_verify_v6small --plan plan/cut_plan.json --windows "4372:4548,6082:6523" --phone-digits "182,1576" --id-strings "2649182,649182,49182" --benign "备案号,ICP,10086,2026,Copyright"` 复现 `files=401 kept_covered=398 expected=398 missing=0 PHONE_HITS=0 ID_HITS=0 MERGED_HITS=0 ANY_DIGIT_OTHER=120` → PASS（旧栈 `redact/ocr_verify` 同命令 ANY_DIGIT_OTHER=1、PASS）；`render_redaction.py --cpu` 在 30 帧 320×240 合成片（`color` 白底 + 1 框 f5..f10 `[10,10,50,50]`）出片：f4/f11 全白 255、f5/f10 框内 24.3（≈`0x18181A`）框外 255（1080p 源未重渲）；`ocr_dense.py` 主循环修复后 `--chunk 1` 2 任务 2 帧均出（旧版只出 1 帧 / 单任务死锁）。

## 交付目录

**2026-12-11 用户最终口径：成果夹只留 `上传\` + `原始录屏\` 两个子夹**；工程代码/数据留在 `Agent-Videos\<项目>\`（不放 junction、不复制代码），剪辑报告/加回菜单/源脚本都留在工程目录，不进成果夹：

```
%USERPROFILE%\Videos\<片名>\
  上传\        4K 成片（按标题命名，如 `菊花十二首，多是苦愁少有乐／红楼梦38回_4K_23m20s.mp4`）
               四比例封面（`…_封面_16x9.png` / `_4x3` / `_9x16`，投抖音主页另出 `_3x4`）
               单独 SRT（与成片同名前缀 `.srt`）、上传信息.txt（标题原文）
  原始录屏\    源录屏（timestamp 命名 mp4）
```

- 1080p 预览不上传、不保留。
- 成片文件名里的全角 `／` 是文件名的一部分，不是子目录分隔符；脚本复制时按 `os.path.join(up, '<完整文件名>')` 处理（把它当路径会 FileNotFoundError）。
- 交付更新：改字幕重烧后的新版直接**覆盖** `上传\` 里同名成片和 SRT（v5→v6→v7 都这样），旧版 md5/字节数记进工程目录的 `剪辑报告.md`，上传夹不放多版本。
- 清理口径：Agent-Videos 工程目录只留代码/数据（py/json/srt/ass/csv/md/log/txt），删掉母版、成片、中间 wav、抽帧 png、`__pycache__` 等大文件（红楼梦38 清理后约 57MB）；原始录屏素材保留。

**一条命令打包（`scripts/package_delivery.py`，2026-12-20 起）**：

```powershell
python scripts/package_delivery.py --base "$env:USERPROFILE\Videos\<片名>" --stem "凤姐心机算尽巧凑份子，宝玉不安羞愧暗祭金钏／红楼梦42-43回" `
  --mp4 final_subs_v2c.mp4 --srt plan/edited_v5.srt --raw "$env:USERPROFILE\Videos\2026-12-20 10-11-49.mp4" --upload-info 上传信息.txt
```

建 `上传\` + `原始录屏\`、复制成片（`<stem>_4K_<时长>.mp4`——时长标签由 ffprobe 取视频流时长四舍五入到秒自动生成，477.733 s → `7m58s`，`--tag` 可覆盖）/ SRT / 封面（`covers/cover_169|43|916|34.png` → `…_封面_16x9|4x3|9x16|3x4.png`，缺 3:4 自动跳过）/ 上传信息.txt；原始录屏用 `os.link` 硬链接（同盘不占空间，已存在则校验是同一文件）；复制后逐个比对 md5，最后写工程目录 `delivery_manifest.txt`（每个交付文件的 md5 + 字节）。所有输入先校验再落盘；`上传\`/`原始录屏\` 里若有不属于本次的旧文件或目录（例如重剪后时长标签变了留下的旧 `<oldtag>.mp4`）直接报错退出，清理后再跑（`--allow-extra` 可放行，但清单只写本次文件）；`<base>` 下除 `上传\`/`原始录屏\` 外的任何项同样报错。`--stem`/`--tag` 必须是不含 `< > : " / \ | ? *`、首尾无空格、不以 `.` 结尾的文件名片段（标题里的斜杠写全角 `／`），否则在任何写入前退出。

## 交付前自检

- [ ] 全量解码 0 错误
- [ ] 视频流与音频流等长
- [ ] 帧数 = 时长 × fps（分段渲染）
- [ ] 词级审计的可疑词已归零，或已全部加回（第 4.1 步）
- [ ] 校对稿已过 raw→patched 差分门禁（3.2）：`raw_patched_diff_gate.py` 列出的差异逐条有结论，无未解释的 ≥2 字删除
- [ ] `edited.srt` 条数 = 保留句数，无丢句
- [ ] 声音停顿已按音轨实测（50ms RMS，阈值高于本片底噪）：≥0.4s 安静停顿为 0；`sub_gap_stats.py` 只作字幕显示辅助、不当声音停顿证明（4.2.6）
- [ ] 成片与源片音画映射漂移 ≤1 个采样点（`qa_cut_drift.py`）；`alimiter` 带 `latency=1`（默认 false 会滞后 +5 ms）
- [ ] **VFR 手机/相机源片（或用户报音画不同步）**：`vfr_sync_check.py pts --raw` 量过 PTS 漂移；CFR 用 `-vf fps=30` 按时间戳重采样（不是帧序号）；成片 `frames` 全 OK、`audio` 1× 段 |shift| ≤ 2 ms；`has_b_frames=0`、首包 pts=dts、视频 elst media_time=0（§5.1、§6.4）；重建过视频/音频链后 ebur128 TP 已重测
- [ ] **素材朝向已核对（§1，用户定「所有都是正对观看者」）**：每段原始素材用 `-noautorotate` 存储帧验过自然正向（手臂/身体朝向 + 多个印刷文字 + 多段同向 + 全时间线扫描）；rotation 元数据只作参考；原生横屏用满幅、无侧倒 / 竖窗 / 模糊底；成片抽帧（含用户截图时刻）目检每段画面正对观众
- [ ] 封面：实拍/开箱/产品类**两版全出**给用户选——AI 版 `covers/ai/`（Codex + 真帧参考）+ 真帧版 `covers/real/`（`real_frame_covers.py`，底图帧已裁章节条），两版都逐字放大验字 + 320px 缩略图可读；用户选定的一版复制为 `covers/cover_169|43|916|34.png` 交付，另一版留档并在报告记两版 md5；概念/讲解/剧情类可只出 AI 版（§13 第 8 条）
- [ ] `check_ass.py` 0 mismatch；抽 2–4 帧 + 每个改动过的 cue ≥1 帧确认字幕内容与位置（6.2/6.3）
- [ ] 定稿 SRT 已过 `srt_lint.py`：0 error（3.2）
- [ ] **成片复听门禁 PASS（4.3，零白名单）**：`cut_asr_timeline_check.py` exit 0——文本缺失 0（少 1 个字也 FAIL）、未覆盖 ASR 字 0、空隙语音 0；词序对调单列；对上传夹最终 SRT 复跑同样 PASS
- [ ] 门禁预演（4.3.1）做过：烧前用最终音频链（含两遍 AAC + `alimiter latency=1`）预演 Nano 并 PASS；烧后成片 16k wav md5 与预演一致（或已对成片重跑 Nano）；insert 字已按 4.3.2 裁决并留证据
- [ ] **字幕同步与反向保留验收（4.2.6/4.3）**：`sync_diag_para.py --ctc-json <同音频短窗 Nano CTC> --gate` PASS（独立判据 `late_ctc` / `neg_windows` / `compressed` 均达标，不只信 retime 同源自证的 `+0.080s`）；紧剪后 `check_keep_coverage.py` PASS（无超集源槽位、无语音 token 被删丢）；语言时长无压缩句，`srt_lint` 0 error
- [ ] 只改字幕重烧后：成片 16k 音轨 md5 与上一版一致（复用 `cut_nano.json`）或已重跑 Nano；音轨 md5 记进剪辑报告
- [ ] 首帧/尾帧不黑、字幕居中且不挡关键 UI
- [ ] **口播/片中提到的链接已做成片尾链接卡（§16）**：链接地址（逐字抄自源片）+ 二维码 + 怎么用 1–3 步；二维码从成片帧（4K 与 1080p）回读通过；成片时长已含卡片段，时长标签 / 会话标题 / 上传信息 / 报告已随之更新
- [ ] **隐私打码（用户要求时，§17）**：遮挡在源片/源帧槽位阶段以不透明 `t=fill`（颜色随背景色，白底用 `0xFFFFFF`）整条版式带覆盖、留残字/滑动余量、分块重叠 >800px；打码后像素 OCR 回扫（预抽 JPG 更快，OCR venv 且 `engine=v6small`）过 `verify_redaction.py`：`missing=0`、目标命中（手机号或 `--target-words`）单框与同行合框全 0、`--expect-eng v6small` 无错配；报告留工程；敏感时段抽帧目检盖住整行；VLM 不作门禁；用户定稿前打码 plan/filter/分段 JSON 已保留可重建
- [ ] 补拍清单是按"真机展示"判的，不是按文字裁切
- [ ] 紧剪成片残余声音空档：在本片底噪之上阈值（底噪高时 −32/−31dB，底噪低时 −35dB）下 **≥0.4s 为 0**（≥0.3s 允许零星几处、最长 ≤0.35s）；用户试听过的打字声/句间停顿已按其时间点核对
- [ ] 加回菜单按最终时间轴重算，每轮被删区间有 `round` 标记
- [ ] 三比例封面已出（16:9 / 4:3 / 9:16）；投抖音主页另出 3:4（1080×1440），320px 缩略图下主标题可读；AI 图内文字逐字放大验过
- [ ] 视频标题与各章节标题已经用户确认（先拟候选 → 用户选定后才烧章节条、出封面、定成片名，§11/§15）
- [ ] 标题已同步：成片名 / 会话标题 / 封面主标题同一套用户确认过的文案（§15）
- [ ] 交付目录只有 `上传\` 与 `原始录屏\`（`package_delivery.py` 打包，`delivery_manifest.txt` 有 md5+字节）；上传夹成片/SRT 的 md5、旧版 md5 已记进 `剪辑报告.md`；工程目录已清理大文件
- [ ] 动效版（如做了）：每条动效抽帧核对，未压字幕带/人像；全解码 0 错误、帧数一致；时间轴重剪后已用新 SRT 重编译
