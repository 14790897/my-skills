# -*- coding: utf-8 -*-
"""Check subtitle sync against Paraformer char times and 50ms RMS energy pauses.

Prints the two numbers that define "in sync":
  - para first char - cue start: median should be about +lead (cue appears lead s before speech)
  - cue start - pause end (neg=early): median should be ~0 (cue appears as the pause ends)
and writes a per-cue CSV.
"""
import argparse
import array
import csv
import difflib
import io
import json
import math
import re
import statistics
import wave

PUNCT = set("，。！？；：、（）“”‘’,.!?;:() \n\r\t")


def parse_srt(path):
    txt = io.open(path, encoding="utf-8-sig").read().replace("\r\n", "\n")
    cues = []
    for block in re.split(r"\n\s*\n", txt.strip()):
        ls = block.split("\n")
        ti = next(i for i, l in enumerate(ls) if "-->" in l)
        m = re.search(r"(\d+):(\d+):(\d+),(\d+) --> (\d+):(\d+):(\d+),(\d+)", ls[ti])
        g = [int(x) for x in m.groups()]
        a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
        b = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        cues.append({"a": a, "b": b, "text": "\n".join(ls[ti + 1:]).strip("\n")})
    return cues


def para_chars(path):
    r = json.load(io.open(path, encoding="utf-8"))
    if isinstance(r, dict):
        r = [r]
    r = r[0]
    text, ts = r["text"], r["timestamp"]
    out = []
    j = 0
    i = 0
    while i < len(text):
        c = text[i]
        if c in PUNCT:
            i += 1
            continue
        if ord(c) < 128 and c.isalnum():
            k = i
            while k < len(text) and ord(text[k]) < 128 and text[k].isalnum():
                k += 1
            s, e = ts[j][0] / 1000.0, ts[j][1] / 1000.0 if j < len(ts) else (out[-1][2] if out else 0.0)
            j += 1
            run = text[i:k]
            n = len(run)
            for m, ch in enumerate(run.lower()):
                out.append((ch, s + (e - s) * m / n, s + (e - s) * (m + 1) / n))
            i = k
        else:
            s, e = (ts[j][0] / 1000.0, ts[j][1] / 1000.0) if j < len(ts) else (out[-1][2] if out else 0.0)
            j += 1
            out.append((c.lower(), s, e))
            i += 1
    return out


def energy_gaps(wav, thr=-40.0, win_s=0.05, minlen=0.08):
    w = wave.open(wav, "rb")
    sr = w.getframerate()
    n = w.getnframes()
    ch = w.getnchannels()
    a = array.array("h")
    a.frombytes(w.readframes(n))
    w.close()
    if ch > 1:
        a = array.array("h", a[::ch])
    win = int(sr * win_s)
    db = []
    for i in range(0, len(a) - win + 1, win):
        seg = a[i:i + win]
        s = sum(v * v for v in seg)
        db.append(20 * math.log10((s / win) ** 0.5 / 32768 + 1e-12))
    gaps = []
    st = None
    for i, v in enumerate(db + [0.0]):
        if v < thr and i < len(db):
            if st is None:
                st = i
        else:
            if st is not None:
                g0, g1 = st * win_s, i * win_s
                if g1 - g0 >= minlen:
                    gaps.append((g0, g1))
                st = None
    return gaps


def main():
    ap = argparse.ArgumentParser(description="字幕同步诊断：字幕条起止 vs Paraformer 字级时间 + 50ms RMS 能量停顿")
    ap.add_argument("--srt", required=True, help="成片字幕 SRT")
    ap.add_argument("--para", required=True, help="成片音轨 Paraformer JSON")
    ap.add_argument("--wav", required=True, help="成片音轨 16k 单声道 wav")
    ap.add_argument("--out", default="sync_diag_para.csv")
    ap.add_argument("--thr", type=float, default=-40.0, help="能量停顿阈值 dBFS（默认 −40）")
    ap.add_argument("--pause-win", type=float, default=0.45, help="条起点前后多少秒内找停顿")
    args = ap.parse_args()

    cues = parse_srt(args.srt)
    chars = para_chars(args.para)
    old = []
    for ci, c in enumerate(cues):
        for ch in c["text"]:
            if ch not in PUNCT:
                old.append((ch.lower(), ci))
    old_str = "".join(c for c, _ in old)
    new_str = "".join(c for c, _, _ in chars)
    sm = difflib.SequenceMatcher(None, old_str, new_str, autojunk=False)
    print("srt chars %d, para chars %d, similarity %.4f" % (len(old_str), len(new_str), sm.ratio()))
    per = [[] for _ in cues]
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                per[old[i1 + k][1]].append((chars[j1 + k][1], chars[j1 + k][2]))
        elif tag == "replace" and j2 > j1:
            for k in range(i2 - i1):
                per[old[i1 + k][1]].append((chars[j1][1], chars[j2 - 1][2]))
    gaps = energy_gaps(args.wav, thr=args.thr)
    print("energy gaps >=0.08s at %gdB:" % args.thr, len(gaps))
    rows = []
    for ci, c in enumerate(cues):
        ps = per[ci]
        ds = (min(s for s, _ in ps) - c["a"]) if ps else float("nan")
        de = (max(e for _, e in ps) - c["b"]) if ps else float("nan")
        near = [g for g in gaps if abs(g[1] - c["a"]) <= args.pause_win]
        if near:
            g = min(near, key=lambda x: abs(x[1] - c["a"]))
            sd = c["a"] - g[1]
            pd = (min(s for s, _ in ps) - g[1]) if ps else float("nan")
        else:
            sd = pd = float("nan")
        rows.append((ci + 1, c["a"], c["b"], ds, de, sd, pd, len(ps), c["text"].replace("\n", "/")))

    def stats(name, vals):
        v = sorted(x for x in vals if x == x)
        if not v:
            print(name, "no data")
            return
        q = lambda p: v[min(len(v) - 1, int(len(v) * p))]
        print("%s: n=%d median %+.3f mean %+.3f p10 %+.3f p25 %+.3f p75 %+.3f p90 %+.3f min %+.3f max %+.3f" % (
            name, len(v), statistics.median(v), statistics.mean(v), q(.1), q(.25), q(.75), q(.9), v[0], v[-1]))

    stats("para first char - cue start", [r[3] for r in rows])
    stats("para last char end - cue end", [r[4] for r in rows])
    stats("cue start - pause end (neg=early)", [r[5] for r in rows])
    stats("para first char - pause end", [r[6] for r in rows])
    stats("(cue start - pause end) minus (para first char - pause end)", [r[5] - r[6] for r in rows])
    worst = sorted((r for r in rows if r[3] == r[3]), key=lambda r: -abs(r[3]))
    for r in worst[:8]:
        print("  worst cue %2d %7.3f-%7.3f  first-char-cueStart %+.3f  last-char-cueEnd %+.3f  %s" % (
            r[0], r[1], r[2], r[3], r[4], r[8][:24]))
    with io.open(args.out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["cue", "start", "end", "para_first_minus_start", "para_last_minus_end",
                    "start_minus_pause_end", "para_first_minus_pause_end", "matched_chars", "text"])
        for r in rows:
            w.writerow([r[0], "%.3f" % r[1], "%.3f" % r[2], "%+.3f" % r[3], "%+.3f" % r[4],
                        "%+.3f" % r[5], "%+.3f" % r[6], r[7], r[8]])
    print("wrote", args.out)


if __name__ == "__main__":
    main()
