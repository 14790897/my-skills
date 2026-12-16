# -*- coding: utf-8 -*-
"""Normalize phone footage to the project's 3840x2160 / 30fps CFR / yuv420p.

Landscape clips: upscale to fill 4K.
Portrait clips (after autorotate): fit to height 2160 on a blurred fill.

  python normalize_origin.py
"""
import os, subprocess, sys

SRC = os.path.expanduser("~/Downloads")
OUT = "new/origin"
JOBS = [
    ("VID_20261205_152254.mp4", "a.mp4", "land"),
    ("VID_20261205_152555.mp4", "b.mp4", "port"),
    ("VID_20261205_152648.mp4", "c.mp4", "land"),
]

for src, dst, mode in JOBS:
    out = os.path.join(OUT, dst)
    if os.path.exists(out) and os.path.getsize(out) > 10_000_000:
        print("skip", out)
        continue
    if mode == "land":
        vf = ("scale=3840:2160:force_original_aspect_ratio=increase,"
              "crop=3840:2160,setsar=1,fps=30")
    else:
        vf = ("split=2[bg][fg];"
              "[bg]scale=3840:2160:force_original_aspect_ratio=increase,"
              "crop=3840:2160,gblur=sigma=28[bgb];"
              "[fg]scale=-2:2160[fgs];"
              "[bgb][fgs]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-v", "warning", "-stats",
           "-i", os.path.join(SRC, src),
           "-filter_complex", vf,
           "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21",
           "-b:v", "0", "-maxrate", "25M", "-bufsize", "50M", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
           "-movflags", "+faststart", out]
    print("==>", src, "->", out, flush=True)
    subprocess.run(cmd, check=True)
    print("ok", out, os.path.getsize(out), flush=True)
print("NORMALIZE DONE")
