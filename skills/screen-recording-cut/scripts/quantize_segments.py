# -*- coding: utf-8 -*-
"""Quantize segment boundaries to a frame grid and merge collisions.

  python quantize_segments.py --segments plan/segments.json --fps 30 --out plan/segments.q.json

Use the quantized file for BOTH subtitle retiming and render_split.py, so the
cut points and the subtitle timeline refer to the same frames.
"""
import argparse
import json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--segments", required=True)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    segs = json.load(open(args.segments, encoding="utf-8"))["intervals"]
    q = []
    max_shift = 0.0
    for a, b in segs:
        qa = round(a * args.fps) / args.fps
        qb = round(b * args.fps) / args.fps
        max_shift = max(max_shift, abs(qa - a), abs(qb - b))
        if qb <= qa:
            qb = qa + 1.0 / args.fps
        if q and qa <= q[-1][1] + 1e-9:
            q[-1][1] = max(q[-1][1], qb)
        else:
            q.append([qa, qb])

    total_in = sum(b - a for a, b in segs)
    total_out = sum(b - a for a, b in q)
    json.dump({"intervals": q, "keep_seconds": round(total_out, 6),
               "segments": len(q), "fps": args.fps},
              open(args.out, "w", encoding="utf-8"), indent=1)
    print("in %d segs %.3fs -> out %d segs %.3fs; max shift %.1f ms" % (
        len(segs), total_in, len(q), total_out, max_shift * 1000))
    print("wrote", args.out)


if __name__ == "__main__":
    main()
