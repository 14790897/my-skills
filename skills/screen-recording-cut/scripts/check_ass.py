# -*- coding: utf-8 -*-
"""Compare SRT and ASS event times, catching the classic milliseconds-vs-
centiseconds bug.

  python check_ass.py --srt plan/edited.srt --ass plan/edited.ass

ASS timestamps are H:MM:SS.cc (centiseconds). A writer that copies SRT's
00:01:53,680 into 0:01:53.680 makes libass read 680 cs = 6.8 s, shifting every
cue by an amount that varies with its fraction. This checker exits non-zero
when counts or times differ beyond --tol.
"""
import argparse
import io
import re
import sys


def srt_s(t):
    h, m, rest = t.strip().split(":")
    s, frac = re.split(r"[,.]", rest)
    return int(h) * 3600 + int(m) * 60 + int(s) + int(frac.ljust(3, "0")[:3]) / 1000.0


def ass_s(t):
    h, m, rest = t.strip().split(":")
    s, cs = rest.split(".")
    return int(h) * 3600 + int(m) * 60 + int(s) + int(cs.ljust(2, "0")[:2]) / 100.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--srt", required=True)
    ap.add_argument("--ass", required=True)
    ap.add_argument("--tol", type=float, default=0.011)
    args = ap.parse_args()

    S = []
    for b in re.split(r"\n\s*\n", io.open(args.srt, encoding="utf-8-sig").read().strip()):
        m = re.search(r"(\d+:\d+:\d+[,.]\d+)\s*-->\s*(\d+:\d+:\d+[,.]\d+)", b)
        if m:
            S.append((srt_s(m.group(1)), srt_s(m.group(2))))
    A = []
    for line in io.open(args.ass, encoding="utf-8-sig"):
        if line.startswith("Dialogue:"):
            p = line.split(",", 3)
            A.append((ass_s(p[1]), ass_s(p[2])))

    print("srt %d events, ass %d events" % (len(S), len(A)))
    bad = 0
    diffs = []
    for i, ((sa, sb), (aa, ab)) in enumerate(zip(S, A), 1):
        diffs.append(aa - sa)
        if abs(sa - aa) > args.tol or abs(sb - ab) > args.tol:
            bad += 1
            if bad <= 20:
                print("MISMATCH %d  srt %.3f-%.3f  ass %.3f-%.3f" % (i, sa, sb, aa, ab))
    if len(S) != len(A):
        bad += 1
    if diffs:
        print("offset min %+.3fs max %+.3fs" % (min(diffs), max(diffs)))
        if max(diffs) - min(diffs) > 0.1 and max(diffs) > 0.1:
            print("HINT: variable offset usually means milliseconds were written as centiseconds")
    print("mismatches:", bad)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
