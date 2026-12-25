# -*- coding: utf-8 -*-
"""A/V sync toolkit for VFR phone / camera footage (2026-12-25, unboxing film).

Three subcommands:

  pts     Raw source timestamp health check: dev[k] = pts[k] - k/fps, interval
          histogram, cadence regime runs and anomalous gaps.  Phone recordings
          are VFR: a nominal 30 fps tag does NOT mean the PTS sit on the k/30
          grid.  Redmi K80 clip A drifted to -55 ms (30.000 -> 30.017 fps for
          104 s, interval 2998 ticks instead of 3000) while avg_frame_rate
          stayed 30.00 -- an index-identity CFR then lags the audio ~1.2 frames.
            python vfr_sync_check.py pts --raw raw.mp4

  frames  Verify the finished cut frame by frame against the raw sources: for
          sampled output frames, which raw frame (by packet PTS; zero-order
          hold, i.e. the frame active at the slot's wall-clock time, or the
          nearest one when raw jitter straddles the grid) does the cut show?
          MAD on 64x36 grey thumbnails; cut frame k at slot out0+k must show
          the raw frame 'nearest' to that slot time.  Per sample: OK (MAD
          minimum is the nearest frame), TIE (static / near-duplicate shot:
          nearest is within --tie grey levels of the minimum -- not an error),
          BAD (mismatch).  Exit 1 if any BAD.
            python vfr_sync_check.py frames --final out.mp4 \
                --raws A=rawA.mp4,B=rawB.mp4 --plan plan/cut_plan.json

  audio   Per-segment FFT cross-correlation of the cut audio against the raw
          audio mapped by the plan: shift in ms (+ = cut audio LATE) and r.
          1x segments: expect |shift| <= 1 ms.  Speed segments go through
          atempo; r is low and a few ms of shift is normal there.
            python vfr_sync_check.py audio --final out.mp4 \
                --raws A=rawA.mp4,B=rawB.mp4 --plan plan/cut_plan.json

Plan schema (render_edit.py cut_plan.json works as is):
  {"fps": 30, "segments": [{"id": "a_scissors", "src": "A", "f0": 120,
                            "f1": 315, "speed": 1.0}, ...]}
  f0/f1 are source frame indices on the fps grid; output frames per segment =
  round((f1 - f0) / speed).  Speed segments assume the renderer rule
  select='gt(floor(n*q/p),floor((n-1)*q/p))'+setpts=N/fps/TB (speed p/q);
  --no-speed-map uses slot = f0 + round(k * speed) instead.
  --raws must point at the ORIGINAL VFR recordings (not the CFR copies): raw
  frame times come from their packet PTS in the stream time_base.

Requires ffmpeg / ffprobe on PATH and numpy.  frames / audio exit 1 on FAIL.
"""
import argparse
import json
import subprocess
import sys
from collections import Counter
from fractions import Fraction

import numpy as np

THUMB_W, THUMB_H = 64, 36


# ---------------------------------------------------------------- probing ----
def probe_stream(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=codec_name,time_base,r_frame_rate,avg_frame_rate", "-of", "default=nw=1", path],
        capture_output=True, text=True, check=True).stdout
    kv = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    num, den = kv["time_base"].split("/")
    tb = float(num) / float(den)          # seconds per tick
    return tb, kv


def raw_pts(path):
    """Video packet PTS in stream ticks (int64 array), seconds per tick, stream info."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "packet=pts", "-of", "csv=p=0", path],
        capture_output=True, text=True, check=True).stdout
    pts = np.array([int(ln.split(",")[0]) for ln in out.splitlines()
                    if ln.strip() and not ln.startswith("N/A")], dtype=np.int64)
    tb, kv = probe_stream(path)
    return pts, tb, kv


def parse_raws(spec):
    out = {}
    for item in spec.split(","):
        item = item.strip()
        if not item:
            continue
        if "=" not in item:
            raise SystemExit("--raws wants LABEL=PATH pairs, got %r" % item)
        k, v = item.split("=", 1)
        out[k.strip()] = v.strip()
    return out


# ------------------------------------------------------------------- pts ----
def _rle(cls):
    runs, i, n = [], 0, len(cls)
    while i < n:
        j = i
        while j < n and cls[j] == cls[i]:
            j += 1
        runs.append((i, j - 1, cls[i]))
        i = j
    return runs


def cmd_pts(a):
    pts, tb, kv = raw_pts(a.raw)
    fps = a.fps
    step = (1.0 / fps) / tb                 # ticks per frame (3000 @ 90 kHz, 30 fps)
    n = len(pts)
    if n < 2:
        raise SystemExit("no video packets in " + a.raw)
    dev_ms = (pts - np.arange(n, dtype=np.float64) * step) * tb * 1000.0
    iv = np.diff(pts)
    span = (pts[-1] - pts[0]) * tb
    print("file        %s" % a.raw)
    print("stream      %s  time_base=%s  r_frame_rate=%s  avg_frame_rate=%s" % (
        kv.get("codec_name"), kv.get("time_base"), kv.get("r_frame_rate"), kv.get("avg_frame_rate")))
    print("video       %d frames, span %.3f s -> %.4f fps average; nominal step %.3f ticks = %.4f ms" % (
        n, span, (n - 1) / span if span > 0 else 0, step, step * tb * 1000.0))
    imin, imax = int(dev_ms.argmin()), int(dev_ms.argmax())
    print("dev(k)=pts-k/fps   min %+.2f ms @ k=%d (t=%.2f s)   max %+.2f ms @ k=%d (t=%.2f s)   first %+.2f   last %+.2f" % (
        dev_ms[imin], imin, pts[imin] * tb, dev_ms[imax], imax, pts[imax] * tb, dev_ms[0], dev_ms[-1]))
    big = np.where(np.abs(dev_ms) > a.thr_ms)[0]
    if len(big):
        print("frames with |dev| > %.1f ms: %d  (first k=%d t=%.2f s, last k=%d; max |dev| %.2f ms)" % (
            a.thr_ms, len(big), big[0], pts[big[0]] * tb, big[-1], np.abs(dev_ms).max()))
    else:
        print("frames with |dev| > %.1f ms: 0" % a.thr_ms)
    c = Counter(iv.tolist())
    print("intervals (ticks:count), top %d: %s" % (
        a.top, ", ".join("%d:%d" % kv_ for kv_ in c.most_common(a.top))))
    nom = int(round(step))
    print("intervals   == nominal(%d): %d (%.1f%%)   < nominal: %d   > nominal: %d   mean %.3f ticks (%.5f fps)" % (
        nom, int((iv == nom).sum()), 100.0 * (iv == nom).mean(), int((iv < nom).sum()),
        int((iv > nom).sum()), iv.mean(), 1.0 / (iv.mean() * tb)))
    anom = sorted([i for i in np.where((iv > a.gap_hi * step) | (iv < a.gap_lo * step))[0].tolist()])
    if anom:
        print("anomalous intervals (>%.2fx or <%.2fx nominal): %d" % (a.gap_hi, a.gap_lo, len(anom)))
        for i in anom[:a.max_anom]:
            print("  k=%d->%d  iv=%d ticks (%.1f ms = %.2f frames)  dev %+.2f -> %+.2f ms" % (
                i, i + 1, iv[i], iv[i] * tb * 1000.0, iv[i] / step, dev_ms[i], dev_ms[i + 1]))
        if len(anom) > a.max_anom:
            print("  ... %d more" % (len(anom) - a.max_anom))
    else:
        print("anomalous intervals (>%.2fx or <%.2fx nominal): 0" % (a.gap_hi, a.gap_lo))

    if n >= 40:
        w = 31
        med = np.median(np.lib.stride_tricks.sliding_window_view(iv, w), axis=1)
        cls = np.full(len(iv), ".", dtype="<U1")
        cls[w // 2:w // 2 + len(med)] = np.where(med == nom, "N", np.where(med < nom, "F", "S"))
        print("cadence regimes (rolling median of %d intervals; N = nominal %d ticks, F faster/interval shorter, S slower), runs >= %d frames:" % (w, nom, a.min_run))
        for i0, i1, cl in _rle(cls):
            if cl == "." or (i1 - i0 + 1) < a.min_run:
                continue
            # the class is a centred median: trim half a window at each end of long runs
            a0, a1 = (i0 + w // 2, i1 - w // 2) if (i1 - i0 + 1) > 4 * w else (i0, i1)
            seg = iv[a0:a1 + 1]
            print("  k %5d..%5d  %s  %4d frames  mean iv %8.2f ticks (%.3f ms = %.4f fps)  dev %+7.2f -> %+7.2f ms" % (
                a0, a1 + 1, cl, a1 - a0 + 1, seg.mean(), seg.mean() * tb * 1000.0,
                1.0 / (seg.mean() * tb), dev_ms[a0], dev_ms[a1 + 1]))

    if a.window > 0:
        print("per-%d-frame windows: k0  dev_start  dev_end  mean_iv  %%exact_nominal  min_ms  max_ms" % a.window)
        for s0 in range(0, n, a.window):
            s1 = min(n, s0 + a.window)
            seg = iv[s0:s1 - 1] if s0 < s1 - 1 else np.array([nom])
            print("  %6d  %+8.2f  %+8.2f  %8.2f  %5.1f%%  %+7.2f  %+7.2f" % (
                s0, dev_ms[s0], dev_ms[s1 - 1], seg.mean(), 100.0 * (seg == nom).mean(),
                dev_ms[s0:s1].min(), dev_ms[s0:s1].max()))

    mx = float(np.abs(dev_ms).max())
    half_ms = step * tb * 500.0                  # half a frame in ms (16.667 @ 30 fps)
    # index-identity test: at slot k, is the raw frame nearest to k/fps still frame k?
    t_grid = np.arange(n, dtype=np.float64) * step
    m_act = np.maximum(np.searchsorted(pts, np.floor(t_grid + 1e-6), side="right") - 1, 0)
    d_prev = t_grid - pts[m_act]
    has_next = (m_act + 1) < n
    d_next = pts[np.minimum(m_act + 1, n - 1)] - t_grid
    near = m_act + ((d_next < d_prev) & has_next).astype(np.int64)
    mism = np.where(near != np.arange(n))[0]
    if len(mism) == 0:
        print("index-identity test: 0 of %d slots would pick another raw frame (max |dev| %.2f ms <= half frame %.2f ms)" % (n, mx, half_ms))
        print("VERDICT: OK - PTS jitter stays inside half a frame (index-identity CFR happens to pick the same "
              "frames; -vf fps=%g is still the safe conversion)" % fps)
    else:
        print("index-identity test: %d of %d slots would show the WRONG raw frame (first k=%d t=%.2f s; max |dev| %.2f ms = %.2f frames)" % (
            len(mism), n, mism[0], pts[mism[0]] * tb, mx, mx / (2 * half_ms)))
        print("VERDICT: DRIFT - PTS leaves the half-frame band: CFR must be timestamp-resampled with -vf fps=%g; "
              "index-identity CFR misplaces frames by up to %.1f frames" % (fps, mx / (2 * half_ms)))
    return 0


# ---------------------------------------------------------------- frames ----
def grab_gray(video, ss):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", "%.6f" % max(0.0, ss), "-i", video, "-an",
         "-vf", "scale=%d:%d:flags=area,format=gray" % (THUMB_W, THUMB_H),
         "-frames:v", "1", "-f", "rawvideo", "pipe:1"],
        capture_output=True, check=True).stdout
    return np.frombuffer(raw[:THUMB_W * THUMB_H], np.uint8).astype(np.float32)


def slot_of_k(k, sp, speed_map=True):
    """Source slot shown by output frame k of a speed segment."""
    if sp == 1.0:
        return k
    if not speed_map:
        return int(round(k * sp))
    fr = Fraction(sp).limit_denominator(100)
    p, q = fr.numerator, fr.denominator
    # inverse of select: slot s is kept when floor(s*q/p) > floor((s-1)*q/p)
    return (k * p + q - 1) // q


def active_frame(pts, t_ticks):
    """Largest m with pts[m] <= t_ticks (ties on the grid resolve to the frame at t)."""
    r = round(t_ticks)
    tt = r + 0.5 if abs(t_ticks - r) < 1e-3 else t_ticks
    return int(np.searchsorted(pts, tt, side="right")) - 1


def cmd_frames(a):
    raws = parse_raws(a.raws)
    plan = json.load(open(a.plan, encoding="utf-8"))
    fps = float(plan.get("fps", a.fps))
    segs = plan["segments"]
    cache = {}
    o = 0
    nok = ntie = nbad = 0
    for s in segs:
        f0, f1 = int(s["f0"]), int(s["f1"])
        sp = float(s.get("speed", 1.0))
        N = int(round((f1 - f0) / sp))
        out0 = o
        o += N
        if a.segs and s["id"] not in a.segs:
            continue
        src = s["src"]
        if src not in raws:
            raise SystemExit("plan uses src %r but --raws has %s" % (src, sorted(raws)))
        if src not in cache:
            cache[src] = raw_pts(raws[src])
        pts, tb, _ = cache[src]
        raw = raws[src]
        fracs = [0.08, 0.5, 0.92] if a.samples == 3 else list(np.linspace(0.05, 0.95, a.samples))
        parts = []
        for frac in fracs:
            k = int(round(frac * (N - 1)))
            gf = grab_gray(a.final, (out0 + k - 0.5) / fps)
            slot = f0 + slot_of_k(k, sp, a.speed_map)
            t_ticks = slot / fps / tb
            m = active_frame(pts, t_ticks)
            cand = [d for d in (-1, 0, 1, 2) if 0 <= m + d < len(pts)]
            res = {d: float(np.abs(gf - grab_gray(raw, pts[m + d] * tb - a.eps_ms / 1000.0)).mean())
                   for d in cand}
            near = min(cand, key=lambda d: abs(pts[m + d] - t_ticks))
            bd = min(res, key=res.get)
            # static / near-duplicate frames make MAD flat: judge a tie within tol as OK
            tol = max(a.tie, a.tie_rel * res[bd])
            if bd == near:
                tag = "OK "
                nok += 1
            elif res[near] - res[bd] <= tol:
                tag = "TIE"
                ntie += 1
            else:
                tag = "BAD"
                nbad += 1
            parts.append("%s k=%4d slot=%6d t=%9.3f active=%6d near=%+d(%+5.2fms) best=%+d [%s]" % (
                tag, k, slot, t_ticks * tb, m, near,
                (pts[m + near] - t_ticks) * tb * 1000.0, bd,
                " ".join("%+d:%.1f" % (d, res[d]) for d in sorted(res))))
        print("%-12s spd %.2f: %s" % (s["id"], sp, " | ".join(parts)), flush=True)
    print("samples %d: OK %d, TIE(flat scene, within %.2f grey levels) %d, MISMATCH %d" % (
        nok + ntie + nbad, nok, a.tie, ntie, nbad))
    if nbad:
        print("VERDICT: FAIL - the cut does not show the raw frame active/nearest at the slot time "
              "(CFR not timestamp-resampled, or slot mapping off)")
        return 1
    print("VERDICT: PASS - every sampled frame shows the raw frame nearest to its wall-clock slot "
          "(TIE = static shot, MAD cannot separate neighbouring frames)")
    return 0


# ----------------------------------------------------------------- audio ----
def load_pcm(src, ss, t, af=None, sr=48000):
    cmd = ["ffmpeg", "-v", "error"]
    if ss is not None:
        cmd += ["-ss", "%.6f" % max(0.0, ss)]
    if t is not None:
        cmd += ["-t", "%.6f" % t]
    cmd += ["-i", src, "-vn", "-ac", "1"]
    if af:
        cmd += ["-af", af]
    cmd += ["-ar", str(sr), "-f", "f32le", "pipe:1"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw[:len(raw) // 4 * 4], np.float32).astype(np.float64)


def best_lag(a, b, maxlag):
    """delta maximizing sum_u a[u]*b[u+delta]  (a[u] ~ b[u+delta])."""
    L = len(a) + len(b) + 1
    nfft = 1 << int(np.ceil(np.log2(L)))
    A = np.fft.rfft(a - a.mean(), nfft)
    B = np.fft.rfft(b - b.mean(), nfft)
    cc = np.fft.irfft(A * np.conj(B), nfft)          # cc[d] = sum a[u] b[u-d]
    lags = np.arange(-maxlag, maxlag + 1)
    vals = np.array([cc[(-d) % nfft] for d in lags])
    i = int(np.argmax(vals))
    d = int(lags[i])
    if d >= 0:
        x = a[:len(a) - d]; y = b[d:d + len(x)]
    else:
        x = a[-d:]; y = b[:len(x)]
    den = np.sqrt((x * x).sum() * (y * y).sum())
    r = float((x * y).sum() / den) if den > 0 else 0.0
    return d, r


def atempo_chain(speed):
    parts, f = [], speed
    while f > 1.0001:
        step = min(f, 2.0)
        parts.append("atempo=%g" % step)
        f /= step
    return parts


def cmd_audio(a):
    raws = parse_raws(a.raws)
    plan = json.load(open(a.plan, encoding="utf-8"))
    fps = float(plan.get("fps", a.fps))
    sr = a.sr
    o = 0
    s1x = []
    for s in plan["segments"]:
        f0, f1 = int(s["f0"]), int(s["f1"])
        sp = float(s.get("speed", 1.0))
        N = int(round((f1 - f0) / sp))
        out0 = o / fps
        o += N
        if a.segs and s["id"] not in a.segs:
            continue
        raw = raws[s["src"]]
        T0, T1 = f0 / fps, f1 / fps
        m = a.margin
        af = ",".join(atempo_chain(sp)) if sp > 1.0001 else None
        ra = load_pcm(raw, T0 - m, (T1 - T0) + 2 * m, af, sr)
        A = load_pcm(a.final, out0 + m, N / fps - 2 * m, None, sr)
        lexp = int(round((m + m / sp) * sr))
        maxlag = lexp + int(0.3 * sr)
        if len(A) < int(0.5 * sr) or len(ra) < lexp + int(0.5 * sr):
            print("AUDIO %-12s spd %.1f  SKIP (audio window too short: A %d, raw %d)" % (s["id"], sp, len(A), len(ra)))
            continue
        d, r = best_lag(A, ra, maxlag)
        shift_ms = (d - lexp) / sr * 1000.0
        if sp == 1.0:
            s1x.append(abs(shift_ms))
        print("AUDIO %-12s spd %.1f  shift %+8.2f ms  r=%.3f  (lenA %d, lenRaw %d, d %d exp %d)" % (
            s["id"], sp, shift_ms, r, len(A), len(ra), d, lexp), flush=True)
    if s1x:
        print("1x segments: %d, |shift| median %.2f ms, max %.2f ms (tolerance %.1f ms)" % (
            len(s1x), float(np.median(s1x)), max(s1x), a.tol_ms))
    ok = (not s1x) or (max(s1x) <= a.tol_ms)
    print("VERDICT: %s (speed segments are atempo-stretched: low r, few ms of shift is normal)" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description="A/V sync toolkit for VFR sources: pts / frames / audio")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("pts", help="raw video PTS drift / cadence health check")
    p.add_argument("--raw", required=True)
    p.add_argument("--fps", type=float, default=30.0)
    p.add_argument("--thr-ms", type=float, default=5.0, help="|dev| threshold counted as drift (default 5 ms)")
    p.add_argument("--top", type=int, default=12)
    p.add_argument("--gap-hi", type=float, default=1.35, help="interval > this x nominal = long gap")
    p.add_argument("--gap-lo", type=float, default=0.70, help="interval < this x nominal = short frame")
    p.add_argument("--max-anom", type=int, default=12)
    p.add_argument("--min-run", type=int, default=20, help="shortest cadence regime run to print (frames)")
    p.add_argument("--window", type=int, default=0, help="also print a per-N-frame table")

    f = sub.add_parser("frames", help="cut frames vs raw frames by PTS (MAD)")
    f.add_argument("--final", required=True)
    f.add_argument("--raws", required=True, help="A=rawA.mp4,B=rawB.mp4")
    f.add_argument("--plan", required=True, help="cut_plan.json with segments{id,src,f0,f1,speed}")
    f.add_argument("--segs", default="", help="comma-separated ids to check (default all)")
    f.add_argument("--samples", type=int, default=3)
    f.add_argument("--fps", type=float, default=30.0, help="used when the plan has no fps")
    f.add_argument("--eps-ms", type=float, default=0.4, help="seek this much before pts[m] (default 0.4 ms)")
    f.add_argument("--tie", type=float, default=0.05,
                   help="MAD gap (grey levels) within which the nearest frame counts as tied (static shot)")
    f.add_argument("--tie-rel", type=float, default=0.01, help="relative MAD gap for the same tie test")
    f.add_argument("--no-speed-map", action="store_true")

    au = sub.add_parser("audio", help="cut audio vs raw audio per segment (FFT xcorr)")
    au.add_argument("--final", required=True)
    au.add_argument("--raws", required=True)
    au.add_argument("--plan", required=True)
    au.add_argument("--segs", default="")
    au.add_argument("--fps", type=float, default=30.0)
    au.add_argument("--margin", type=float, default=0.35, help="seconds of source context on each side")
    au.add_argument("--sr", type=int, default=48000)
    au.add_argument("--tol-ms", type=float, default=2.0, help="max |shift| for 1x segments (default 2 ms)")

    args = ap.parse_args()
    if hasattr(args, "segs") and isinstance(args.segs, str):
        args.segs = [x for x in args.segs.split(",") if x]
    if hasattr(args, "no_speed_map"):
        args.speed_map = not args.no_speed_map
    rc = {"pts": cmd_pts, "frames": cmd_frames, "audio": cmd_audio}[args.cmd](args)
    sys.exit(rc)


if __name__ == "__main__":
    main()
