# -*- coding: utf-8 -*-
"""List the silences between subtitles and classify what happens on screen.

For every gap longer than --min, samples N frames and measures the mean frame
difference. A static gap is a still page; an active one usually holds the real
demonstration (hands, board, playback) that a tight cut would throw away.

  python gap_audit.py --srt lecture.srt --src in.mp4 --out gaps.csv

Requires pillow and numpy.
"""
import argparse, csv, io, os, re, subprocess, tempfile

import numpy as np
from PIL import Image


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
        cues.append({"start": a, "end": e, "text": text})
    return cues


def sample(src, t0, dur, n, tmp):
    os.makedirs(tmp, exist_ok=True)
    for f in os.listdir(tmp):
        os.remove(os.path.join(tmp, f))
    pattern = os.path.join(tmp, "f_%02d.jpg")
    cmd = ["ffmpeg", "-y", "-v", "error", "-ss", "%.3f" % t0, "-t", "%.3f" % dur, "-i", src,
           "-vf", "fps=%f,scale=320:-1" % (n / max(dur, 0.1)), "-frames:v", str(n), pattern]
    subprocess.run(cmd, check=True)
    return [os.path.join(tmp, "f_%02d.jpg" % i) for i in range(1, n + 1)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--srt", required=True)
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--min", type=float, default=3.0)
    ap.add_argument("--frames", type=int, default=5)
    args = ap.parse_args()

    cues = parse_srt(args.srt)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(len(cues) - 1):
            a, b = cues[i]["end"], cues[i + 1]["start"]
            dur = b - a
            if dur < args.min:
                continue
            files = sample(args.src, a, dur, args.frames, tmp)
            files = [f for f in files if os.path.exists(f)]
            if len(files) < 2:
                continue
            ims = [np.asarray(Image.open(f).convert("L"), dtype=np.float32) for f in files]
            diffs = [float(np.abs(x - y).mean()) for x, y in zip(ims, ims[1:])]
            dmax, dmean = max(diffs), sum(diffs) / len(diffs)
            if dmax < 2.0:
                cls = "static"
            elif dmax < 8.0:
                cls = "minor"
            elif dmean > 4.0:
                cls = "active"
            else:
                cls = "change"
            rows.append({"gap_s": round(dur, 1), "src_start": round(a, 1), "src_end": round(b, 1),
                         "dmax": round(dmax, 2), "dmean": round(dmean, 2), "cls": cls,
                         "before": cues[i]["text"][-30:], "after": cues[i + 1]["text"][:30]})
            print("%7.1fs  %-7s %5.1fs  dmax %5.2f  %s" % (a, cls, dur, dmax, cues[i]["text"][-20:]))

    rows.sort(key=lambda r: r["gap_s"], reverse=True)
    with io.open(args.out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["gap_s", "src_start", "src_end", "dmax", "dmean",
                                          "cls", "before", "after"])
        w.writeheader()
        w.writerows(rows)
    total = sum(r["gap_s"] for r in rows)
    print("\n%d gaps >= %.1fs, %.1fs total -> %s" % (len(rows), args.min, total, args.out))


if __name__ == "__main__":
    main()
