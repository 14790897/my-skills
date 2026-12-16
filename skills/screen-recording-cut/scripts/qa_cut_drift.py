# -*- coding: utf-8 -*-
"""Check A/V mapping of a cut: cross-correlate in-segment audio windows of the
finished file against the mapped source windows. Reports per-window lag and
the median/max absolute lag (one sample at 16 kHz = 0.0625 ms).
"""
import argparse
import json
import subprocess

import numpy as np


def pcm(path, ss, dur, sr):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", "%.4f" % ss, "-t", "%.4f" % dur,
         "-i", path, "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
        capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def rms_db(x):
    return 20.0 * np.log10(np.sqrt(np.mean(x.astype(np.float64) ** 2)) + 1e-12)


def lag_of(x, y, maxlag, sr):
    n = len(x) + len(y) + 1
    c = np.fft.irfft(np.fft.rfft(x, n).conj() * np.fft.rfft(y, n), n)
    norm = np.sqrt(np.sum(x.astype(np.float64) ** 2) *
                   np.sum(y.astype(np.float64) ** 2)) + 1e-12
    cand = [(c[k] / norm, -k) for k in range(0, maxlag + 1)]
    cand += [(c[k] / norm, n - k) for k in range(n - maxlag, n)]
    peak, lag = max(cand)
    return lag / sr, peak


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="finished cut mp4")
    ap.add_argument("--src", required=True, help="original source mp4")
    ap.add_argument("--segments", required=True, help="source-time segments.json")
    ap.add_argument("--windows", type=int, default=20)
    ap.add_argument("--win", type=float, default=1.2, help="window seconds")
    ap.add_argument("--maxlag", type=float, default=0.20)
    ap.add_argument("--sr", type=int, default=16000)
    a = ap.parse_args()

    segs = json.load(open(a.segments, encoding="utf-8"))["intervals"]
    cums, acc = [], 0.0
    for x, y in segs:
        cums.append(acc)
        acc += y - x

    cand = [(i, x, y) for i, (x, y) in enumerate(segs) if y - x >= a.win + 0.6]
    step = max(1, len(cand) // max(a.windows, 1))
    picked = cand[::step][:a.windows]

    rows = []
    for i, x, y in picked:
        off = min(0.5, (y - x - a.win) / 2.0)
        cut_t = cums[i] + off
        u = pcm(a.out, cut_t, a.win, a.sr)
        v = pcm(a.src, x + off, a.win, a.sr)
        if len(u) < a.win * a.sr * 0.9 or len(v) < a.win * a.sr * 0.9:
            continue
        if rms_db(u) < -50 or rms_db(v) < -50:
            continue
        lag, peak = lag_of(u, v, int(a.maxlag * a.sr), a.sr)
        rows.append((cut_t, x + off, lag * 1000.0, peak, rms_db(u), rms_db(v)))

    lags = [abs(r[2]) for r in rows]
    print("windows %d" % len(rows))
    for cut_t, src_t, lag, peak, du, dv in rows:
        print("cut %8.2f  src %8.2f  lag %+6.2f ms  peak %.4f  rms %.1f/%.1f dB"
              % (cut_t, src_t, lag, peak, du, dv))
    if rows:
        print("median |lag| %.2f ms, max |lag| %.2f ms, min peak %.3f"
              % (float(np.median(lags)), max(lags), min(r[3] for r in rows)))


if __name__ == "__main__":
    main()
