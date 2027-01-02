# -*- coding: utf-8 -*-
"""Round-2 tightening driven by low-energy runs on the current cut audio.

Cuts every run of near-silence (RMS below --thr-db, at least --min-len long)
down to --pad seconds at each side, maps kept cut-time back to source through
the previous plan, quantizes to the frame grid, and writes an add-back CSV.
"""
import argparse
import array
import json
import wave


def merge(ivs):
    ivs = sorted((a, b) for a, b in ivs if b > a)
    out = []
    for a, b in ivs:
        if out and a <= out[-1][1] + 1e-6:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def low_energy_runs(wav_path, win, thr_db, min_len):
    w = wave.open(wav_path, "rb")
    sr = w.getframerate()
    ch = w.getnchannels()
    data = array.array("h")
    data.frombytes(w.readframes(w.getnframes()))
    w.close()
    frame_step = int(sr * win)
    step = frame_step * ch
    thr = (10 ** (thr_db / 20.0)) * 32768.0
    runs = []
    cur = None
    for i in range(0, len(data) - step + 1, step):
        chunk = data[i:i + step]
        rms = (sum(x * x for x in chunk) / len(chunk)) ** 0.5
        t = i / (sr * ch)
        if rms < thr:
            if cur is None:
                cur = [t, t + win]
            else:
                cur[1] = t + win
        else:
            if cur and cur[1] - cur[0] >= min_len:
                runs.append((cur[0], cur[1]))
            cur = None
    if cur and cur[1] - cur[0] >= min_len:
        runs.append((cur[0], cur[1]))
    return runs, len(data) / (sr * ch)


def subtract(base, holes):
    out = []
    for va, vb in base:
        cur = va
        for h0, h1 in holes:
            if h1 <= cur or h0 >= vb:
                continue
            if h0 > cur:
                out.append((cur, min(h0, vb)))
            cur = max(cur, h1)
        if cur < vb:
            out.append((cur, vb))
    return out


def noise_floor_percentiles(wav_path, win=0.05):
    w = wave.open(wav_path, "rb")
    sr = w.getframerate()
    ch = w.getnchannels()
    data = array.array("h")
    data.frombytes(w.readframes(w.getnframes()))
    w.close()
    step = int(sr * win) * ch
    dbs = []
    for i in range(0, len(data) - step + 1, step):
        seg = data[i:i + step]
        rms = (sum(x * x for x in seg) / len(seg)) ** 0.5
        import math
        dbs.append(20.0 * math.log10(rms / 32768.0 + 1e-12))
    dbs.sort()
    n = len(dbs)
    q = lambda p: dbs[min(n - 1, int(n * p))] if n else -60.0
    return q(0.1), q(0.2), q(0.3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--wav", required=True)
    ap.add_argument("--thr-db", type=float, default=-35.0)
    ap.add_argument("--min-len", type=float, default=0.30)
    ap.add_argument("--pad", type=float, default=0.12)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--gaps-out", default=None)
    a = ap.parse_args()

    plan = [(x, y) for x, y in json.load(open(a.plan, encoding="utf-8"))["intervals"]]
    old_total = sum(b - x for x, b in plan)
    cums, acc = [], 0.0
    for x, b in plan:
        cums.append(acc)
        acc += b - x

    runs, wav_total = low_energy_runs(a.wav, 0.05, a.thr_db, a.min_len)
    p10, p20, p30 = noise_floor_percentiles(a.wav, 0.05)
    print("noise floor 50ms RMS percentiles: p10=%.1f p20=%.1f p30=%.1f dB (choose --thr-db above noise floor, below speech)" % (p10, p20, p30))
    if a.thr_db < p20 - 0.5:
        print("WARNING: --thr-db=%.1f is at/below estimated room-noise floor (p20=%.1f dB) -> pauses sitting at room tone will NOT be cut! Raise --thr-db above floor (e.g. floor+2dB), with --pad 0.10~0.12." % (a.thr_db, p20))
    print("low-energy runs %d, total %.1fs" % (len(runs), sum(b - a2 for a2, b in runs)))
    print("wav total %.2fs, plan total %.2fs" % (wav_total, old_total))

    cuts = [(a2 + a.pad, b - a.pad) for a2, b in runs if b - a2 > 2 * a.pad]
    keep = subtract([(0.0, wav_total)], cuts)

    src = []
    for t0, t1 in keep:
        for i, (pa, pb) in enumerate(plan):
            ci0, ci1 = cums[i], cums[i] + (pb - pa)
            x0, x1 = max(t0, ci0), min(t1, ci1)
            if x1 - x0 <= 0.03:
                continue
            src.append((pa + (x0 - ci0), pa + (x1 - ci0)))

    q = []
    for x, y in src:
        x = round(x * a.fps) / a.fps
        y = round(y * a.fps) / a.fps
        if y > x:
            q.append([x, y])
    q.sort()
    out = []
    for x, y in q:
        if out and x - out[-1][1] <= 1e-4:
            out[-1][1] = max(out[-1][1], y)
        else:
            out.append([x, y])

    total = sum(y - x for x, y in out)
    json.dump({"intervals": [[round(x, 6), round(y, 6)] for x, y in out]},
              open(a.out, "w", encoding="utf-8"), indent=1)

    if a.gaps_out:
        rows = []
        removed = 0.0
        for t0, t1 in cuts:
            insert = t0 - removed
            for i, (pa, pb) in enumerate(plan):
                ci0, ci1 = cums[i], cums[i] + (pb - pa)
                x0, x1 = max(t0, ci0), min(t1, ci1)
                if x1 - x0 < 0.03:
                    continue
                rows.append((pa + (x0 - ci0), pa + (x1 - ci0), x1 - x0, insert))
            removed += t1 - t0
        with open(a.gaps_out, "w", encoding="utf-8-sig") as f:
            f.write("src_start,src_end,seconds,insert_at_out\n")
            for s0, s1, dur, at in rows:
                f.write("%.2f,%.2f,%.2f,%.2f\n" % (s0, s1, dur, at))
        print("gaps %d, removed %.1fs" % (len(rows), sum(r[2] for r in rows)))

    print("segments %d -> %d" % (len(plan), len(out)))
    print("old total %.3fs -> new %.3fs (removed %.1fs)"
          % (old_total, total, old_total - total))
    print("wrote", a.out)


if __name__ == "__main__":
    main()
