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
    ap.add_argument("--min-dur", type=float, default=0.3, help="条最短时长兜底（不再允许撑过下一条起点造成重叠）")
    ap.add_argument("--first-start", type=float, default=0.02, help="第 1 条起点")
    ap.add_argument("--local-window", type=float, default=8.0,
                    help="局部约束对齐的每窗最大秒数参考（默认 8.0；0 = 旧版整篇 SequenceMatcher 全局对齐）。局部窗口限制在单调游标附近，防英文/同音字大块错配把整条起点拽后 1 秒")
    ap.add_argument("--window-pad-chars", type=int, default=60, help="局部对齐窗口额外前瞻字符数余量")
    args = ap.parse_args()

    cues = parse_srt(args.srt)
    new, used, n_ts = para_chars(load_para(args.para))
    total = args.total if args.total is not None else (new[-1][2] + args.tail if new else 0.0)
    by_cue = []
    old = []
    for ci, c in enumerate(cues):
        idxs = []
        for ch in c["text"]:
            if ch not in PUNCT:
                idxs.append(len(old))
                old.append((ch.lower(), ci))
        by_cue.append(idxs)
    old_str = "".join(c for c, _ in old)
    new_str = "".join(c for c, _, _ in new)
    times = [None] * len(old)
    matched = [False] * len(old)

    def put_replace(idxs_slice, j1, j2, n_srt):
        span_s, span_e = new[j1][1], new[j2 - 1][2]
        # cap spread over huge ASR holes so replace blocks never stretch over multi-second non-speech gaps
        span = min(span_e - span_s, max(0.08 * n_srt, 0.4 * n_srt))
        span = max(span, 0.04 * n_srt)
        for k in range(n_srt):
            times[idxs_slice[k]] = (span_s + span * k / max(1, n_srt), span_s + span * (k + 1) / max(1, n_srt))

    def fill_unmatched(lo, hi):
        # fill None runs inside times[lo:hi] compactly between surrounding anchors, capped per-char span
        i = lo
        while i < hi:
            if times[i] is not None:
                i += 1
                continue
            j = i
            while j < hi and times[j] is None:
                j += 1
            a = times[i - 1][1] if (i > 0 and times[i - 1] is not None) else (
                times[j][0] - 0.2 * (j - i) if (j < len(times) and times[j] is not None) else 0.0)
            b = times[j][0] if (j < len(times) and times[j] is not None) else (a + 0.2 * (j - i))
            b_cap = min(b, a + 0.25 * (j - i))
            if b_cap <= a:
                b_cap = a + 0.12 * (j - i)
            for k in range(i, j):
                times[k] = (a + (b_cap - a) * (k - i) / (j - i), a + (b_cap - a) * (k - i + 1) / (j - i))
            i = j

    if args.local_window and args.local_window > 0:
        pos = 0
        sim_rates = []
        for ci, idxs in enumerate(by_cue):
            L = len(idxs)
            if L == 0:
                continue
            w0 = max(0, pos - 6)
            w1 = min(len(new), pos + max(3 * L + 40, L + args.window_pad_chars))
            s_str = "".join(old[k][0] for k in idxs)
            w_str = "".join(new[j][0] for j in range(w0, w1))
            sm = difflib.SequenceMatcher(None, s_str, w_str, autojunk=False)
            sim_rates.append(sm.ratio())
            max_g = -1
            for tag, i1, i2, j1, j2 in sm.get_opcodes():
                if tag == "equal":
                    for k in range(i2 - i1):
                        g = w0 + j1 + k
                        times[idxs[i1 + k]] = (new[g][1], new[g][2])
                        matched[idxs[i1 + k]] = True
                        max_g = max(max_g, g)
                elif tag == "replace" and j2 > j1:
                    put_replace(idxs[i1:i2], w0 + j1, w0 + j2, i2 - i1)
                    max_g = max(max_g, w0 + j2 - 1)
            # unmatched inside this cue
            run_s = None
            for k in idxs:
                if times[k] is None:
                    if run_s is None:
                        run_s = k
                else:
                    if run_s is not None:
                        fill_unmatched(run_s, k)
                        run_s = None
            if run_s is not None:
                fill_unmatched(run_s, idxs[-1] + 1)
            if max_g >= 0:
                pos = max(pos, max_g + 1)
        sim_ratio = sum(sim_rates) / len(sim_rates) if sim_rates else 0.0
        print("local-window alignment: local_window=%.1fs, mean per-cue window ratio %.4f" % (args.local_window, sim_ratio))
    else:
        sm = difflib.SequenceMatcher(None, old_str, new_str, autojunk=False)
        print("global alignment: similarity %.4f" % sm.ratio())
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            n = i2 - i1
            if tag == "equal":
                for k in range(n):
                    times[i1 + k] = (new[j1 + k][1], new[j1 + k][2])
                    matched[i1 + k] = True
            elif tag == "replace" and j2 > j1:
                put_replace(list(range(i1, i2)), j1, j2, n)
        fill_unmatched(0, len(old))

    print("cues %d old chars %d para chars %d (timestamps %d used %d)" % (
        len(cues), len(old_str), len(new_str), n_ts, used))

    raw = []
    for ci in range(len(cues)):
        idx = by_cue[ci]
        if idx:
            raw.append((min(times[k][0] for k in idx), max(times[k][1] for k in idx)))
        else:
            raw.append((0.0, 0.2))

    starts = []
    for ci in range(len(cues)):
        s = raw[ci][0] - args.lead
        if ci == 0:
            s = args.first_start
        s = max(0.0, s)
        if starts and s < starts[-1] + 0.20:
            s = starts[-1] + 0.20
        starts.append(s)
    ends = []
    for ci in range(len(cues)):
        # hold the cue through the short pause until just before the next cue; NEVER overlap the next cue
        if ci + 1 < len(cues):
            e = min(starts[ci] + args.min_dur, starts[ci + 1] - args.gap)
            e = max(starts[ci] + 0.08, min(e, starts[ci + 1] - 0.01))
        else:
            e = min(total, max(starts[ci] + args.min_dur, raw[ci][1] + args.tail))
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
    comp_warn = []
    for ci, c in enumerate(cues):
        d = ends[ci] - starts[ci]
        txt = c["text"]
        n_cjk = sum(1 for ch in txt if "\u4e00" <= ch <= "\u9fff")
        n_l = sum(1 for ch in txt if ch.isascii() and ch.isalpha())
        nw = len([w for w in txt.replace("\n", " ").split() if any(ch.isalnum() for ch in w)])
        if n_cjk >= n_l and n_cjk > 0 and d / n_cjk < 0.12:
            comp_warn.append((ci + 1, "zh", round(d / n_cjk, 3)))
        elif n_l > n_cjk and nw > 0 and d / nw < 0.15:
            comp_warn.append((ci + 1, "en", round(d / nw, 3)))
    print("compressed-cue warning (zh <0.12s/char, en <0.15s/word; verify before burning):", comp_warn)
    with io.open(args.report, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["cue", "old_start", "old_end", "new_start", "new_end", "start_shift", "new_dur", "raw_start", "raw_end", "matched", "chars", "text"])
        for r in rows:
            w.writerow([r[0], "%.3f" % r[1], "%.3f" % r[2], "%.3f" % r[3], "%.3f" % r[4], "%+.3f" % r[5], "%.3f" % r[6], "%.3f" % r[7], "%.3f" % r[8], r[9], r[10], r[11]])
    print("wrote", args.out, args.report)


if __name__ == "__main__":
    main()
