# -*- coding: utf-8 -*-
"""Check subtitle sync against Paraformer char times and 50ms RMS energy pauses.

Upgraded 2027-01-02 (lesson from Reagan subtitle-offset regression):
  - `para first char - cue start` is SELF-REFERENTIAL when cue.start came from `retime_para` on the SAME
    SequenceMatcher alignment (it is +lead by construction even when cue.start was placed on a middle char).
  - Old local para_chars had two bugs: operator precedence reading ts[j][0] before `j < len(ts)`, and returning
    a bare float instead of (s, e) in the fallback branch (crashed on funasr_transcribe.py list JSON).

This version:
  - reuses retime_para.PUNCT / load_para / para_chars (one source of truth);
  - keeps original printed summary lines and CSV columns for backward compatibility;
  - adds INDEPENDENT checks not sharing retime's anchor:
      1) --ctc-json: short-window Nano CTC tokens on the same audio -> align SRT to CTC stream directly via
         SequenceMatcher and measure `earliest matched CTC char time - cue start` per cue (independent of
         how retime computed cue.start); counts cues below --late-thresh and 20-cue blocks with median < 0;
      2) language-aware compressed-cue check (zh dur/char <0.10s, en dur/word <0.12s or dur/letter <0.03s).
  - without --gate: diagnostics only, exit 0 (backward compatible).
  - with --gate: exit 1 (SYNC_DIAG_GATE_FAIL) when independent thresholds fail; pass prints SYNC_DIAG_GATE_PASS.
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
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import retime_para as _rp  # noqa: E402

PUNCT = _rp.PUNCT


def parse_srt(path):
    txt = io.open(path, encoding="utf-8-sig").read().replace("\r\n", "\n")
    cues = []
    for block in re.split(r"\n\s*\n", txt.strip()):
        ls = block.split("\n")
        ti = next(i for i, l in enumerate(ls) if "-->" in l)
        m = re.search(r"(\d+):(\d+):(\d+),(\d+)\s*-->\s*(\d+):(\d+):(\d+),(\d+)", ls[ti])
        g = [int(x) for x in m.groups()]
        a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
        b = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        cues.append({"a": a, "b": b, "text": "\n".join(ls[ti + 1:]).strip("\n")})
    return cues


def para_chars(path):
    pcs, _, _ = _rp.para_chars(_rp.load_para(path))
    return pcs


def load_ctc_chars(path):
    raw = json.load(io.open(path, encoding="utf-8"))
    items = raw["tokens"] if isinstance(raw, dict) and "tokens" in raw else raw
    out = []
    for it in items:
        if isinstance(it, dict):
            tok = str(it.get("token", ""))
            sc = float(it.get("score", 1.0))
            s = float(it["s"])
            e = float(it.get("e", s + 0.06))
        else:
            tok = str(it[0])
            s, e = float(it[1]), float(it[2])
            sc = 1.0
        if sc < 0.2:
            continue
        st = tok.strip().lower()
        if not st:
            continue
        n = len(st)
        span = max(e - s, 0.05 * n)
        for m, ch in enumerate(st):
            out.append((ch, s + span * m / n, s + span * (m + 1) / n))
    out.sort(key=lambda x: x[1])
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


def stats_line(name, vals):
    v = sorted(x for x in vals if x == x)
    if not v:
        print(name, "no data")
        return
    q = lambda p: v[min(len(v) - 1, int(len(v) * p))]
    print("%s: n=%d median %+.3f mean %+.3f p10 %+.3f p25 %+.3f p75 %+.3f p90 %+.3f min %+.3f max %+.3f" % (
        name, len(v), statistics.median(v), statistics.mean(v), q(.1), q(.25), q(.75), q(.9), v[0], v[-1]))


def main():
    ap = argparse.ArgumentParser(description="字幕同步诊断（含独立 --ctc-json 核对与可选 --gate 硬门禁）")
    ap.add_argument("--srt", required=True)
    ap.add_argument("--para", required=True, help="Paraformer JSON（若字幕由它重定时，first-char-start 属自证参考）")
    ap.add_argument("--wav", required=True, help="成片音轨 16k 单声道 wav")
    ap.add_argument("--out", default="sync_diag_para.csv")
    ap.add_argument("--thr", type=float, default=-40.0)
    ap.add_argument("--pause-win", type=float, default=0.45)
    ap.add_argument("--ctc-json", default=None,
                    help="独立锚点：同一音频短窗 Nano CTC tokens JSON（非 retime 同源），强烈建议与 --gate 一起使用")
    ap.add_argument("--gate", action="store_true", help="硬门禁：独立偏晚超阈值 / 窗口中位为负 / 有压缩句则 exit 1")
    ap.add_argument("--late-thresh", type=float, default=-0.30, help="独立判据：字幕最早匹配字时间 − 条起点低于该秒数判偏晚")
    ap.add_argument("--max-late-cues", type=int, default=5, help="允许的最大独立偏晚条数（默认 5）")
    ap.add_argument("--max-neg-windows", type=int, default=0, help="允许的最大 20 条一组独立偏移中位 <0 的组数（默认 0）")
    ap.add_argument("--max-compressed", type=int, default=0, help="允许的最大压扁字幕条数（默认 0）")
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
    print("energy gaps >=0.08s at %gdB: %d" % (args.thr, len(gaps)))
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

    stats_line("para first char - cue start", [r[3] for r in rows])
    stats_line("para last char end - cue end", [r[4] for r in rows])
    stats_line("cue start - pause end (neg=early)", [r[5] for r in rows])
    stats_line("para first char - pause end", [r[6] for r in rows])
    stats_line("(cue start - pause end) minus (para first char - pause end)", [r[5] - r[6] for r in rows])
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
    print("note: 'para first char - cue start' is self-referential when cue.start came from retime_para on --para; "
          "use --ctc-json (short-window Nano CTC on same audio) for an independent late-subtitle gate.")

    comp = []
    for ci, c in enumerate(cues):
        dur = c["b"] - c["a"]
        txt = c["text"]
        n_cjk = sum(1 for ch in txt if "\u4e00" <= ch <= "\u9fff")
        n_l = sum(1 for ch in txt if ch.isascii() and ch.isalpha())
        words = len([w for w in txt.replace("\n", " ").split() if any(ch.isalnum() for ch in w)])
        if n_cjk >= n_l and n_cjk > 0:
            if dur / n_cjk < 0.10:
                comp.append((ci + 1, "zh", round(dur / n_cjk, 3), txt[:24]))
        elif words > 0 and (dur / words < 0.12 or dur / max(1, n_l) < 0.03):
            comp.append((ci + 1, "en", round(dur / max(1, words), 3), txt[:24]))

    late_ctc, neg_win, indep_medians = [], 0, []
    if args.ctc_json:
        cc = load_ctc_chars(args.ctc_json)
        cc_str = "".join(c[0] for c in cc)
        s_items = []
        for ci, c in enumerate(cues):
            for ch in c["text"]:
                if ch not in PUNCT:
                    s_items.append((ch.lower(), ci))
        s_str = "".join(x[0] for x in s_items)
        sm2 = difflib.SequenceMatcher(None, s_str, cc_str, autojunk=False)
        cmat = [[] for _ in cues]
        for tag, i1, i2, j1, j2 in sm2.get_opcodes():
            if tag == "equal":
                for k in range(i2 - i1):
                    cmat[s_items[i1 + k][1]].append(cc[j1 + k][1])
        offs_all = []
        for ci, st_list in enumerate(cmat):
            if st_list:
                off = min(st_list) - cues[ci]["a"]
                offs_all.append(off)
                if off < args.late_thresh:
                    late_ctc.append((ci + 1, round(off, 3), cues[ci]["text"].replace("\n", "/")[:26]))
            else:
                offs_all.append(float("nan"))
        for w0 in range(0, len(cues), 20):
            vals = [offs_all[i] for i in range(w0, min(w0 + 20, len(cues))) if offs_all[i] == offs_all[i]]
            if vals:
                m = statistics.median(vals)
                indep_medians.append(round(m, 3))
                if m < 0.0:
                    neg_win += 1
        print("INDEP CTC first-matched-char minus cue.start: median %+.3f, window medians = %s; late(<%.2fs) cues = %d; neg windows = %d"
              % (statistics.median(offs_all) if any(x == x for x in offs_all) else float("nan"),
                 indep_medians, args.late_thresh, len(late_ctc), neg_win))
        for x in late_ctc[:15]:
            print("  indep LATE cue:", x)

    print("COMPRESSED cues:", len(comp), comp[:10])
    fails = []
    if late_ctc and len(late_ctc) > args.max_late_cues:
        fails.append("late_ctc=%d > %d" % (len(late_ctc), args.max_late_cues))
    if neg_win > args.max_neg_windows:
        fails.append("neg_windows=%d > %d" % (neg_win, args.max_neg_windows))
    if len(comp) > args.max_compressed:
        fails.append("compressed=%d > %d" % (len(comp), args.max_compressed))
    summary = {"late_ctc": len(late_ctc), "neg_windows": neg_win, "compressed": len(comp), "fail_reasons": fails}
    print("SYNC_DIAG_SUMMARY " + json.dumps(summary, ensure_ascii=False))
    if args.gate:
        if fails:
            print("SYNC_DIAG_GATE_FAIL: " + "; ".join(fails))
            sys.exit(1)
        print("SYNC_DIAG_GATE_PASS")


if __name__ == "__main__":
    main()
