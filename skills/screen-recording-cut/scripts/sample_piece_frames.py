# -*- coding: utf-8 -*-
"""Contact sheet of frames sampled at the middle of every new-take piece."""
import argparse, json, os, subprocess
from PIL import Image, ImageDraw

ap = argparse.ArgumentParser()
ap.add_argument("--plan", required=True)
ap.add_argument("--inputs", nargs="+", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--cols", type=int, default=6)
ap.add_argument("--width", type=int, default=300)
ap.add_argument("--workers", type=int, default=4)
args = ap.parse_args()

plan = json.load(open(args.plan, encoding="utf-8"))
tmp = args.out + ".frames"
os.makedirs(tmp, exist_ok=True)

jobs = []
for item in plan["seq"]:
    if item["kind"] != "new":
        continue
    segs = json.load(open(item["segs"], encoding="utf-8"))["intervals"]
    for a, b in segs:
        jobs.append((item["src"], a, b))

print("pieces", len(jobs))


def grab(job):
    i, (src, a, b) = job
    t = (a + b) / 2.0
    p = os.path.join(tmp, "p%03d.jpg" % i)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "%.2f" % t, "-i", args.inputs[src],
                    "-frames:v", "1", "-vf", "scale=%d:-1" % args.width, p], check=True)
    return i, p, src, t


from concurrent.futures import ThreadPoolExecutor
res = [None] * len(jobs)
with ThreadPoolExecutor(max_workers=args.workers) as ex:
    for i, p, src, t in ex.map(grab, [(i, j) for i, j in enumerate(jobs)]):
        res[i] = (p, src, t)

ims = [(p, src, t) for p, src, t in res if os.path.exists(p)]
w, h = Image.open(ims[0][0]).size
cols = args.cols
for sheet_i in range(0, len(ims), 36):
    chunk = ims[sheet_i:sheet_i + 36]
    rows = (len(chunk) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w, rows * h), "black")
    d = ImageDraw.Draw(sheet)
    for k, (p, src, t) in enumerate(chunk):
        x, y = (k % cols) * w, (k // cols) * h
        sheet.paste(Image.open(p), (x, y))
        d.text((x + 5, y + 5), "s%d %d:%05.1f" % (src, int(t // 60), t % 60), fill="yellow")
    path = "%s_%02d.jpg" % (args.out, sheet_i // 36)
    sheet.save(path, quality=86)
    print("wrote", path, sheet.size)
