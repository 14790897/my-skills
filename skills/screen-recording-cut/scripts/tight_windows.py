# -*- coding: utf-8 -*-
"""Turn keep-windows of an SRT into tight speech intervals.

Within each window, cues are merged when the gap between them is <= --maxgap,
and every interval gets --pad seconds on both sides. Cues that straddle a
window edge are reported instead of being silently truncated.

  python tight_windows.py --srt new/origin_a.srt --windows 0.41:45.12,74.32:145.56 \
      --out new/origin_a.segments.json
"""
import argparse, io, json, re


def parse_srt(path):
    txt = io.open(path, encoding="utf-8-sig", errors="replace").read().replace("\r\n", "\n")
    cues = []
    for b in re.split(r"\n\s*\n", txt.strip()):
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", b)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
        e = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        idx = next((i for i, l in enumerate(b.split("\n")) if "-->" in l), None)
        text = "".join(l for l in b.split("\n")[idx + 1:] if l.strip()) if idx is not None else ""
        cues.append((a, e, text))
    return cues


ap = argparse.ArgumentParser()
ap.add_argument("--srt", required=True)
ap.add_argument("--windows", required=True, help="a:b,c:d in source seconds")
ap.add_argument("--out", required=True)
ap.add_argument("--maxgap", type=float, default=0.40)
ap.add_argument("--pad", type=float, default=0.12)
args = ap.parse_args()

cues = parse_srt(args.srt)
wins = []
for w in args.windows.split(","):
    a, b = w.split(":")
    wins.append((float(a), float(b)))

intervals = []
for wa, wb in wins:
    sel = [c for c in cues if c[0] >= wa - 0.05 and c[1] <= wb + 0.05]
    partial = [c for c in cues if (c[0] < wa - 0.05 and c[1] > wa) or (c[0] < wb and c[1] > wb + 0.05)]
    for c in partial:
        print("  WARN straddles window %.2f:%.2f: [%.2f-%.2f] %s" % (wa, wb, c[0], c[1], c[2][:30]))
    if not sel:
        print("  EMPTY window %.2f:%.2f" % (wa, wb))
        continue
    cur = [sel[0][0], sel[0][1]]
    for a, b, t in sel[1:]:
        if a - cur[1] <= args.maxgap:
            cur[1] = b
        else:
            intervals.append(cur)
            cur = [a, b]
    intervals.append(cur)

out = [[max(0.0, round(a - args.pad, 3)), round(b + args.pad, 3)] for a, b in intervals]
json.dump({"intervals": out}, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
keep = sum(b - a for a, b in out)
span = sum(b - a for a, b in wins)
print("%s: %d intervals, kept %.2fs of %.2fs windows" % (args.srt, len(out), keep, span))
for a, b in out:
    print("   %8.2f - %8.2f  (%.2fs)" % (a, b, b - a))
