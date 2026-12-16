# -*- coding: utf-8 -*-
"""Per-piece loudness of a piece list, and the static gain that lands each piece
on the delivery target (-14 LUFS integrated, true peak <= -1 dBTP).

  python measure_piece_loudness.py --pieces pieces.json --inputs a.mp4 b.mp4 \
      --out piece_gains.json [--clamp 6]

Reads audio only (-vn), so it is fast even for 4K sources.
"""
import argparse, json, re, subprocess
from concurrent.futures import ThreadPoolExecutor

TARGET_I = -14.0
TARGET_TP = -1.0


def measure(job):
    idx, src, start, dur = job
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-ss", "%.3f" % max(0.0, start - 0.05),
           "-t", "%.3f" % (dur + 0.10), "-i", src, "-vn",
           "-af", "loudnorm=I=%.1f:TP=%.1f:LRA=11:print_format=json" % (TARGET_I, TARGET_TP),
           "-f", "null", "-"]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", p.stderr, re.S)
    if not m:
        return idx, None
    d = json.loads(m.group(0))
    return idx, (float(d["input_i"]), float(d["input_tp"]))


ap = argparse.ArgumentParser()
ap.add_argument("--pieces", required=True)
ap.add_argument("--inputs", nargs="+", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--clamp", type=float, default=6.0,
                help="max deviation from the per-source median gain, dB")
ap.add_argument("--workers", type=int, default=4)
args = ap.parse_args()

pieces = json.load(open(args.pieces, encoding="utf-8"))["pieces"]
jobs = []
for i, p in enumerate(pieces):
    jobs.append((i, args.inputs[p["src"]], p["start"], p["end"] - p["start"]))

res = [None] * len(jobs)
with ThreadPoolExecutor(max_workers=args.workers) as ex:
    for idx, val in ex.map(measure, jobs):
        res[idx] = val

rows = []
for i, p in enumerate(pieces):
    v = res[i]
    if v is None or v[0] < -70:
        rows.append({"i": i, "src": p["src"], "gain": 0.0, "i_lufs": None, "tp": None})
        continue
    ii, tp = v
    g = min(TARGET_I - ii, TARGET_TP - tp)
    rows.append({"i": i, "src": p["src"], "gain": round(g, 2), "i_lufs": round(ii, 2), "tp": round(tp, 2)})

# clamp each source's gains around its median
by_src = {}
for r in rows:
    if r["i_lufs"] is not None:
        by_src.setdefault(r["src"], []).append(r["gain"])
for s, gs in by_src.items():
    gs_sorted = sorted(gs)
    med = gs_sorted[len(gs_sorted) // 2]
    for r in rows:
        if r["src"] == s and r["i_lufs"] is not None:
            r["gain"] = round(max(med - args.clamp, min(med + args.clamp, r["gain"])), 2)
    print("src %d  n=%d  median %+0.2f dB  range %+0.2f..%+0.2f" % (s, len(gs), med, gs_sorted[0], gs_sorted[-1]))

gains = [r["gain"] for r in rows]
json.dump({"gains": gains, "rows": rows}, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("pieces", len(gains), "gain min/median/max %+0.2f / %+0.2f / %+0.2f" %
      (min(gains), sorted(gains)[len(gains) // 2], max(gains)))
print("wrote", args.out)
