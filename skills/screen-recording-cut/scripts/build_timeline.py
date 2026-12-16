# -*- coding: utf-8 -*-
"""Assemble the whole program from an explicit sequence of base ranges and new takes.

plan.json:
{
 "seq": [
   {"kind":"new","src":3,"srt":"new/origin_a.srt","segs":"new/origin_a.seg.json"},
   {"kind":"base","start":0.0,"end":52.78},
   ...
 ]
}

Outputs pieces.json (for render_pieces.py), the program SRT, and a meta table.
"""
import argparse, bisect, io, json, os, re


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
        cues.append([a, e, text])
    return cues


def fmt_ts(v):
    ms = max(0, int(round(v * 1000)))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


ap = argparse.ArgumentParser()
ap.add_argument("--plan", required=True)
ap.add_argument("--segments", required=True)
ap.add_argument("--base-srt", required=True)
ap.add_argument("--out-pieces", required=True)
ap.add_argument("--out-srt", required=True)
ap.add_argument("--out-meta", required=True)
args = ap.parse_args()

plan = json.load(open(args.plan, encoding="utf-8"))
seg = json.load(open(args.segments, encoding="utf-8"))
intervals = seg["intervals"]
cum = [0.0]
for a, b in intervals:
    cum.append(cum[-1] + (b - a))
total = cum[-1]

base_cues = parse_srt(args.base_srt)

pieces = []          # render pieces
out_cues = []        # program subtitles
meta_rows = []
offset = 0.0
cache = {}


def base_range(t0, t1):
    """Split the base interval list across [t0,t1). Returns render pieces."""
    out = []
    cur = t0
    guard = 0
    while cur < t1 - 1e-6:
        guard += 1
        if guard > 100000:
            raise SystemExit("loop guard")
        idx = bisect.bisect_right(cum, cur + 1e-9) - 1
        idx = max(0, min(idx, len(intervals) - 1))
        while idx < len(intervals) - 1 and cur >= cum[idx + 1] - 1e-9:
            idx += 1
        src_start = intervals[idx][0] + (cur - cum[idx])
        stop = min(cum[idx + 1], t1)
        out.append({"src": 0, "start": round(src_start, 3),
                    "end": round(src_start + (stop - cur), 3), "_out": round(cur, 3)})
        cur = stop
    return out


for item in plan["seq"]:
    if item["kind"] == "base":
        t0, t1 = float(item["start"]), float(item["end"])
        ps = base_range(t0, t1)
        for p in ps:
            pieces.append({"src": 0, "start": p["start"], "end": p["end"]})
        # subtitles: cues starting inside [t0,t1)
        n = 0
        for a, b, t in base_cues:
            if t0 - 0.001 <= a < t1 - 0.001:
                out_cues.append([offset + (a - t0), offset + (b - t0), t])
                n += 1
        dur = t1 - t0
        meta_rows.append({"kind": "base", "from": t0, "to": t1, "dur": round(dur, 2),
                          "pieces": len(ps), "cues": n, "out": round(offset, 2)})
        offset += dur
    else:
        src = item["src"]
        srt = item["srt"]
        if srt not in cache:
            cache[srt] = parse_srt(srt)
        cues = cache[srt]
        segs = json.load(open(item["segs"], encoding="utf-8"))["intervals"]
        n = 0
        for a, b in segs:
            pieces.append({"src": src, "start": a, "end": b})
            for ca, cb, ct in cues:
                if ca < a - 0.35 or cb > b + 0.35:
                    continue
                out_cues.append([offset + (ca - a), offset + (cb - a), ct])
                n += 1
            offset += b - a
        meta_rows.append({"kind": "new", "src": src, "segs": len(segs),
                          "dur": round(sum(b - a for a, b in segs), 2),
                          "cues": n, "out": round(offset, 2)})

out_cues.sort(key=lambda c: c[0])
json.dump({"pieces": pieces}, open(args.out_pieces, "w", encoding="utf-8"), ensure_ascii=False, indent=0)

with io.open(args.out_srt, "w", encoding="utf-8") as f:
    for i, (a, b, t) in enumerate(out_cues, 1):
        f.write("%d\n%s --> %s\n%s\n\n" % (i, fmt_ts(a), fmt_ts(b), t))

meta = {"program_s": round(offset, 3), "base_total": round(total, 3),
        "pieces": len(pieces), "cues": len(out_cues), "blocks": meta_rows}
json.dump(meta, open(args.out_meta, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

print("%-6s %-42s %8s %6s %5s %8s" % ("kind", "range", "dur", "pieces", "cues", "at"))
for m in meta_rows:
    label = ("base %.2f-%.2f" % (m["from"], m["to"])) if m["kind"] == "base" else \
            ("src%d x%d" % (m["src"], m["segs"]))
    print("%-6s %-42s %8.2f %6d %5d %8.2f" % (m["kind"], label, m["dur"],
                                              m.get("pieces", m.get("segs", 0)), m["cues"], m["out"] - m["dur"]))
print("\nprogram %.2fs = %d:%05.2f   pieces %d   cues %d" %
      (offset, int(offset // 60), offset % 60, len(pieces), len(out_cues)))
