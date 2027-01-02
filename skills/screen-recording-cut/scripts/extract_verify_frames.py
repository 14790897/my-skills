# -*- coding: utf-8 -*-
"""Batch-extract exact frame indices to f_{n:06d}.jpg with ONE multi-threaded ffmpeg pass.

Why (2027-01-02 lesson):
  Running 6 workers each opening its own 4K cv2.VideoCapture with default multi-threaded ffmpeg decode
  spawns dozens of decode threads competing for CPU and slows OCR scans to ~2 fps. Extracting the needed
  sample frames in ONE sequential ffmpeg -threads 8 pass takes ~1 minute (measured: 2416 4K frames in 59s),
  then `ocr_dense.py --frames-dir ...` workers only do cv2.imread + OCR at full CPU speed.

Naming: files are named f_{n:06d}.jpg with n = EXACT source video frame index (0-based after default decode).
  We map sequential ffmpeg outputs back to requested ascending frame indices via 1:1 ordered rename and
  verify exact count equality before moving any file (fail loudly on mismatch; never rename partially).

ALL work is inside functions / main() (Windows multiprocessing spawn safe; module top level has zero side effects).
"""
import argparse
import json
import os
import shutil
import subprocess
import time
from pathlib import Path


def balanced(items):
    if len(items) == 1:
        return items[0]
    mid = len(items) // 2
    return "(" + balanced(items[:mid]) + "+" + balanced(items[mid:]) + ")"


def parse_frame_list(windows, frames_arg, fps_step, windows_step):
    ns = set()
    if windows:
        for part in windows.split(","):
            a, b = part.split(":")
            ns.update(range(int(a), int(b), max(1, windows_step)))
    if frames_arg:
        src = frames_arg
        if src.startswith("@"):
            txt = Path(src[1:]).read_text(encoding="utf-8")
            vals = [x.strip() for x in txt.replace(",", "\n").splitlines() if x.strip()]
        else:
            vals = [x.strip() for x in src.split(",") if x.strip()]
        for v in vals:
            ns.add(int(v))
    return sorted(n for n in ns if n >= 0)


def extract_frames(src, out_dir, ns, threads=8, q=2, fps=30.0):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    todo = [n for n in ns if not (out_dir / ("f_%06d.jpg" % n)).exists()]
    print("target frames=%d, already present=%d, to extract=%d" % (len(ns), len(ns) - len(todo), len(todo)), flush=True)
    if todo:
        tmp_dir = out_dir.parent / (out_dir.name + "_tmp_extract")
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            # chunk into small OR groups then balanced sum tree to keep parser shallow
            terms = ["eq(n\\,%d)" % n for n in todo]
            groups = []
            for i in range(0, len(terms), 20):
                groups.append("(" + "+".join(terms[i:i + 20]) + ")")
            expr = balanced(groups) if len(groups) > 1 else groups[0]
            fs = tmp_dir / "select_filter.txt"
            fs.write_text("select='%s'" % expr, encoding="utf-8")
            t0 = time.time()
            cmd = ["ffmpeg", "-y", "-v", "error", "-threads", str(threads), "-i", str(src),
                   "-filter_script:v", str(fs), "-vsync", "0", "-q:v", str(q), str(tmp_dir / "s_%06d.jpg")]
            p = subprocess.run(cmd, capture_output=True, text=True)
            if p.returncode != 0:
                raise SystemExit("ffmpeg extract failed rc=%s: %s" % (p.returncode, p.stderr[-1500:]))
            raws = sorted(tmp_dir.glob("s_*.jpg"), key=lambda fp: int(fp.stem.split("_")[1]))
            print("ffmpeg extracted %d jpg files (expected %d) in %.1fs" % (len(raws), len(todo), time.time() - t0), flush=True)
            if len(raws) != len(todo):
                raise SystemExit("FAIL: extracted frame count %d != expected %d (refusing partial rename)" % (len(raws), len(todo)))
            # rename only after full count verified: move all to temp final names then place into out_dir
            for src_fp, n in zip(raws, todo):
                dst = out_dir / ("f_%06d.jpg" % n)
                src_fp.replace(dst)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
    present = sum(1 for n in ns if (out_dir / ("f_%06d.jpg" % n)).exists())
    assert present == len(ns), "after extraction present=%d != target=%d" % (present, len(ns))
    manifest = {"src": str(src), "count": len(ns), "windows": "", "fps": fps}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print("EXTRACT_VERIFY_FRAMES_OK dir=%s frames=%d" % (out_dir, present), flush=True)


def main():
    ap = argparse.ArgumentParser(description="单趟 ffmpeg 批量抽取精确帧号到 f_{n:06d}.jpg（配 ocr_dense.py --frames-dir）")
    ap.add_argument("--src", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--windows", default="", help="帧区间 a:b,c:d（配 --step）")
    ap.add_argument("--step", type=int, default=15, help="--windows 抽样步长（默认 15 = 30fps 下 2fps）")
    ap.add_argument("--frames", default="", help="明确帧号逗号列表或 @文件路径")
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--q", type=int, default=2, help="JPEG 质量（qscale，2 接近无损）")
    ap.add_argument("--fps", type=float, default=30.0)
    a = ap.parse_args()
    ns = parse_frame_list(a.windows, a.frames, a.step, a.step)
    if not ns:
        raise SystemExit("empty frame list; pass --windows and/or --frames")
    extract_frames(a.src, a.out_dir, ns, threads=a.threads, q=a.q, fps=a.fps)


if __name__ == "__main__":
    main()
