"""Dense per-frame OCR over explicit frame windows (full-res scale 1.0).

Engine: ocr_engine.py (same dir) — default rapidocr 3.10.1 + PP-OCRv6 small ONNX when run with
the OCR venv python (e.g. 调研/venv_ocr/Scripts/python.exe); legacy rapidocr_onnxruntime (PP-OCRv4)
on plain system python. The done line prints eng=v6small|legacy — check it.

Windows via --windows "a:b,c:d,..." (frame indices, inclusive a, exclusive b).
Each window is split into <=150-frame tasks distributed to worker processes.
Output: out_dir/s%05d.json  {"frame","t","items":[{"text","score","box"}]}
(no static dedupe: every frame gets its own OCR result)
"""
import argparse, json, os, time
import cv2
import numpy as np
from multiprocessing import Process, Queue
from queue import Empty


def run_task(src, out_dir, scale, f0, f1, fps, threads, q):
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from ocr_engine import make_engine, run as ocr_run
    eng, ename = make_engine(threads)
    cap = cv2.VideoCapture(src)
    cap.set(cv2.CAP_PROP_POS_FRAMES, f0)
    t0 = time.time()
    n = 0
    f = f0
    while f < f1:
        ok, frame = cap.read()
        if not ok:
            q.put(("warn", "task %d: decode stop at %d" % (f0, f)))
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
            json.dump({"frame": f, "t": round(f / fps, 3), "items": items},
                      open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
            os.replace(tmp, out)
        n += 1
        f += 1
    cap.release()
    q.put(("done", "task %d..%d frames=%d eng=%s el=%.0fs" % (f0, f1, n, ename, time.time() - t0)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--windows", required=True)
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--chunk", type=int, default=150)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    tasks = []
    for part in a.windows.split(","):
        s, e = part.split(":")
        s, e = int(s), int(e)
        for f0 in range(s, e, a.chunk):
            tasks.append((f0, min(e, f0 + a.chunk)))
    print("tasks:", tasks, flush=True)
    q = Queue()
    todo = list(tasks)
    running = []
    t0 = time.time()
    total = sum(e - s for s, e in tasks)
    n_done = 0
    while n_done < len(tasks):
        while todo and len(running) < a.workers:
            f0, f1 = todo.pop(0)
            p = Process(target=run_task, args=(a.src, a.out_dir, a.scale, f0, f1, a.fps, a.threads, q))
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
