"""OCR specific frames of a video at full res; print and save items.
usage: python scripts/ocr_pick.py --src src_cfr.mp4 --frames 4372,4400 --out redact/pick/op.json [--crop x0,y0,x1,y1]
"""
import argparse, json, os, sys, time
import cv2
import numpy as np


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--frames", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--crop", default="", help="optional x0,y0,x1,y1 crop before OCR")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from ocr_engine import make_engine, run as ocr_run
    eng, ename = make_engine(a.threads)
    frames = [int(x) for x in a.frames.split(",")]
    cap = cv2.VideoCapture(a.src)
    res = {}
    crop = [int(v) for v in a.crop.split(",")] if a.crop else None
    for f in frames:
        cap.set(cv2.CAP_PROP_POS_FRAMES, f)
        ok, frame = cap.read()
        if not ok:
            print("frame", f, "decode fail")
            continue
        t0 = time.time()
        if crop:
            x0, y0, x1, y1 = crop
            img = frame[y0:y1, x0:x1]
        else:
            img = frame
        items = []
        for it in ocr_run(eng, ename, img):
            pts = list(it["box"])
            if crop:
                pts = [pts[i] + (crop[0] if i % 2 == 0 else crop[1]) for i in range(len(pts))]
            xs, ys = pts[0::2], pts[1::2]
            items.append({"text": it["text"], "score": round(float(it["score"]), 3),
                          "bbox": [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)]})
        res[f] = items
        print("== frame %d (%.3fs) %d items %.1fs" % (f, f / 30.0, len(items), time.time() - t0))
        for it in items:
            print("   %-40s %.2f %s" % (it["text"], it["score"], it["bbox"]))
    cap.release()
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    json.dump(res, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
