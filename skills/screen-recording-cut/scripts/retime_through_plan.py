# -*- coding: utf-8 -*-
"""Map source-timeline SRT cues onto a cut timeline defined by segments.json.

  python retime_through_plan.py --srt lecture.patched.srt \
         --segments plan/segments.json --out plan/edited.srt

A cue that starts in a removed gap snaps to the next kept interval; a cue whose
end falls in a gap is clipped to the last kept point before the end; a cue
entirely inside a removed gap is dropped and reported. This is the per-cue
alternative to scaling every timestamp by rendered/planned duration, and it
does not lose cues that span a cut.

Use this with a frame-exact split render (render_split.py). For a trim+concat
render with measured drift, see retime.py.
"""
import argparse
import io
import json
import re
import sys


def parse_srt(path):
    txt = io.open(path, encoding="utf-8-sig", errors="replace").read().replace("\r\n", "\n")
    cues = []
    for block in re.split(r"\n\s*\n", txt.strip()):
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", block)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
        e = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        lines = block.split("\n")
        idx = next((i for i, line in enumerate(lines) if "-->" in line), None)
        text = "".join(line.strip() for line in lines[idx + 1:] if line.strip()) if idx is not None else ""
        if text:
            cues.append([a, e, text])
    return cues


def fmt(t):
    ms = max(0, int(round(t * 1000)))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--srt", required=True)
    ap.add_argument("--segments", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--min-display", type=float, default=0.85)
    args = ap.parse_args()

    segs = json.load(open(args.segments, encoding="utf-8"))["intervals"]
    cums, acc = [], 0.0
    for a, b in segs:
        cums.append(acc)
        acc += b - a
    total_out = acc

    def locate(t):
        for i, (a, b) in enumerate(segs):
            if a <= t <= b:
                return i
        return None

    cues = parse_srt(args.srt)
    out, dropped = [], []
    for a, b, text in cues:
        ia = locate(a)
        if ia is None:
            for j, (sa, _) in enumerate(segs):
                if sa > a:
                    ia, a = j, sa
                    break
            if ia is None:
                dropped.append((a, b, text))
                continue
        ib = locate(b)
        if ib is None:
            prev = None
            for j, (_, sb) in enumerate(segs):
                if sb <= b + 1e-6:
                    prev = j
                else:
                    break
            if prev is None or prev < ia:
                dropped.append((a, b, text))
                continue
            ib, b = prev, segs[prev][1]
        oa = cums[ia] + (a - segs[ia][0])
        ob = cums[ib] + (b - segs[ib][0])
        if ob - oa < args.min_display:
            ob = min(total_out, oa + args.min_display)
        out.append([oa, ob, text])

    out.sort()
    fixed = []
    for a, b, text in out:
        if fixed:
            a = max(a, fixed[-1][1] + 0.03)
        if b - a < 0.2:
            continue
        fixed.append([a, b, text])

    with io.open(args.out, "w", encoding="utf-8") as f:
        for i, (a, b, text) in enumerate(fixed, 1):
            f.write("%d\n%s --> %s\n%s\n\n" % (i, fmt(a), fmt(b), text))
    print("cues in %d  out %d  dropped %d  duration %.2fs" % (
        len(cues), len(fixed), len(dropped), total_out))
    for a, b, text in dropped[:20]:
        print("DROPPED %.2f-%.2f %s" % (a, b, text[:40]), file=sys.stderr)


if __name__ == "__main__":
    main()
