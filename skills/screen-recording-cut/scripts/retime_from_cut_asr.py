# -*- coding: utf-8 -*-
"""Retime a proofread SRT against ASR run on the CUT audio.

Text stays as proofread; every non-punct char is aligned to the cut-audio ASR
stream with difflib, then each cue's start/end comes from its chars' new times.
This is the fix for "subtitles do not match" after cut points changed:
do NOT scale the old subtitle timeline, re-ASR the final audio instead.
"""
import argparse
import csv
import difflib
import io
import json
import re
import statistics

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
        text = "\n".join(ls[ti + 1:]).strip("\n")
        cues.append({"a": a, "b": b, "text": text})
    return cues


def asr_chars(path):
    r = json.load(io.open(path, encoding="utf-8"))[0]
    text, ts = r["text"], r.get("timestamp") or []
    last = ts[-1] if ts else [0, 0]
    chars = []
    j = 0
    for c in text:
        if c in PUNCT:
            continue
        if j < len(ts):
            s, e = ts[j][0] / 1000.0, ts[j][1] / 1000.0
        else:
            s, e = last[0] / 1000.0, last[1] / 1000.0
        j += 1
        chars.append((c, s, e))
    return chars


def fmt(t):
    ms = max(0, int(round(t * 1000)))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--srt", required=True, help="proofread SRT (old timeline)")
    ap.add_argument("--asr", required=True, help="FunASR json on the final cut audio")
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", default=None, help="optional per-cue CSV report")
    ap.add_argument("--total", type=float, default=0.0,
                    help="final cut duration; 0 = infer from last ASR timestamp")
    ap.add_argument("--lead", type=float, default=0.06)
    ap.add_argument("--tail", type=float, default=0.14)
    ap.add_argument("--min-cue", type=float, default=0.8)
    a = ap.parse_args()

    cues = parse_srt(a.srt)
    new = asr_chars(a.asr)
    total = a.total if a.total > 0 else (new[-1][2] + 0.5 if new else 0.0)
    new_str = "".join(c for c, _, _ in new)

    old_chars = []
    for ci, cue in enumerate(cues):
        for ch in cue["text"]:
            if ch in PUNCT:
                continue
            old_chars.append((ch, ci))
    old_str = "".join(c for c, _ in old_chars)

    print("cues %d, old chars %d, asr chars %d" % (len(cues), len(old_str), len(new_str)))
    sm = difflib.SequenceMatcher(None, old_str, new_str, autojunk=False)
    print("similarity %.4f" % sm.ratio())

    times = [None] * len(old_chars)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                times[i1 + k] = (new[j1 + k][1], new[j1 + k][2])
        elif tag in ("replace", "delete"):
            if j2 > j1:
                span_s, span_e = new[j1][1], new[j2 - 1][2]
            else:
                prev_e = new[j1 - 1][2] if j1 > 0 else 0.0
                next_s = new[j1][1] if j1 < len(new) else prev_e
                span_s, span_e = prev_e, max(next_s, prev_e)
            n = i2 - i1
            for k in range(n):
                s = span_s + (span_e - span_s) * k / max(n, 1)
                e = span_s + (span_e - span_s) * (k + 1) / max(n, 1)
                times[i1 + k] = (s, e)

    missing = sum(1 for t in times if t is None)
    if missing:
        print("WARN chars without time:", missing)

    raw = []
    by_cue = [[] for _ in cues]
    for i, (ch, ci) in enumerate(old_chars):
        if times[i]:
            by_cue[ci].append(times[i])
    for ci, cue in enumerate(cues):
        ts = by_cue[ci]
        if not ts:
            raw.append((cue["a"], cue["b"]))
            continue
        raw.append((min(s for s, _ in ts), max(e for _, e in ts)))

    out = []
    prev_end = 0.0
    for ci, cue in enumerate(cues):
        s, e = raw[ci]
        s = max(0.0, s - a.lead)
        e = e + a.tail
        if s < prev_end + 0.02:
            s = prev_end + 0.02
        if e < s + a.min_cue:
            e = s + a.min_cue
        e = min(e, total)
        if e <= s:
            e = min(total, s + a.min_cue)
        out.append((s, e))
        prev_end = e

    shifts = [abs(out[i][0] - cues[i]["a"]) for i in range(len(cues))]
    durs_old = [c["b"] - c["a"] for c in cues]
    durs_new = [out[i][1] - out[i][0] for i in range(len(cues))]

    with io.open(a.out, "w", encoding="utf-8") as f:
        for i, ((s, e), cue) in enumerate(zip(out, cues), 1):
            f.write("%d\n%s --> %s\n%s\n\n" % (i, fmt(s), fmt(e), cue["text"]))

    if a.report:
        with io.open(a.report, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["cue", "old_start", "old_end", "new_start", "new_end",
                        "start_shift", "old_dur", "new_dur", "text"])
            for i, (cue, (s, e)) in enumerate(zip(cues, out), 1):
                w.writerow([i, "%.3f" % cue["a"], "%.3f" % cue["b"],
                            "%.3f" % s, "%.3f" % e, "%+.3f" % (s - cue["a"]),
                            "%.3f" % (cue["b"] - cue["a"]), "%.3f" % (e - s),
                            cue["text"].replace("\n", "/")])

    print("shift start: median %.3f, mean_abs %.3f, max_abs %.3f"
          % (statistics.median([o[0] - cues[i]["a"] for i, o in enumerate(out)]),
             statistics.mean(shifts), max(shifts)))
    print("duration: median old %.2f new %.2f; new min %.2f max %.2f"
          % (statistics.median(durs_old), statistics.median(durs_new),
             min(durs_new), max(durs_new)))
    print("cues with |shift| > 1s:", sum(1 for x in shifts if x > 1.0))
    print("wrote", a.out)


if __name__ == "__main__":
    main()
