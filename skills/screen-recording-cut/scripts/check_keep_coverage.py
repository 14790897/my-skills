# -*- coding: utf-8 -*-
"""Reverse keep-coverage gate: guards against what cut_asr_timeline_check.py cannot see.

cut_asr_timeline_check.py checks ASR -> SRT coverage (inserts); it does NOT fail when a character written in SRT
was cut OUT of the audio (`alen=0` deletions are not counted as missing).
This script checks on source frame slots:
  1) new segments must be a subset of old kept source slots (unless --allow-new-source): no dropped retake/NSFW returns;
  2) optional --tokens-json (short-window Nano CTC tokens on old cut timeline, or FunASR timestamp ms JSON):
     every speech token's core interval [s, e] maps via exact per-segment position to source slots and must keep
     >= --min-token-keep (default 0.85) of its source slots in new segments.
Exit 0 = PASS, exit 1 = FAIL.
"""
import argparse
import bisect
import io
import json
import sys

import numpy as np


def load_iv(path):
    d = json.load(open(path, encoding="utf-8"))
    return d["intervals"] if isinstance(d, dict) else d


def to_q(ivs, fps):
    q = []
    for a, b in ivs:
        fa, fb = int(round(a * fps)), int(round(b * fps))
        if fb > fa:
            if q and fa <= q[-1][1]:
                fa = max(fa, q[-1][1])
            if fb > fa:
                q.append((fa, fb))
    return q


def load_speech_tokens(path):
    d = json.load(io.open(path, encoding="utf-8"))
    out = []
    if isinstance(d, dict) and "tokens" in d:
        for t in d["tokens"]:
            tok = str(t.get("token", "")).strip()
            if not tok or float(t.get("score", 1.0)) < 0.2:
                continue
            out.append((t["s"], t["e"], tok))
    elif isinstance(d, dict) and "text" in d and "timestamp" in d:
        PUNCT = set("，。！？；：、（）“”‘’,.!?;:() \n\r\t")
        ts = d["timestamp"]
        k = 0
        for ch in d["text"]:
            if ch in PUNCT or ch.isspace():
                continue
            if k >= len(ts):
                break
            s, e = ts[k][0] / 1000.0, ts[k][1] / 1000.0
            out.append((s, e, ch))
            k += 1
    return out


def main():
    ap = argparse.ArgumentParser(description="反向保留门禁：新分段是否为旧分段源子集 + 语音 token 核心保留率")
    ap.add_argument("--old-segments", required=True)
    ap.add_argument("--new-segments", required=True)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--tokens-json", default=None)
    ap.add_argument("--min-token-keep", type=float, default=0.85)
    ap.add_argument("--max-lost-tokens", type=int, default=0)
    ap.add_argument("--allow-new-source", action="store_true")
    a = ap.parse_args()

    q_old = to_q(load_iv(a.old_segments), a.fps)
    q_new = to_q(load_iv(a.new_segments), a.fps)
    old_mask = np.zeros(101030, dtype=bool)
    for fa, fb in q_old:
        old_mask[fa:fb] = True
    new_mask = np.zeros(101030, dtype=bool)
    for fa, fb in q_new:
        new_mask[fa:fb] = True

    outside = int(np.sum(new_mask & ~old_mask))
    fails = []
    if outside and not a.allow_new_source:
        fails.append("outside_old_slots=%d" % outside)

    lost = []
    n_tok = 0
    if a.tokens_json:
        toks = load_speech_tokens(a.tokens_json)
        n_tok = len(toks)
        # per-segment exact piecewise lookup from old cut time t to continuous source slot
        m_off_s = []
        acc = 0.0
        for fa, fb in q_old:
            m_off_s.append(acc)
            acc += (fb - fa) / a.fps
        for s, e, tok in toks:
            sc, ec = s - 0.01, max(s + 0.02, e + 0.01)
            fa = int(bisect.bisect_right(m_off_s, sc) - 1)
            fb = int(bisect.bisect_right(m_off_s, ec) - 1)
            # compute exact source slot via segment interpolation
            fa_i = max(0, min(len(q_old) - 1, fa))
            fb_i = max(0, min(len(q_old) - 1, fb))
            fa_src = q_old[fa_i][0] + max(0.0, min((q_old[fa_i][1] - q_old[fa_i][0]) / a.fps, sc - m_off_s[fa_i])) * a.fps
            fb_src = q_old[fb_i][0] + max(0.0, min((q_old[fb_i][1] - q_old[fb_i][0]) / a.fps, ec - m_off_s[fb_i])) * a.fps
            lo, hi = int(np.floor(fa_src)), int(np.ceil(fb_src))
            sel = old_mask[lo:hi + 1]
            frac = float(np.sum(new_mask[lo:hi + 1] & sel) / np.sum(sel)) if np.any(sel) else 1.0
            if frac < a.min_token_keep:
                lost.append((round(s, 3), tok, round(frac, 3)))
        if len(lost) > a.max_lost_tokens:
            fails.append("lost_tokens=%d > %d" % (len(lost), a.max_lost_tokens))

    print("KEEP_COVERAGE_SUMMARY " + json.dumps({
        "outside_old_slots": outside, "checked_tokens": n_tok, "lost_tokens": len(lost),
        "lost_sample": lost[:15], "pass": not fails, "fail_reasons": fails}, ensure_ascii=False))
    if fails:
        print("KEEP_COVERAGE_FAIL: " + "; ".join(fails))
        return 1
    print("KEEP_COVERAGE_PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
