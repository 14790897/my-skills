#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fun-ASR-Nano-2512 长音频转写（默认首选模型，见 SKILL.md 2.3）。

音视频 -> 16k 单声道 wav -> fsmn-vad 切语音 -> 按 <=30s 分块喂 Fun-ASR-Nano-2512
-> 合并字级时间戳 -> 与 funasr_transcribe.py 完全相同的 JSON（text + timestamp 毫秒）
+ 可选 SRT。下游 cutplan/audit/retime 脚本可直接使用。

依赖：torch 2.11.0+cu126、torchvision 0.26.0+cu126、transformers>=5、funasr>=1.4.29

用法：
  python nano_transcribe.py --src input.mp4 --out nano.json --srt lecture.srt \
      --device cuda:0 --max-chunk 30

说明：
- Nano 返回 text（带标点）与 timestamps（与 text 逐字对齐，秒）；标点不给时间，
  本脚本把非标点字写成下游通用的 [[start_ms, end_ms], ...]。
- timestamps 比实际发音系统性偏晚 0.3~0.5s：字幕边界如需更准，可再用
  Paraformer+热词 的字符时间交叉核对（SKILL.md 2.3），或按 --lead/--tail 收紧。
- 长音频按 VAD 语音段切成 <= max_chunk 秒的块；单段过长时在块内能量最低处切，
  避免把字切两半。
"""
import argparse
import array
import io
import json
import os
import shutil
import subprocess
import sys
import time
import wave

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


def read_wav(path):
    w = wave.open(path, "rb")
    sr = w.getframerate()
    n = w.getnframes()
    data = array.array("h")
    data.frombytes(w.readframes(n))
    w.close()
    return data, sr


def write_wav(path, data, sr, a, b):
    w = wave.open(path, "wb")
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(sr)
    w.writeframes(data[a:b].tobytes())
    w.close()


def rms_series(data, sr, a, b, win=0.05):
    step = max(1, int(sr * win))
    out = []
    i = a
    while i < b:
        j = min(b, i + step)
        seg = data[i:j]
        if not seg:
            break
        s = 0
        for v in seg:
            s += v * v
        out.append((i, (s / len(seg)) ** 0.5))
        i = j
    return out


def quietest_point(data, sr, a, b):
    """在 [a,b]（采样点）里找 50ms 能量最低窗口的中心。"""
    rs = rms_series(data, sr, a, b)
    if not rs:
        return (a + b) // 2
    i, _ = min(rs, key=lambda x: x[1])
    return i + int(sr * 0.025)


def get_vad_segments(vad, wav):
    res = vad.generate(input=wav)
    segs = []
    for r in res:
        for s, e in r.get("value") or []:
            segs.append((float(s) / 1000.0, float(e) / 1000.0))
    segs.sort()
    return segs


def build_chunks(segs, data, sr, max_s=30.0, pad=0.25, total_s=None):
    """把 VAD 语音段合并成 <=max_s 的块；单段过长时按能量最低点切。"""
    chunks = []
    cur = None
    for s, e in segs:
        # 单段本身超长：先收掉当前块，再把这段按 quietest 切
        while e - s > max_s:
            if cur is not None:
                chunks.append(cur)
                cur = None
            a = int(s * sr)
            b = min(int((s + max_s) * sr), int(e * sr))
            cut = quietest_point(data, sr, int((s + max_s - 4) * sr), b)
            cut = max(a + sr, min(cut, b))
            chunks.append((s, cut / sr))
            s = cut / sr
        if cur is None:
            cur = [s, e]
        elif e - cur[0] <= max_s:
            cur[1] = e
        else:
            chunks.append(tuple(cur))
            cur = [s, e]
    if cur is not None:
        chunks.append(tuple(cur))

    # 加 pad（进入相邻静音），但不越过相邻块
    padded = []
    for i, (s, e) in enumerate(chunks):
        ps = max(0.0, s - pad)
        pe = e + pad
        if total_s:
            pe = min(pe, total_s)
        if i > 0:
            ps = max(ps, (chunks[i - 1][1] + s) / 2.0)
        if i + 1 < len(chunks):
            pe = min(pe, (e + chunks[i + 1][0]) / 2.0)
        padded.append((ps, pe))
    return padded


def chunk_pairs(res):
    """返回 [(char, start_sec, end_sec)]；标点 start/end 为 None。"""
    text = res.get("text", "") or ""
    ts = res.get("timestamps") or []
    if len(ts) == len(text):
        pairs = list(zip(text, ts))
    else:
        ctc_text = res.get("ctc_text", "") or ""
        ctc_ts = res.get("ctc_timestamps") or []
        if ctc_text and len(ctc_ts) == len(ctc_text):
            pairs = list(zip(ctc_text, ctc_ts))
        else:
            # 最后兜底：把 timestamp 均匀铺到非标点字上
            chars = [c for c in text if c not in PUNCT]
            step = (ts[-1]["end_time"] / max(1, len(chars))) if ts else 0.1
            pairs = [(c, {"start_time": i * step, "end_time": (i + 1) * step})
                     for i, c in enumerate(chars)]
    out = []
    for c, t in pairs:
        if c in PUNCT:
            out.append((c, None, None))
        else:
            st = t.get("start_time")
            en = t.get("end_time")
            out.append((c, float(st), float(en)))
    return out


def fmt_ts(t):
    ms = max(0, int(round(t * 1000)))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def split_by_len(seg, maxc):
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


def build_srt(r, out, offset=0.0, maxc=42, min_cue=0.6, lead=0.06, tail=0.14,
              pause_split=2.0):
    text = r.get("text", "")
    ts = r.get("timestamp") or []
    chars = []
    j = 0
    last = ts[-1] if ts else [0, 0]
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

    sentences, cur = [], []
    for c in chars:
        cur.append(c)
        if c[0] in END:
            sentences.append(cur)
            cur = []
    if cur:
        sentences.append(cur)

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
            t = "".join(c[0] for c in chunk).strip()
            st = [c[1] for c in chunk if c[1] is not None]
            en = [c[2] for c in chunk if c[2] is not None]
            if not t or not st:
                continue
            a = max(0.0, min(st) - lead + offset)
            b = max(en) + tail + offset
            if b - a < min_cue:
                b = a + min_cue
            cues.append([a, b, t])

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
    ap = argparse.ArgumentParser(description="Fun-ASR-Nano-2512 长音频转写")
    ap.add_argument("--src", required=True, help="音视频文件")
    ap.add_argument("--out", default="nano.json", help="输出 JSON（text + 字级 timestamp 毫秒）")
    ap.add_argument("--srt", default=None, help="可选：同时输出 SRT")
    ap.add_argument("--device", default="cuda:0")
    ap.add_argument("--max-chunk", type=float, default=30.0, help="单块秒数上限")
    ap.add_argument("--pad", type=float, default=0.25, help="每块前后补静音秒数")
    ap.add_argument("--start", type=float, default=None)
    ap.add_argument("--end", type=float, default=None)
    ap.add_argument("--max-cue", type=int, default=42)
    ap.add_argument("--min-cue", type=float, default=0.6)
    ap.add_argument("--lead", type=float, default=0.06)
    ap.add_argument("--tail", type=float, default=0.14)
    ap.add_argument("--pause-split", type=float, default=2.0)
    ap.add_argument("--chunk-dir", default=None)
    ap.add_argument("--keep-chunks", action="store_true")
    a = ap.parse_args()

    t0 = time.time()
    stem = os.path.splitext(a.out)[0]
    wav = stem + ".asr.wav"
    if os.path.abspath(a.src) == os.path.abspath(wav):
        pass
    else:
        extract_wav(a.src, wav, a.start, a.end)
    data, sr = read_wav(wav)
    total_s = len(data) / sr
    print("wav ready %s  %.2fs" % (wav, total_s), flush=True)

    from funasr import AutoModel
    vad = AutoModel(model="fsmn-vad", device=a.device,
                    disable_update=True, disable_pbar=True)
    segs = get_vad_segments(vad, wav)
    speech = sum(e - s for s, e in segs)
    print("vad segments %d  speech %.1fs (%.1f%%)" % (len(segs), speech, 100 * speech / total_s),
          flush=True)

    chunks = build_chunks(segs, data, sr, a.max_chunk, a.pad, total_s)
    print("chunks %d" % len(chunks), flush=True)

    chunk_dir = a.chunk_dir or (stem + "_chunks")
    os.makedirs(chunk_dir, exist_ok=True)

    nano = AutoModel(model="FunAudioLLM/Fun-ASR-Nano-2512", device=a.device,
                     disable_update=True, disable_pbar=True)
    print("nano loaded %.1fs" % (time.time() - t0), flush=True)

    all_chars = []
    parts = []
    for i, (s, e) in enumerate(chunks):
        path = os.path.join(chunk_dir, "c%04d.wav" % i)
        write_wav(path, data, sr, int(s * sr), int(e * sr))
        res = nano.generate(input=path)[0]
        pairs = chunk_pairs(res)
        parts.append(res.get("text", ""))
        for c, st, en in pairs:
            if st is None:
                all_chars.append([c, None, None])
            else:
                all_chars.append([c, s + st, s + en])
        if (i + 1) % 10 == 0 or i + 1 == len(chunks):
            print("  %d/%d  %.0fs elapsed" % (i + 1, len(chunks), time.time() - t0), flush=True)

    if not a.keep_chunks:
        shutil.rmtree(chunk_dir, ignore_errors=True)

    # 合并文本：块间长空档且两侧都不是标点时补一个逗号
    text = []
    prev_end = None
    for idx, (c, st, en) in enumerate(all_chars):
        if c not in PUNCT and st is not None:
            if prev_end is not None and text and st - prev_end > 0.8 \
                    and text[-1] not in PUNCT and c not in PUNCT:
                text.append("，")
            prev_end = en
        text.append(c)
    full_text = "".join(text)

    timestamp = [[int(round(st * 1000)), int(round(en * 1000))]
                 for c, st, en in all_chars if c not in PUNCT and st is not None]

    r = {"text": full_text, "timestamp": timestamp, "model": "Fun-ASR-Nano-2512",
         "chunks": len(chunks), "speech_s": round(speech, 2)}
    with io.open(a.out, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=1)
    print("wrote %s  chars %d  %.1fs" % (a.out, len(full_text), time.time() - t0))

    if a.srt:
        build_srt(r, a.srt, a.start or 0.0, a.max_cue, a.min_cue, a.lead, a.tail,
                  a.pause_split)


if __name__ == "__main__":
    main()
