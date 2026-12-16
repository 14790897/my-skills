# -*- coding: utf-8 -*-
"""Contact sheet of story beats: from v5 + overlay, or from the final v7."""
import os
import subprocess
import sys

BASE = os.path.expanduser("~/Videos/Agent-Videos/weicheng6-cut/weicheng6_tight_4k_v5.mp4")
FINAL = os.path.expanduser("~/Videos/Agent-Videos/weicheng6-cut/weicheng6_tight_4k_story_v7.mp4")
TIMES = [12, 70, 110, 150, 230, 370, 410, 500, 560, 730, 800, 878]
CROP = (0, 1180, 780, 2160)
TILE = (300, 377)


def frame(t, src, tag):
    p = "stills/%s_%03d.png" % (tag, t)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-ss", "%.2f" % t, "-i", src,
         "-frames:v", "1", p], check=True)
    return p


def main():
    os.makedirs("stills", exist_ok=True)
    final = len(sys.argv) > 1 and sys.argv[1] == "final"
    tiles = []
    for t in TIMES:
        canvas = Image.open(frame(t, FINAL if final else BASE, "final" if final else "beat")).convert("RGBA")
        if not final:
            ov = Image.open("overlay_story/f%05d.png" % round(t * 30)).convert("RGBA")
            canvas.alpha_composite(ov, (0, 1302))
        tile = canvas.crop(CROP).convert("RGB").resize(TILE, Image.LANCZOS)
        tiles.append(tile)
    cols = 4
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (TILE[0] * cols, TILE[1] * rows), "white")
    for i, tile in enumerate(tiles):
        sheet.paste(tile, ((i % cols) * TILE[0], (i // cols) * TILE[1]))
    out = "stills/story_sheet_%s.png" % ("final" if final else "real")
    sheet.save(out)
    print(out, sheet.size)


if __name__ == "__main__":
    from PIL import Image
    main()
