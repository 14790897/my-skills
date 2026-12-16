# -*- coding: utf-8 -*-
"""Burn sample subtitles onto real source frames for a style preview.

Before re-rendering a long cut for a subtitle-style change, generate 2-4
preview stills: take the cue active at an output time, find the source frame it
maps to through segments.json, and burn that cue with the new ASS style onto
the frame. The result is a WYSIWYG look at font size, outline, and placement
without touching the full render.

  python preview_subs.py --ass plan/edited.ass --segments plan/segments.q.json \
         --src input.mp4 --out-dir preview --times 15,186,417,564

Without --times it picks the cue with the longest line plus cues spread across
the cut, which covers the longest sentence, two-line cues, and ordinary ones.
Output PNGs are scaled to --width (default 1600) for review.
"""
import argparse
import io
import json
import os
import subprocess
import tempfile


def parse_ass(path):
    txt = io.open(path, encoding="utf-8-sig").read()
    header = txt.split("[Events]")[0]
    events = []

    def secs(t):
        h, m, rest = t.strip().split(":")
        s, cs = rest.split(".")
        return int(h) * 3600 + int(m) * 60 + int(s) + int(cs) / 100.0

    for line in txt.splitlines():
        if line.startswith("Dialogue:"):
            p = line.split(",", 9)
            events.append({"a": secs(p[1]), "b": secs(p[2]), "text": p[9]})
    return header, events


def line_len(text):
    return max((len(x) for x in text.split("\\N")), default=0)


def pick_times(events):
    usable = [e for e in events if e["b"] - e["a"] >= 1.0] or events
    picks = []
    longest = max(usable, key=lambda e: line_len(e["text"]))
    picks.append((longest["a"] + longest["b"]) / 2.0)
    for frac in (0.15, 0.5, 0.85):
        e = usable[int(frac * (len(usable) - 1))]
        picks.append((e["a"] + e["b"]) / 2.0)
    out = []
    for t in picks:
        if all(abs(t - u) > 0.5 for u in out):
            out.append(t)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ass", required=True)
    ap.add_argument("--segments", required=True)
    ap.add_argument("--src", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--times", default="", help="output times in seconds, comma separated")
    args = ap.parse_args()

    header, events = parse_ass(args.ass)
    segs = []
    acc = 0.0
    for a, b in json.load(open(args.segments, encoding="utf-8"))["intervals"]:
        segs.append((a, b, acc))
        acc += b - a

    def to_src(t):
        for a, b, c in segs:
            if c <= t <= c + (b - a):
                return a + (t - c)
        raise SystemExit("time %.3f outside the cut" % t)

    picks = [float(x) for x in args.times.split(",")] if args.times else pick_times(events)

    os.makedirs(args.out_dir, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for i, t in enumerate(picks, 1):
            ev = next((e for e in events if e["a"] <= t <= e["b"]), None)
            if ev is None:
                raise SystemExit("no cue active at %.3f" % t)
            src_t = to_src(t)
            frame = os.path.join(tmp, "f%d.png" % i)
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "%.6f" % src_t,
                            "-i", args.src, "-frames:v", "1", frame], check=True)
            mini = os.path.join(tmp, "m%d.ass" % i)
            io.open(mini, "w", encoding="utf-8").write(
                header + "[Events]\nFormat: Layer, Start, End, Style, Name, "
                "MarginL, MarginR, MarginV, Effect, Text\n"
                "Dialogue: 0,0:00:00.00,0:00:10.00,CN,,0,0,0,,%s\n" % ev["text"])
            esc = mini.replace("\\", "/").replace(":", "\\:")
            out = os.path.join(args.out_dir, "preview_%d_%05.1fs.png" % (i, t))
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "30",
                            "-i", frame, "-vf", "ass='%s',scale=%d:-1" % (esc, args.width),
                            "-frames:v", "1", out], check=True)
            print("preview %d  out %.1fs  src %.1fs  cue %.2f-%.2f  %s" % (
                i, t, src_t, ev["a"], ev["b"], out))


if __name__ == "__main__":
    main()
