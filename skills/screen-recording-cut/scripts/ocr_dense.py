# -*- coding: utf-8 -*-
"""Dense per-frame OCR over explicit frame windows.

Two input modes:
  - Video mode (--src video.mp4): cv2.VideoCapture per worker. Decode threads limited to 1 per worker
    via OPENCV_FFMPEG_CAPTURE_OPTIONS so 5-6 workers do not spawn dozens of competing ffmpeg decode threads.
  - Pre-extracted frames mode (--frames-dir dir): reads f_{n:06d}.jpg (or f%06d.jpg / .png) from dir —
    pair with extract_verify_frames.py (one multi-threaded ffmpeg pass extracts thousands of frames in ~1 min,
    far faster than 6 concurrent 4K VideoCaptures thrashing CPU).

Engine: ocr_engine.py — pass --require-v6small to forbid legacy PP-OCRv4 fallback (sets OCR_ENGINE=v6small
and asserts ename == 'v6small' in every worker). Every JSON records "eng" for --expect-eng in verify_redaction.py.

Windows via --windows "a:b,c:d,..." (frame indices, inclusive a, exclusive b).
Output: out_dir/s%05d.json  {"frame","t","eng","items":[{"text","score","box"}]}
Module top level has NO side effects (Windows spawn safe); all work is inside run_task()/main().
"""
import os
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "threads;1")
import json
import time
from multiprocessing import Process, Queue
from queue import Empty

import cv2


def read_frame(src, frames_dir, f):
    if frames_dir:
        for name in ("f_%06d.jpg" % f, "f%06d.jpg" % f, "f_%06d.png" % f, "f%06d.png" % f):
            p = os.path.join(frames_dir, name)
            if os.path.isfile(p):
                im = cv2.imread(p, cv2.IMREAD_COLOR)
                if im is None:
                    raise RuntimeError("failed to imread %s" % p)
                return im
        raise RuntimeError("frame image not found in %s for frame %d" % (frames_dir, f))
    return None


def run_task(src, out_dir, scale, f0, f1, fps, threads, q, frames_dir="", require_v6=False):
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    if require_v6:
        os.environ["OCR_ENGINE"] = "v6small"
    from ocr_engine import make_engine, run as ocr_run
    eng, ename = make_engine(threads)
    if require_v6 and ename != "v6small":
        q.put(("warn", "engine mismatch: %s != v6small" % ename))
        sys.exit(3)
    cap = None if frames_dir else cv2.VideoCapture(src)
    if cap is not None:
        cap.set(cv2.CAP_PROP_POS_FRAMES, f0)
    t0 = time.time()
    n = 0
    f = f0
    while f < f1:
        if frames_dir:
            frame = read_frame(src, frames_dir, f)
            ok = frame is not None
        else:
            ok, frame = cap.read()
        if not ok:
            q.put(("warn", "task %d: read/decode stop at %d" % (f0, f)))
            break
        out = os.path.join(out_dir, "s%05d.json" % f)
        if not os.path.isfile(out):
            h, w = frame.shape[:2]
            if scale != 1.0:
                frame_in = cv2.resize(frame, (int(round(w * scale)), int(round(h * scale))), interpolation=cv2.INTER_AREA)
            else:
                frame_in = frame
            items = [dict(it, box=[round(v / scale, 1) for v in it["box"]])
                     for it in ocr_run(eng, ename, frame_in)]
            tmp = out + ".tmp"
            json.dump({"frame": f, "t": round(f / fps, 3), "eng": ename, "items": items},
                      open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
            os.replace(tmp, out)
        n += 1
        f += 1
    if cap is not None:
        cap.release()
    q.put(("done", "task %d..%d frames=%d eng=%s el=%.0fs" % (f0, f1, n, ename, time.time() - t0)))


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="", help="video path (not needed with --frames-dir)")
    ap.add_argument("--frames-dir", default="", help="pre-extracted frames dir with f_{n:06d}.jpg (faster than multi-VideoCapture 4K decode)")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--windows", required=True)
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--chunk", type=int, default=150)
    ap.add_argument("--require-v6small", action="store_true", help="forbid fallback to legacy PP-OCRv4 (assert eng=v6small)")
    a = ap.parse_args()
    if not a.frames_dir and not a.src:
        ap.error("give --src or --frames-dir")
    if a.require_v6small:
        os.environ["OCR_ENGINE"] = "v6small"
    os.makedirs(a.out_dir, exist_ok=True)
    tasks = []
    for part in a.windows.split(","):
        s, e = part.split(":")
        s, e = int(s), int(e)
        for f0 in range(s, e, a.chunk):
            tasks.append((f0, min(e, f0 + a.chunk)))
    print("tasks: %d windows chunks, mode=%s, require_v6small=%s" % (len(tasks), "frames_dir" if a.frames_dir else "video", a.require_v6small), flush=True)
    q = Queue()
    todo = list(tasks)
    running = []
    t0 = time.time()
    total = sum(e - s for s, e in tasks)
    n_done = 0
    while n_done < len(tasks):
        while todo and len(running) < a.workers:
            f0, f1 = todo.pop(0)
            p = Process(target=run_task, args=(a.src, a.out_dir, a.scale, f0, f1, a.fps, a.threads, q, a.frames_dir, a.require_v6small))
            p.start()
            running.append(p)
        try:
            kind, text = q.get(timeout=1.0)
        except Empty:
            running = [p for p in running if p.is_alive()]
            if not running and not todo:
                break
            continue
        print("[%s %5.0fs] %s" % (kind, time.time() - t0, text), flush=True)
        if kind == "done":
            n_done += 1
            running = [p for p in running if p.is_alive()]
    for p in running:
        p.join()
    cnt = len([x for x in os.listdir(a.out_dir) if x.startswith("s") and x.endswith(".json")])
    print("DENSE DONE frames=%d (expected %d) elapsed=%.0fs" % (cnt, total, time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
