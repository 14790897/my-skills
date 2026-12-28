"""Parallel RapidOCR scan of a CFR video at fixed frame stride.

Saves one JSON per sampled frame: {"frame": i, "t": i/fps, "items": [{"text","score","box"}]}
box = 8 floats in FULL-RES frame coordinates (x1,y1,...,x4,y4).

Speed aids:
  * per-process ONNX thread cap (--threads) so N workers don't thrash 12 cores
  * static-screen dedupe: if the downscaled gray frame differs from the previous
    sample by less than --diff-thr (mean abs, 0..255), reuse the previous sample's
    OCR items (marked "reused": true) without running the OCR engine.
"""
import argparse, json, os, sys, time
import cv2, numpy as np
from multiprocessing import Process, Queue


def worker(src, out_dir, step, scale, f0, f1, fps, threads, diff_thr, q):
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from ocr_engine import make_engine, run as ocr_run
    eng, ename = make_engine(threads)
    cap = cv2.VideoCapture(src)
    cap.set(cv2.CAP_PROP_POS_FRAMES, f0)
    t0 = time.time()
    done = 0
    n_new = 0
    n_reused = 0
    f = f0
    prev_gray = None
    prev_items = None
    while f < f1:
        ok, frame = cap.read()
        if not ok:
            q.put(("warn", "worker %d: decode stop at f=%d" % (f0, f)))
            break
        if f % step == 0:
            out = os.path.join(out_dir, "s%05d.json" % f)
            if os.path.isfile(out):
                done += 1
                f += 1
                continue
            h, w = frame.shape[:2]
            g = cv2.cvtColor(cv2.resize(frame, (108, 240), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
            diff = None if prev_gray is None else float(np.mean(np.abs(g.astype(np.int16) - prev_gray.astype(np.int16))))
            if prev_items is not None and diff is not None and diff < diff_thr:
                items = prev_items
                n_reused += 1
                reused = True
            else:
                sw, sh = int(round(w * scale)), int(round(h * scale))
                small = cv2.resize(frame, (sw, sh), interpolation=cv2.INTER_AREA)
                items = [dict(it, box=[round(v / scale, 1) for v in it["box"]])
                         for it in ocr_run(eng, ename, small)]
                n_new += 1
                reused = False
            prev_gray = g
            prev_items = items
            tmp = out + ".tmp"
            json.dump({"frame": f, "t": round(f / fps, 3), "items": items, "reused": reused,
                       "diff": None if diff is None else round(diff, 3)},
                      open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
            os.replace(tmp, out)
            done += 1
            if done % 25 == 0:
                q.put(("prog", "w%d f=%d(%.1fs) done=%d new=%d reused=%d el=%.0fs" % (
                    f0, f, f / fps, done, n_new, n_reused, time.time() - t0)))
        f += 1
    cap.release()
    q.put(("done", "w%d finished f=%d..%d done=%d new=%d reused=%d eng=%s el=%.0fs" % (
        f0, f0, f1, done, n_new, n_reused, ename, time.time() - t0)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--step", type=int, default=6)
    ap.add_argument("--scale", type=float, default=0.75)
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--diff-thr", type=float, default=0.15)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--n-frames", type=int, required=True)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--end", type=int, default=-1)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    end = a.n_frames if a.end < 0 else min(a.end, a.n_frames)
    n = end - a.start
    nchunk = max(1, a.workers)
    per = -(-n // nchunk)
    per = -(-per // a.step) * a.step
    bounds = []
    for k in range(nchunk):
        f0 = a.start + k * per
        f1 = min(end, f0 + per)
        if f0 < end:
            bounds.append((f0, f1))
    print("chunks:", bounds, "threads/worker:", a.threads, "diff_thr:", a.diff_thr, flush=True)
    q = Queue()
    procs = [Process(target=worker, args=(a.src, a.out_dir, a.step, a.scale, f0, f1, a.fps,
                                          a.threads, a.diff_thr, q))
             for f0, f1 in bounds]
    for p in procs:
        p.start()
    alive = len(procs)
    t0 = time.time()
    while alive > 0:
        msg = q.get()
        kind, text = msg
        print("[%s %6.0fs] %s" % (kind, time.time() - t0, text), flush=True)
        if kind in ("done", "warn"):
            alive -= 1
    for p in procs:
        p.join()
    cnt = len([x for x in os.listdir(a.out_dir) if x.startswith("s") and x.endswith(".json")])
    print("ALL DONE samples=%d elapsed=%.0fs" % (cnt, time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
