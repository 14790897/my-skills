# -*- coding: utf-8 -*-
"""Retime proofread subtitle cues on Paraformer-zh char timestamps (cut-audio ASR).

Why not Fun-ASR-Nano: on tightly-cut audio Nano's char timestamps are nearly uniform
(~200ms/char) and ignore real pauses, so cues retimed on them (and chained end->start)
drift 1-3s from the voice. Paraformer's CIF char timestamps follow the acoustic pauses.
Nano stays the text/gate model; the proofread text is untouched here.

Paraformer JSON: one timestamp per Chinese char, one per contiguous ASCII alnum run
(the run's span is split evenly across its chars).
"""
import argparse
import csv
import difflib
import io
import json
import re

PUNCT = set("，。！？；：、（）“”‘’,.!?;:() \n\r\t")


def load_para(path):
    r = json.load(io.open(path, encoding="utf-8"))
    if isinstance(r, dict):
        r = [r]
    return r[0]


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


def para_chars(r):
    text, ts = r["text"], r["timestamp"]
    n_ts = len(ts)
    out = []
    j = 0
    i = 0
    while i < len(text):
        c = text[i]
        if c in PUNCT:
            i += 1
            continue
        if j >= n_ts:  # long-audio tail can miss timestamps: extrapolate at 0.2s/char
            base = out[-1][2] if out else 0.0
            if ord(c) < 128 and c.isalnum():
                k = i
                while k < len(text) and ord(text[k]) < 128 and text[k].isalnum():
                    k += 1
                run = text[i:k]
                for m, ch in enumerate(run.lower()):
                    out.append((ch, base + 0.2 * m, base + 0.2 * (m + 1)))
                i = k
            else:
                out.append((c.lower(), base, base + 0.2))
                i += 1
            continue
        if ord(c) < 128 and c.isalnum():
            k = i
            while k < len(text) and ord(text[k]) < 128 and text[k].isalnum():
                k += 1
            s, e = ts[j][0] / 1000.0, ts[j][1] / 1000.0
            j += 1
            run = text[i:k]
            n = len(run)
            for m, ch in enumerate(run.lower()):
                out.append((ch, s + (e - s) * m / n, s + (e - s) * (m + 1) / n))
            i = k
        else:
            s, e = ts[j][0] / 1000.0, ts[j][1] / 1000.0
            j += 1
            out.append((c.lower(), s, e))
            i += 1
    return out, j, n_ts


def fmt(t):
    ms = max(0, int(round(t * 1000)))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def main():
    ap = argparse.ArgumentParser(description="Paraformer 字级时间重定时字幕（紧剪成片用；Nano 时间均匀不可作锚点）")
    ap.add_argument("--srt", required=True, help="待重定时的字幕（校对稿/手排换行稿，文本不动）")
    ap.add_argument("--para", required=True, help="成片音轨 Paraformer JSON（funasr_transcribe.py 输出）")
    ap.add_argument("--out", required=True, help="输出 SRT")
    ap.add_argument("--report", default="retime_para_report.csv")
    ap.add_argument("--total", type=float, default=None, help="成片总长秒；缺省=Paraformer 末字结束 + tail")
    ap.add_argument("--lead", type=float, default=0.08, help="条起点 = 首字时间 − lead")
    ap.add_argument("--tail", type=float, default=0.16, help="末条终点 = 末字时间 + tail")
    ap.add_argument("--gap", type=float, default=0.04, help="条间空隙（下一条起点 − gap = 上一条终点）")
    ap.add_argument("--min-dur", type=float, default=0.3, help="条最短时长兜底")
    ap.add_argument("--first-start", type=float, default=0.02, help="第 1 条起点")
    args = ap.parse_args()

    cues = parse_srt(args.srt)
    new, used, n_ts = para_chars(load_para(args.para))
    total = args.total if args.total is not None else (new[-1][2] + args.tail if new else 0.0)
    old = []
    for ci, c in enumerate(cues):
        for ch in c["text"]:
            if ch not in PUNCT:
                old.append((ch.lower(), ci))
    old_str = "".join(c for c, _ in old)
    new_str = "".join(c for c, _, _ in new)
    sm = difflib.SequenceMatcher(None, old_str, new_str, autojunk=False)
    print("cues %d old chars %d para chars %d (timestamps %d used %d) similarity %.4f" % (
        len(cues), len(old_str), len(new_str), n_ts, used, sm.ratio()))

    times = [None] * len(old)
    matched = [False] * len(old)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        n = i2 - i1
        if tag == "equal":
            for k in range(n):
                times[i1 + k] = (new[j1 + k][1], new[j1 + k][2])
                matched[i1 + k] = True
        elif tag == "replace" and j2 > j1:
            span_s, span_e = new[j1][1], new[j2 - 1][2]
            for k in range(n):
                times[i1 + k] = (span_s + (span_e - span_s) * k / n, span_s + (span_e - span_s) * (k + 1) / n)
    i = 0
    while i < len(times):
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < len(times) and times[j] is None:
            j += 1
        a = times[i - 1][1] if i > 0 else 0.0
        b = times[j][0] if j < len(times) else (a + 0.2 * (j - i))
        for k in range(i, j):
            times[k] = (a + (b - a) * (k - i) / (j - i), a + (b - a) * (k - i + 1) / (j - i))
        i = j

    by_cue = [[] for _ in cues]
    for k, (ch, ci) in enumerate(old):
        by_cue[ci].append(k)
    raw = []
    for ci in range(len(cues)):
        idx = by_cue[ci]
        raw.append((min(times[k][0] for k in idx), max(times[k][1] for k in idx)))

    starts = []
    for ci in range(len(cues)):
        s = raw[ci][0] - args.lead
        if ci == 0:
            s = args.first_start
        starts.append(max(0.0, s))
    ends = []
    for ci in range(len(cues)):
        # hold the cue through the short pause until just before the next cue; this also keeps
        # the 0.04s junctions covered for the zero-whitelist re-listen gate
        if ci + 1 < len(cues):
            e = starts[ci + 1] - args.gap
        else:
            e = min(total, raw[ci][1] + args.tail)
        e = max(e, starts[ci] + args.min_dur)
        ends.append(e)

    with io.open(args.out, "w", encoding="utf-8") as f:
        for i, (c, s, e) in enumerate(zip(cues, starts, ends), 1):
            f.write("%d\n%s --> %s\n%s\n\n" % (i, fmt(s), fmt(e), c["text"]))

    rows = []
    for ci, c in enumerate(cues):
        idx = by_cue[ci]
        m = sum(1 for k in idx if matched[k])
        rows.append((ci + 1, c["a"], c["b"], starts[ci], ends[ci], starts[ci] - c["a"], ends[ci] - starts[ci], raw[ci][0], raw[ci][1], m, len(idx), c["text"].replace("\n", "/")))
    durs = sorted(r[6] for r in rows)
    print("new durations: min %.2f median %.2f max %.2f; cues <0.8s: %s" % (
        durs[0], durs[len(durs) // 2], durs[-1], [(r[0], round(r[6], 2)) for r in rows if r[6] < 0.8]))
    low = [(r[0], "%d/%d" % (r[9], r[10]), r[11]) for r in rows if r[9] / r[10] < 0.6]
    print("cues with <60%% exact-matched chars:", low)
    with io.open(args.report, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["cue", "old_start", "old_end", "new_start", "new_end", "start_shift", "new_dur", "raw_start", "raw_end", "matched", "chars", "text"])
        for r in rows:
            w.writerow([r[0], "%.3f" % r[1], "%.3f" % r[2], "%.3f" % r[3], "%.3f" % r[4], "%+.3f" % r[5], "%.3f" % r[6], "%.3f" % r[7], "%.3f" % r[8], r[9], r[10], r[11]])
    print("wrote", args.out, args.report)


if __name__ == "__main__":
    main()
