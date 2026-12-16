# -*- coding: utf-8 -*-
"""Frame-exactness check: compare rendered frames at cut midpoints with source
frames one frame before/at/after the mapped source time.

  python check_frames.py --src in.mp4 --render out.mp4 --segments plan/segments.q.json --points 4

PSNR is measured on a crop that excludes burned subtitles (default: top-right
half). Static lecture frames can tie at +/-1 frame; this is a check for gross
offsets, not a motion estimator. Requires pillow and numpy.
"""
import argparse
import json
import os
import subprocess
import tempfile

import numpy as np
from PIL import Image


def probe_size(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                          "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout.strip()
    w, h = [int(x) for x in out.split(",")[:2]]
    return w, h


def grab(path, t, out, crop):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "%.6f" % t, "-i", path,
                    "-frames:v", "1", "-vf", "crop=%s" % crop, out], check=True)
    return np.asarray(Image.open(out).convert("RGB"), dtype=np.float32)


def psnr(a, b):
    mse = np.mean((a - b) ** 2)
    return 10 * np.log10(255.0 ** 2 / max(mse, 1e-9))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--render", required=True)
    ap.add_argument("--segments", required=True)
    ap.add_argument("--points", type=int, default=4)
    ap.add_argument("--min-seg", type=float, default=8.0)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--crop", default=None, help="ffmpeg crop=w:h:x:y; default top-right half")
    args = ap.parse_args()

    segs = json.load(open(args.segments, encoding="utf-8"))["intervals"]
    cums, acc = [], 0.0
    for a, b in segs:
        cums.append(acc)
        acc += b - a

    w, h = probe_size(args.render)
    crop = args.crop or "%d:%d:%d:0" % (w // 2, h // 2, w // 2)
    cand = [(i, a, b) for i, (a, b) in enumerate(segs) if b - a >= args.min_seg]
    if not cand:
        raise SystemExit("no segment >= %.1fs" % args.min_seg)
    n = min(args.points, len(cand))
    picks = [cand[int(k * (len(cand) - 1) / max(n - 1, 1))] for k in range(n)]

    with tempfile.TemporaryDirectory() as tmp:
        for i, a, b in picks:
            t = cums[i] + (b - a) / 2.0
            st = a + (b - a) / 2.0
            o = grab(args.render, t, os.path.join(tmp, "o.png"), crop)
            vals = []
            for d in (-1, 0, 1):
                s = grab(args.src, st + d / args.fps, os.path.join(tmp, "s.png"), crop)
                vals.append((d, psnr(o, s)))
            vals.sort(key=lambda x: -x[1])
            print("seg %3d cut %8.2f src %8.2f  best %+d frame  psnr %s" % (
                i, t, st, vals[0][0], " ".join("%+d:%.1f" % v for v in vals)))


if __name__ == "__main__":
    main()
