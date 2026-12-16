# -*- coding: utf-8 -*-
"""Rescale subtitle timings to match the rendered file.

trim+concat makes every interval a few milliseconds longer than planned, so a
subtitle track built on the plan runs progressively early. Scale by
rendered_duration / planned_duration.

  python retime.py --srt plan/edited.srt --segments plan/segments.json \
                   --rendered 1104.104 --out plan/edited_scaled.srt

Then rebuild the ASS and re-render.
"""
import argparse, io, json, re, sys


def ts_to_s(x):
    h, m, rest = x.strip().split(":")
    s, frac = re.split(r"[,.]", rest)
    return int(h) * 3600 + int(m) * 60 + int(s) + int(frac.ljust(3, "0")[:3]) / 1000.0


def s_to_ts(v):
    ms = int(round(v * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--srt", required=True)
    ap.add_argument("--segments", default=None, help="segments.json, to get planned duration")
    ap.add_argument("--rendered", type=float, required=True, help="ffprobe format.duration of the render")
    ap.add_argument("--factor", type=float, default=None, help="override instead of computing")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    if args.factor is not None:
        f = args.factor
    else:
        if not args.segments:
            sys.exit("need --segments or --factor")
        segs = json.load(open(args.segments, encoding="utf-8"))["intervals"]
        planned = sum(b - a for a, b in segs)
        f = args.rendered / planned
        print("planned %.3fs  rendered %.3fs  factor %.7f" % (planned, args.rendered, f))

    txt = io.open(args.srt, encoding="utf-8-sig").read().replace("\r\n", "\n")
    out, n = [], 0
    for block in re.split(r"\n\s*\n", txt.strip()):
        lines = block.split("\n")
        idx = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if idx is None:
            continue
        a, b = [x.strip() for x in lines[idx].split("-->")]
        lines[idx] = "%s --> %s" % (s_to_ts(ts_to_s(a) * f), s_to_ts(ts_to_s(b) * f))
        out.append("\n".join(lines))
        n += 1
    io.open(args.out, "w", encoding="utf-8").write("\n\n".join(out) + "\n")
    print("wrote", args.out, n, "cues")


if __name__ == "__main__":
    main()
