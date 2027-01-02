# -*- coding: utf-8 -*-
"""Map SRT cue times from an old cut timeline to a new cut timeline via exact integer-frame correspondence.

Why not hand-built np.interp knot lists: hand-building boundary knots easily skips equal-time segment boundaries
and linearly interpolates across removed gaps -> corrupt cue starts (we hit this in production).
Here the mapping is built from per-frame arrays:
  src_of_old_frame[old_m] = source slot sf
  new_frame_of_src[sf]     = new frame index m_new (or -1 if source slot removed)
  K = kept old frame indices (strictly increasing integers); new indices M = m_new_of_old[K] (strictly increasing integers)
  -> T_old = K/fps, T_new = M/fps are guaranteed strictly increasing -> np.interp exact on all kept frame boundaries.

Usage:
  python scripts/map_srt_through_plan.py --srt old.srt --old-segments old.json --new-segments new.json --out new.srt
"""
import argparse
import io
import json
import re
from pathlib import Path

import numpy as np

PUNCT = set("，。！？；：、（）“”‘’,.!?;:() \n\r\t")


def load_q(path, fps):
    d = json.load(open(path, encoding="utf-8"))
    if isinstance(d, dict) and "q_frames" in d:
        return [(int(a), int(b)) for a, b in d["q_frames"]]
    ivs = d["intervals"] if isinstance(d, dict) else d
    out = []
    for a, b in ivs:
        fa, fb = int(round(a * fps)), int(round(b * fps))
        if fb > fa:
            if out and fa <= out[-1][1]:
                fa = max(fa, out[-1][1])
            if fb > fa:
                out.append((fa, fb))
    return out


def build_time_map(q_old, q_new, fps):
    old_len = sum(b - a for a, b in q_old)
    new_len = sum(b - a for a, b in q_new)
    src_of_old = np.empty(old_len, dtype=np.int64)
    p = 0
    for fa, fb in q_old:
        n = fb - fa
        src_of_old[p:p + n] = np.arange(fa, fb)
        p += n
    new_frame_of_src = np.full(101030 if max(q[1] for q in q_old + q_new) < 101030 else max(q[1] for q in q_old + q_new) + 10,
                               -1, dtype=np.int64)
    p = 0
    for fa, fb in q_new:
        n = fb - fa
        new_frame_of_src[fa:fb] = np.arange(p, p + n)
        p += n
    m_new_of_old = new_frame_of_src[src_of_old]
    K = np.where(m_new_of_old >= 0)[0].astype(np.float64)
    M = m_new_of_old[K.astype(np.int64)].astype(np.float64)
    T_old = K / fps
    T_new = M / fps
    assert np.all(np.diff(T_old) > 0), "T_old not strictly increasing"
    assert np.all(np.diff(T_new) > 0), "new cut reorders source slots -> T_new not strictly increasing"
    return T_old, T_new, old_len / fps, new_len / fps


def fmt(t):
    ms = max(0, int(round(t * 1000)))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def parse_srt(path):
    txt = io.open(path, encoding="utf-8-sig").read().replace("\r\n", "\n")
    cues = []
    for block in re.split(r"\n\s*\n", txt.strip()):
        ls = [l for l in block.split("\n") if l.strip()]
        ti = next(i for i, l in enumerate(ls) if "-->" in l)
        m = re.search(r"(\d+):(\d+):(\d+),(\d+)\s*-->\s*(\d+):(\d+):(\d+),(\d+)", ls[ti])
        g = [int(x) for x in m.groups()]
        a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
        b = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        cues.append((a, b, "".join(ls[ti + 1:]).strip()))
    return cues


def main():
    ap = argparse.ArgumentParser(description="把旧时间轴字幕按源帧精确映射到新剪辑时间轴（只扣被删非口播间隙）")
    ap.add_argument("--srt", required=True)
    ap.add_argument("--old-segments", required=True)
    ap.add_argument("--new-segments", required=True)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--close-gap", type=float, default=0.04)
    ap.add_argument("--allow-superset", action="store_true", help="允许 new 含 old 之外的源槽位（默认禁止：防把已剪废稿加回）")
    a = ap.parse_args()

    q_old = load_q(a.old_segments, a.fps)
    q_new = load_q(a.new_segments, a.fps)
    old_slots = set()
    for fa, fb in q_old:
        old_slots.update(range(fa, fb))
    new_slots = set()
    for fa, fb in q_new:
        new_slots.update(range(fa, fb))
    outside = len(new_slots - old_slots)
    if outside and not a.allow_superset:
        raise SystemExit("FAIL: new segments contain %d source slots outside old kept set (would reintroduce dropped content)" % outside)

    T_old, T_new, old_total, new_total = build_time_map(q_old, q_new, a.fps)
    cues = parse_srt(a.srt)
    mapped = []
    for st, en, txt in cues:
        s = float(np.interp(st, T_old, T_new))
        if mapped and s < mapped[-1][0] + 0.20:
            s = mapped[-1][0] + 0.20
        mapped.append([s, 0.0, txt])
    for i in range(len(mapped) - 1):
        e = mapped[i + 1][0] - a.close_gap
        mapped[i][1] = max(mapped[i][0] + 0.08, min(e, mapped[i + 1][0] - 0.01))
    mapped[-1][1] = min(new_total, max(mapped[-1][0] + 0.12, float(np.interp(cues[-1][1], T_old, T_new))))

    with io.open(a.out, "w", encoding="utf-8") as f:
        for i, (s, e, txt) in enumerate(mapped, 1):
            f.write("%d\n%s --> %s\n%s\n\n" % (i, fmt(s), fmt(e), txt))
    print("mapped %d cues: old_total=%.3fs -> new_total=%.3fs, outside_old_slots=%d -> %s" % (
        len(mapped), old_total, new_total, outside, a.out))


if __name__ == "__main__":
    main()
