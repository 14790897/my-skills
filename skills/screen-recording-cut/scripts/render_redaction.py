# -*- coding: utf-8 -*-
"""Render the redacted source from plan/redact_plan.json (every box -> one opaque ffmpeg drawbox
active on its inclusive source-frame range). Redaction lives at the SOURCE stage: the cut/render
pipeline uses src_redacted.mp4 as its input, so every later output inherits it; never patch a
box on in the final burn pass.

usage: python scripts/render_redaction.py --src src_cfr.mp4 --out src_redacted.mp4 --plan plan/redact_plan.json
plan: {"fps":30,"size":[W,H],"color":"0x18181A",
       "boxes":[{"label":..,"tag":..,"f0":a,"f1":b,"rect":[x0,y0,x1,y1]}]}
rect = [x0,y0,x1,y1] inclusive pixel coords; frames are source (CFR) frame indices.
Opaque fill only (t=fill); semi-transparent boxes are NOT redaction.
"""
import argparse
import json
import os
import subprocess
import sys
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="src_cfr.mp4")
    ap.add_argument("--out", default="src_redacted.mp4")
    ap.add_argument("--plan", default="plan/redact_plan.json")
    ap.add_argument("--log", default="chk/redact_render.log")
    ap.add_argument("--filter-out", default="plan/redact_filter.txt")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--cq", default="16")
    ap.add_argument("--maxrate", default="30M")
    ap.add_argument("--cpu", action="store_true", help="libx264 instead of h264_nvenc")
    ap.add_argument("--color", default=None,
                    help="override plan color (opaque hex like 0xFFFFFF for white apps like Obsidian, 0x18181A for dark); always t=fill")
    a = ap.parse_args()
    plan = json.load(open(a.plan, encoding="utf-8"))
    color = a.color or plan.get("color", "0x18181A")
    fl = []
    for b in plan["boxes"]:
        x0, y0, x1, y1 = b["rect"]
        w, h = x1 - x0 + 1, y1 - y0 + 1
        fl.append("drawbox=x=%d:y=%d:w=%d:h=%d:color=%s:t=fill:enable='between(n\\,%d\\,%d)'" % (
            x0, y0, w, h, color, b["f0"], b["f1"]))
    if not fl:
        sys.exit("redact_plan has no boxes")
    vf = ",".join(fl) + ",format=yuv420p"
    if a.cpu:
        venc = ["-c:v", "libx264", "-preset", "medium", "-crf", "16"]
    else:
        venc = ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", a.cq, "-b:v", "0",
                "-maxrate", a.maxrate, "-bufsize", "60M"]
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning", "-stats",
           "-i", a.src, "-map", "0:v:0", "-map", "0:a:0?"]
    print("filter chain: %d drawbox ops, len=%d" % (len(fl), len(vf)))
    if a.filter_out:
        os.makedirs(os.path.dirname(os.path.abspath(a.filter_out)), exist_ok=True)
        open(a.filter_out, "w", encoding="utf-8").write(vf)
    # Long chains exceed Windows command-line limits and NVDEC select bugs -> always use filter_script file for safety
    fpath = a.filter_out or os.path.join(os.path.dirname(os.path.abspath(a.log or a.out)) or ".", "redact_filter.txt")
    if not os.path.isfile(fpath):
        os.makedirs(os.path.dirname(os.path.abspath(fpath)), exist_ok=True)
        open(fpath, "w", encoding="utf-8").write(vf)
    cmd += ["-filter_script:v", fpath] + venc + ["-bf", "0", "-r", str(a.fps),
                                                 "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", a.out]
    if a.log:
        os.makedirs(os.path.dirname(os.path.abspath(a.log)), exist_ok=True)
    t0 = time.time()
    with open(a.log, "w", encoding="utf-8", errors="replace") as lf:
        p = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT)
    print("ffmpeg rc=%s elapsed=%.1fs out=%s size=%s" % (
        p.returncode, time.time() - t0, a.out,
        os.path.getsize(a.out) if os.path.exists(a.out) else None))
    if p.returncode != 0:
        print(open(a.log, encoding="utf-8", errors="replace").read()[-3000:])
        sys.exit(1)


if __name__ == "__main__":
    main()
