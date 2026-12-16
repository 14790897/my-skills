# -*- coding: utf-8 -*-
"""Measure how far the rendered audio has drifted from the cut plan.

Cross-correlates a short window of the rendered audio against the source around
the planned source position. A negative result means the render lags the plan,
i.e. burned subtitles built on the plan appear early.

  python measure_drift.py --src in.mp4 --render out.mp4 --segments plan/segments.json \
                          --points 200,400,800,1000

Requires numpy and ffmpeg on PATH.
"""
import argparse, json, subprocess, sys

import numpy as np

SR = 8000


def pcm(path, ss, dur):
    cmd = ["ffmpeg", "-v", "error", "-ss", "%.3f" % ss, "-t", "%.3f" % dur, "-i", path,
           "-map", "0:a:0", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--render", required=True)
    ap.add_argument("--segments", required=True)
    ap.add_argument("--points", default="200,400,600,800,1000")
    ap.add_argument("--window", type=float, default=3.0)
    args = ap.parse_args()

    segs = json.load(open(args.segments, encoding="utf-8"))["intervals"]
    offs, t0 = [], 0.0
    for a, b in segs:
        offs.append((a, b, t0))
        t0 += b - a

    def inv(o):
        for a, b, st in offs:
            if st <= o <= st + (b - a):
                return a + (o - st), o - st, b - a
        return None

    pts = []
    for T in [float(x) for x in args.points.split(",")]:
        hit = inv(T)
        if not hit:
            print("T=%.0f 不在任何片段内" % T)
            continue
        s, local, seglen = hit
        if local < 2.0 or local > seglen - 2.0:
            print("T=%.0f 太靠近片段边界，跳过" % T)
            continue
        ref = pcm(args.render, T, args.window)
        span = max(0.0, s - args.window)
        big = pcm(args.src, span, args.window * 3)
        if len(ref) < 1000 or len(big) < len(ref):
            print("T=%.0f 取样不足" % T)
            continue
        corr = np.correlate(big, ref, mode="valid")
        lag = int(np.argmax(np.abs(corr)))
        drift = (lag - int(round((s - span) * SR))) / SR
        pts.append((T, drift))
        print("T=%7.1f  源 %7.1f  漂移 %+.3f s" % (T, s, drift))

    if len(pts) >= 2:
        k = float(np.polyfit([t for t, _ in pts], [d for _, d in pts], 1)[0])
        print("\n线性拟合 drift ≈ %.6f * T   → 片尾(%.0fs) 漂移 %.2f s"
              % (k, pts[-1][0], k * pts[-1][0]))
        print("校正系数 f = 1 - k = %.7f（用 retime.py --factor）" % (1 - k))


if __name__ == "__main__":
    main()
