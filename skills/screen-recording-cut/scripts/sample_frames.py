# -*- coding: utf-8 -*-
"""Extract stills at given source times, for reviewing what a passage actually shows.

  python sample_frames.py --src in.mp4 --out audit --times 1224,1237,1266 --width 960
  python sample_frames.py --src in.mp4 --out audit --times 100 200 300 --sheet sheet.jpg

--sheet builds a labelled contact sheet (3 columns by default) from the frames.
"""
import argparse, os, subprocess, sys


def grab(src, out, t, width):
    os.makedirs(out, exist_ok=True)
    p = os.path.join(out, "f_%05d.jpg" % int(round(t)))
    if not os.path.exists(p):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "%.3f" % t, "-i", src,
                        "-frames:v", "1", "-vf", "scale=%d:-1" % width, p], check=True)
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--times", nargs="+", required=True)
    ap.add_argument("--width", type=int, default=960)
    ap.add_argument("--sheet", default=None)
    ap.add_argument("--cols", type=int, default=3)
    args = ap.parse_args()

    times = []
    for chunk in args.times:
        times += [float(x) for x in chunk.split(",") if x]
    paths = [grab(args.src, args.out, t, args.width) for t in times]
    for t, p in zip(times, paths):
        print("%7.1f  %d:%02d  %s" % (t, t // 60, t % 60, p))

    if args.sheet:
        from PIL import Image, ImageDraw
        tile = args.width
        im0 = Image.open(paths[0])
        th = int(im0.height * tile / im0.width)
        rows = (len(paths) + args.cols - 1) // args.cols
        canvas = Image.new("RGB", (args.cols * tile, rows * (th + 34)), (24, 24, 24))
        dr = ImageDraw.Draw(canvas)
        for i, (p, t) in enumerate(zip(paths, times)):
            im = Image.open(p).convert("RGB").resize((tile, th))
            x, y = (i % args.cols) * tile, (i // args.cols) * (th + 34)
            canvas.paste(im, (x, y + 34))
            dr.text((x + 8, y + 9), "%d:%02d" % (t // 60, t % 60), fill=(255, 220, 80))
        canvas.save(args.sheet, quality=88)
        print("sheet", args.sheet, canvas.size)


if __name__ == "__main__":
    main()
