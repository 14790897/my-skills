#!/usr/bin/env python3
"""Extract one frame per compiled effect and build 2x3 contact sheets for QA.

IMPORTANT: -copyts is required. With -ss before -i and no -copyts, frame PTS
restart at 0, so no ASS event ever matches and the sheets come out empty.

Reads the manifest written by compile_effects.py (--manifest).

Usage:
  python qa_frames.py --video render/final_fx.mp4 --manifest effects_manifest.json \
      --out-dir kimi/effects/qa
"""
import argparse
import json
import os
import subprocess


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--width", type=int, default=960,
                    help="单帧宽度（2x3 拼板）")
    ap.add_argument("--per-sheet", type=int, default=6, choices=[2, 4, 6, 8],
                    help="每张接触表的帧数（2x1 / 2x2 / 2x3 / 2x4）")
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    manifest = json.load(open(args.manifest, encoding="utf-8"))

    frames = []
    for i, e in enumerate(manifest):
        t0, t1 = e["t"]
        t = t0 + min(0.9, max(0.3, (t1 - t0) * 0.35))
        frames.append((i, t, e))

    for i, t, e in frames:
        png = os.path.join(args.out_dir, f"fx_{i:03d}.png")
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-ss", f"{t:.3f}", "-copyts",
            "-i", args.video, "-frames:v", "1",
            "-vf", f"scale={args.width}:-1", png
        ], check=True)

    n = len(frames)
    per = args.per_sheet
    cols = 2 if per > 1 else 1
    rows = per // cols
    sheets = (n + per - 1) // per
    for s in range(sheets):
        out = os.path.join(args.out_dir, f"sheet_{s:02d}.png")
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-framerate", "1",
            "-start_number", str(s * per),
            "-i", os.path.join(args.out_dir, "fx_%03d.png"),
            "-vf", f"tile={cols}x{rows}:padding=8:margin=8",
            "-frames:v", "1", out
        ], check=True)

    with open(os.path.join(args.out_dir, "qa_times.csv"), "w", encoding="utf-8") as f:
        f.write("idx,time,type,id\n")
        for i, t, e in frames:
            f.write(f"{i},{t:.2f},{e.get('type')},{e.get('id')}\n")

    print(f"frames={n} sheets={sheets} -> {args.out_dir}")


if __name__ == "__main__":
    main()
