# -*- coding: utf-8 -*-
"""Per-piece loudness of a rendered program, for checking that every segment
lands on the delivery target.

  python qa_loudness.py --render out.mp4 --pieces pieces.json [--target -14]
"""
import argparse, json, re, subprocess
from concurrent.futures import ThreadPoolExecutor

ap = argparse.ArgumentParser()
ap.add_argument("--render", required=True)
ap.add_argument("--pieces", required=True)
ap.add_argument("--target", type=float, default=-14.0)
ap.add_argument("--workers", type=int, default=4)
args = ap.parse_args()

pieces = json.load(open(args.pieces, encoding="utf-8"))["pieces"]
bounds = []
t = 0.0
for p in pieces:
    d = p["end"] - p["start"]
    bounds.append((t, d, p["src"]))
    t += d


def measure(job):
    i, start, dur = job
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-ss", "%.3f" % start,
           "-t", "%.3f" % dur, "-i", args.render, "-vn",
           "-af", "loudnorm=I=%.1f:TP=-1:LRA=11:print_format=json" % args.target,
           "-f", "null", "-"]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", p.stderr, re.S)
    if not m:
        return i, None
    d = json.loads(m.group(0))
    return i, (float(d["input_i"]), float(d["input_tp"]))


jobs = [(i, b[0], b[1]) for i, b in enumerate(bounds) if b[1] >= 0.8]
res = [None] * len(bounds)
with ThreadPoolExecutor(max_workers=args.workers) as ex:
    for idx, val in ex.map(measure, jobs):
        res[idx] = val

vals = []
print("%5s %8s %7s %7s %6s %s" % ("i", "out_t", "dur", "I", "TP", "src"))
for i, (start, dur, src) in enumerate(bounds):
    v = res[i]
    if v is None:
        continue
    vals.append(v[0])
    flag = "  <<<" if abs(v[0] - args.target) > 3.0 else ""
    print("%5d %8.1f %7.2f %7.2f %6.2f %d%s" % (i, start, dur, v[0], v[1], src, flag))

vals.sort()
n = len(vals)
if n:
    print("\npieces measured %d   min %.2f  p10 %.2f  median %.2f  p90 %.2f  max %.2f"
          % (n, vals[0], vals[int(n * 0.1)], vals[n // 2], vals[int(n * 0.9)], vals[-1]))
    out = sum(1 for v in vals if abs(v - args.target) > 3.0)
    print("outside +-3 LU of %.0f: %d (%.1f%%)" % (args.target, out, 100.0 * out / n))
