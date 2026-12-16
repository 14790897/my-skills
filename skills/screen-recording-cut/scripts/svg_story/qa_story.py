# -*- coding: utf-8 -*-
"""QA the story-driven character cut (v7): bar intact, subtitles untouched,
characters present across beats, audio identical to v5, full decode clean."""
import os, subprocess

import numpy as np

OUT = os.path.expanduser("~/Videos/Agent-Videos/weicheng6-cut/weicheng6_tight_4k_story_v7.mp4")
REF = os.path.expanduser("~/Videos/Agent-Videos/weicheng6-cut/weicheng6_tight_4k_v5.mp4")
TOTAL = 881.300
EDGES_PX = [0, 633, 1683, 2266, 3146, 3840]
STRIP = (0, 1302, 560, 2062)      # x0,y0,x1,y1
SUBS = (700, 1700, 3140, 2000)
BAR_TOP = 2062


def grab(path, t, crop):
    x, y, w, h = crop
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", "%.2f" % t, "-i", path,
         "-frames:v", "1", "-vf", "crop=%d:%d:%d:%d" % (w, h, x, y),
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3).astype(np.int16)


def gold_mask(a):
    return (a[:, :, 0] > 190) & (a[:, :, 1] > 140) & (a[:, :, 2] < 110)


def audio_md5(path):
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0",
                        "-f", "md5", "-"], capture_output=True, text=True)
    return p.stdout.strip()


def main():
    ok = True
    for t in (60.0, 300.0, 800.0):
        a = grab(OUT, t, (0, BAR_TOP, 3840, 6))
        row = a[3]
        xs = np.where(gold_mask(row[None, :, :])[0])[0]
        fill = int(xs.max()) + 1 if len(xs) else 0
        exp = round(3840.0 * t / TOTAL)
        flag = "OK" if abs(fill - exp) <= 20 else "BAD"
        ok = ok and flag == "OK"
        print("progress t=%6.1f %4d/%4d %s" % (t, fill, exp, flag))

    for x in EDGES_PX[1:-1]:
        row = grab(OUT, 300.0, (0, 2100, 3840, 2))[0]
        seg = int(row[x - 2:x + 3].max())
        left = int(row[x - 14:x - 6].mean())
        right = int(row[x + 7:x + 15].mean())
        flag = "OK" if seg > max(left, right) + 25 and seg > 110 else "BAD"
        ok = ok and flag == "OK"
        print("sep x=%4d val=%3d left=%3d right=%3d %s" % (x, seg, left, right, flag))

    for t, label in ((12.0, "letter"), (150.0, "su"), (230.0, "formal"),
                     (410.0, "rain-blame"), (500.0, "rain-wait"),
                     (560.0, "hangup"), (760.0, "bundle"),
                     (800.0, "engaged"), (850.0, "annoyed"), (878.0, "wave")):
        a = grab(OUT, t, STRIP)
        b = grab(REF, t, STRIP)
        d = np.abs(a - b).mean(axis=2)
        changed = int((d > 20).sum())
        flag = "OK" if changed > 20000 else "BAD"
        ok = ok and flag == "OK"
        print("chars t=%6.1f %-10s changed_px=%6d %s" % (t, label, changed, flag))

    for t in (10.5, 300.0, 730.0):
        a = grab(OUT, t, SUBS)
        b = grab(REF, t, SUBS)
        d = np.abs(a - b).mean(axis=2)
        mean = float(d.mean())
        p99 = float(np.percentile(d, 99))
        flag = "OK" if mean < 2.0 and p99 < 10 else "BAD"
        ok = ok and flag == "OK"
        print("subs t=%6.1f mean=%.3f p99=%.0f max=%d %s"
              % (t, mean, p99, int(d.max()), flag))

    a = grab(OUT, 300.0, (0, BAR_TOP, 3840, 96))
    b = grab(REF, 300.0, (0, BAR_TOP, 3840, 96))
    d = np.abs(a - b).mean()
    flag = "OK" if d < 2.0 else "BAD"
    ok = ok and flag == "OK"
    print("bar region mean=%.3f %s" % (d, flag))

    a1, a2 = audio_md5(OUT), audio_md5(REF)
    print("audio", a1, "==", a2, a1 == a2)
    ok = ok and a1 == a2

    p = subprocess.run(["ffmpeg", "-v", "error", "-i", OUT, "-f", "null", "-"],
                       capture_output=True, text=True)
    errs = [l for l in p.stderr.splitlines() if l.strip()]
    print("decode rc=%d stderr=%d" % (p.returncode, len(errs)))
    ok = ok and p.returncode == 0 and not errs

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
         "-show_entries", "stream=nb_read_frames,r_frame_rate", "-of", "csv=p=0", OUT],
        capture_output=True, text=True).stdout.strip()
    print("frames", probe)
    ok = ok and probe.split(",")[-1].strip() == "26439"

    print("verdict:", "PASS" if ok else "CHECK")


if __name__ == "__main__":
    main()
