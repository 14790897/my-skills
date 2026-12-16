#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地 FunASR 转写（GPU）：音视频 -> 16k 单声道 wav -> Paraformer-zh + fsmn-vad + ct-punc
-> JSON（字级毫秒时间戳）+ 可选 SRT。

依赖（CUDA 版必须显式钉版本，原因见 SKILL.md 2.2）：
  pip install -U funasr
  pip install torch==2.11.0+cu126 torchaudio==2.11.0+cu126 \
      --index-url https://download.pytorch.org/whl/cu126

用法：
  python funasr_transcribe.py --src input.mp4 --out funasr.json --srt lecture.srt \
      --device cuda:0 --hotword "张三 STM32H743 红外模块"

注意：
- timestamp 是「非标点字符」的字级毫秒时间戳，标点由 ct-punc 生成、没有时间戳；
  对时间轴时只数非标点字符，不要按字符串下标。
- 长音频偶尔有末尾几个字没有时间戳，本脚本按最后一个时间戳收尾。
"""
import argparse
import io
import json
import os
import subprocess
import time

PUNCT = "，。！？；：、（）“”‘’,.!?;:() "
END = "。！？；!?;"


def extract_wav(src, out, start, end):
    cmd = ["ffmpeg", "-y", "-v", "error"]
    if start is not None:
        cmd += ["-ss", str(start)]
    if end is not None:
        cmd += ["-t", str(end - (start or 0.0))]
    cmd += ["-i", src, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", out]
    subprocess.run(cmd, check=True)


def chars_with_time(r):
    """[char, start, end]；标点的时间为 None。"""
    text = r.get("text", "")
    ts = r.get("timestamp") or []
    last = ts[-1] if ts else [0, 0]
    chars = []
    j = 0
    for c in text:
        if c in PUNCT:
            chars.append([c, None, None])
            continue
        if j < len(ts):
            s, e = ts[j][0] / 1000.0, ts[j][1] / 1000.0
        else:
            s, e = last[0] / 1000.0, last[1] / 1000.0
        j += 1
        chars.append([c, s, e])
    return chars


def split_by_len(seg, maxc):
    """按逗号优先把长句切成 <= maxc 字。"""
    txt = "".join(c[0] for c in seg)
    if len(txt) <= maxc:
        return [seg]
    cands = [i + 1 for i, c in enumerate(seg) if c[0] in "，、；：,;:"]
    target = len(txt) / 2.0
    best = None
    for p in cands:
        n = len("".join(c[0] for c in seg[:p]))
        if 8 <= n <= len(txt) - 8:
            score = abs(n - target)
            if best is None or score < best[0]:
                best = (score, p)
    if best is None:
        best = (0, len(txt) // 2)
    p = best[1]
    return split_by_len(seg[:p], maxc) + split_by_len(seg[p:], maxc)


def fmt_ts(t):
    ms = max(0, int(round(t * 1000)))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def build_srt(r, out, offset=0.0, maxc=42, min_cue=0.6, lead=0.06, tail=0.14,
              pause_split=2.0):
    chars = chars_with_time(r)
    sentences, cur = [], []
    for c in chars:
        cur.append(c)
        if c[0] in END:
            sentences.append(cur)
            cur = []
    if cur:
        sentences.append(cur)

    # 句子内部的长停顿也断开：否则 VAD 把几十秒算进同一条 cue
    if pause_split > 0:
        units = []
        for sent in sentences:
            piece, prev_end = [], None
            for c in sent:
                if piece and c[1] is not None and prev_end is not None \
                        and c[1] - prev_end > pause_split:
                    units.append(piece)
                    piece = []
                piece.append(c)
                if c[2] is not None:
                    prev_end = c[2]
                elif c[1] is not None:
                    prev_end = c[1]
            if piece:
                units.append(piece)
        sentences = units

    cues = []
    for sent in sentences:
        for chunk in split_by_len(sent, maxc):
            text = "".join(c[0] for c in chunk).strip()
            st = [c[1] for c in chunk if c[1] is not None]
            en = [c[2] for c in chunk if c[2] is not None]
            if not text or not st:
                continue
            a = max(0.0, min(st) - lead + offset)
            b = max(en) + tail + offset
            if b - a < min_cue:
                b = a + min_cue
            cues.append([a, b, text])

    fixed = []
    for a, b, t in cues:
        if fixed and a < fixed[-1][1] + 0.02:
            a = fixed[-1][1] + 0.02
        if b <= a:
            b = a + 0.3
        fixed.append([a, b, t])

    with io.open(out, "w", encoding="utf-8") as f:
        for i, (a, b, t) in enumerate(fixed, 1):
            f.write("%d\n%s --> %s\n%s\n\n" % (i, fmt_ts(a), fmt_ts(b), t))
    print("srt cues %d, %.2fs - %.2fs -> %s"
          % (len(fixed), fixed[0][0], fixed[-1][1], out))


def main():
    ap = argparse.ArgumentParser(description="本地 FunASR GPU 转写（Paraformer-zh + fsmn-vad + ct-punc）")
    ap.add_argument("--src", required=True, help="音视频文件")
    ap.add_argument("--out", default="funasr.json", help="FunASR 原始 JSON（text + 字级 timestamp）")
    ap.add_argument("--srt", default=None, help="可选：同时输出 SRT")
    ap.add_argument("--device", default="cuda:0", help="cuda:0 / cpu")
    ap.add_argument("--hotword", default="", help="空格分隔的人名/术语")
    ap.add_argument("--batch-size-s", type=int, default=300)
    ap.add_argument("--start", type=float, default=None, help="只转这一段（冒烟测试用）")
    ap.add_argument("--end", type=float, default=None)
    ap.add_argument("--max-cue", type=int, default=42)
    ap.add_argument("--min-cue", type=float, default=0.6)
    ap.add_argument("--lead", type=float, default=0.06)
    ap.add_argument("--tail", type=float, default=0.14)
    ap.add_argument("--pause-split", type=float, default=2.0,
                    help="句内停顿超过该秒数就断成两条 cue（0 = 不断）")
    a = ap.parse_args()

    wav = os.path.splitext(a.out)[0] + ".wav"
    extract_wav(a.src, wav, a.start, a.end)
    print("wav ready", wav, flush=True)

    from funasr import AutoModel
    t0 = time.time()
    model = AutoModel(model="paraformer-zh", vad_model="fsmn-vad", punc_model="ct-punc",
                      device=a.device, disable_update=True, disable_pbar=True)
    print("model loaded %.1fs on %s" % (time.time() - t0, a.device), flush=True)
    kw = {"input": wav, "batch_size_s": a.batch_size_s}
    if a.hotword.strip():
        kw["hotword"] = a.hotword.strip()
    res = model.generate(**kw)
    print("generate done %.1fs" % (time.time() - t0), flush=True)

    with io.open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print("wrote", a.out, "results", len(res))

    if a.srt and res:
        if len(res) > 1:
            print("note: %d results returned; SRT uses the first" % len(res))
        build_srt(res[0], a.srt, a.start or 0.0, a.max_cue, a.min_cue, a.lead, a.tail,
                  a.pause_split)


if __name__ == "__main__":
    main()
