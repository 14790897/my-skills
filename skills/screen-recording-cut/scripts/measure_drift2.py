# -*- coding: utf-8 -*-
"""Multi-source subtitle drift check.

Maps output times back through pieces.json to (source, source time), then
cross-correlates 3 s of rendered audio against 9 s of source audio.

  python measure_drift2.py --pieces plan_final2/pieces.json --render out.mp4 \
      --inputs a.mp4 b.mp4 ... [--points 120,300,...]
"""
import argparse, json, subprocess
import numpy as np

SR = 8000

ap = argparse.ArgumentParser()
ap.add_argument("--pieces", required=True)
ap.add_argument("--render", required=True)
ap.add_argument("--inputs", nargs="+", required=True)
ap.add_argument("--points", default="120,300,500,700,900,1100,1250,1330")
args = ap.parse_args()


def pcm(path, ss, dur):
    cmd = ["ffmpeg", "-v", "error", "-ss", "%.3f" % max(0.0, ss), "-t", "%.3f" % dur, "-i", path,
           "-map", "0:a:0", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout,
                         dtype=np.int16).astype(np.float32)


pieces = json.load(open(args.pieces, encoding="utf-8"))["pieces"]
starts = []
t = 0.0
for p in pieces:
    starts.append(t)
    t += p["end"] - p["start"]
total = t
print("planned total %.3f s, pieces %d" % (total, len(pieces)))

for T in [float(x) for x in args.points.split(",")]:
    idx = None
    for i, s in enumerate(starts):
        if s <= T < s + (pieces[i]["end"] - pieces[i]["start"]):
            idx = i
            break
    if idx is None:
        print("T=%.1f outside the program" % T)
        continue
    p = pieces[idx]
    local = T - starts[idx]
    seglen = p["end"] - p["start"]
    if local < 1.6 or local > seglen - 1.6:
        # shift to the middle of the piece
        T = starts[idx] + seglen / 2.0
        local = seglen / 2.0
    src_time = p["start"] + local
    src = args.inputs[p["src"]]

    ref = pcm(args.render, T, 3.0)
    span_a = max(0.0, src_time - 3.0)
    big = pcm(src, span_a, 9.0)
    if len(ref) < 4000 or len(big) < len(ref):
        print("T=%.1f insufficient samples" % T)
        continue
    corr = np.correlate(big, ref, mode="valid")
    lag = int(np.argmax(np.abs(corr)))
    expected = int(round((src_time - span_a) * SR))
    drift = (lag - expected) / SR
    print("out %7.1f  src %d %8.1f  drift %+.3f s   subcue_factor_needed %.6f"
          % (T, p["src"], src_time, drift, (T / (T - drift)) if abs(drift) < 2 else float("nan")))
