# -*- coding: utf-8 -*-
"""Remove keyboard-typing / non-subtitle noise stretches by subtitle-driven span retention (§4.2.x).

Why (2027-01-02 user lesson):
  Keyboard strikes peak at -8..-15 dB (louder than speech) and FunASR's internal fsmn-vad classifies ~97% of
  duration as speech -> pure 50ms RMS tightening and VAD segments cannot remove typing.
  Even worse: Paraformer hallucinates fake words ("十十十十十", "嗯", "是") on mechanical keyboard bursts, so
  NEVER re-check removed intervals with Paraformer and restore them when it "recognizes characters".

Rule implemented here (user's rule: "没有字幕对应字的地方剪掉，不要加进去"):
  1) CTC tokens on current cut audio (from --ctc-json short-window Nano tokens, or --run-ctc to run Fun-ASR-Nano
     short-window CTC here). Only non-space tokens with score >= --ctc-score-min count as speech anchors.
  2) Assign each token to the nearest subtitle cue span on current audio; split into sub-clusters when token start
     spacing exceeds --split-gap (default 0.70s) so mid-sentence pauses/typing inside a cue are cut too.
  3) Inter-cue boundary = midpoint of (cue i last token peak, cue i+1 first token peak), monotonic -> sub-clusters
     of adjacent cues NEVER overlap and cue durations can never be compressed.
  4) Keep each sub-cluster's spoken span; merge intervals separated by <= --gap-keep (default 0.24s), cut larger gaps
     down to --gap-keep of quiet pause. Restrict source slots strictly to the old --segments subset; auto-restore any
     sub-cluster core with <85% retention (intersected with old slots). Optional --tighten runs official tighten_energy.py.

ALL side effects live inside functions called from main() under `if __name__ == "__main__":` (Windows spawn safe).
"""
import argparse
import array
import bisect
import json
import math
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))


def load_q(path, fps):
    d = json.load(open(path, encoding="utf-8"))
    ivs = d["intervals"] if isinstance(d, dict) else d
    q = []
    for a, b in ivs:
        fa, fb = int(round(a * fps)), int(round(b * fps))
        if fb > fa:
            if q and fa <= q[-1][1]:
                fa = max(fa, q[-1][1])
            if fb > fa:
                q.append((fa, fb))
    return q


def write_ivs_json(path, q, fps):
    ivs = [[round(fa / fps, 8), round(fb / fps, 8)] for fa, fb in q]
    json.dump({"intervals": ivs, "q_frames": [list(x) for x in q],
               "keep_seconds": round(sum(b - a for a, b in q) / fps, 6),
               "total_frames": sum(b - a for a, b in q), "segments": len(q), "fps": fps},
              open(path, "w", encoding="utf-8"), indent=1)


def parse_srt(path):
    import re
    raw = open(path, encoding="utf-8-sig").read().replace("\r\n", "\n")
    cues = []
    for b in re.split(r"\n\s*\n", raw.strip()):
        ls = [l for l in b.split("\n") if l.strip()]
        ti = next(i for i, l in enumerate(ls) if "-->" in l)
        m = re.search(r"(\d+):(\d+):(\d+),(\d+)\s*-->\s*(\d+):(\d+):(\d+),(\d+)", b)
        g = [int(x) for x in m.groups()]
        a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
        e = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        cues.append((a, e, "".join(ls[ti + 1:]).strip()))
    return cues


def write_srt(cues, path):
    from map_srt_through_plan import fmt
    with open(path, "w", encoding="utf-8") as f:
        for i, (s, e, txt) in enumerate(cues, 1):
            f.write("%d\n%s --> %s\n%s\n\n" % (i, fmt(s), fmt(e), txt))


def run_short_window_nano_ctc(wav_path, out_json, model_id="FunAudioLLM/Fun-ASR-Nano-2512", win_s=20.0, step_s=16.0, device="cuda:0"):
    """Run Fun-ASR-Nano on fixed overlapping windows and take raw ctc_timestamps (no fsmn-vad loaded here)."""
    from funasr import AutoModel
    w = wave.open(wav_path, "rb")
    sr = w.getframerate()
    data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    w.close()
    total_s = len(data) / sr
    m = AutoModel(model=model_id, device=device, disable_update=True, disable_pbar=True)
    tmpd = Path(tempfile.mkdtemp(prefix="nonspeech_ctc_"))
    try:
        margin = (win_s - step_s) / 2.0
        starts = []
        s = 0.0
        while s < total_s:
            starts.append(s)
            if s + win_s >= total_s:
                break
            s += step_s
        tokens = []
        for wi, ws in enumerate(starts):
            we = min(total_s, ws + win_s)
            own0 = 0.0 if wi == 0 else ws + margin
            own1 = total_s if wi == len(starts) - 1 else we - margin
            p = tmpd / "cur.wav"
            with wave.open(str(p), "wb") as wf:
                wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
                wf.writeframes(data[int(round(ws * sr)):int(round(we * sr))].tobytes())
            r = m.generate(input=str(p))[0]
            for t in r.get("ctc_timestamps") or []:
                ts_s, ts_e = ws + float(t["start_time"]), ws + float(t["end_time"])
                cen = 0.5 * (ts_s + ts_e)
                if own0 - 1e-6 <= cen < own1 + 1e-6:
                    tokens.append({"token": str(t.get("token", "")), "s": round(ts_s, 4), "e": round(ts_e, 4),
                                   "score": round(float(t.get("score", 1.0)), 4)})
            if (wi + 1) % 10 == 0 or wi + 1 == len(starts):
                print("  short-window Nano CTC %d/%d tokens=%d" % (wi + 1, len(starts), len(tokens)), flush=True)
        tokens.sort(key=lambda x: x["s"])
        out = {"tokens": tokens}
        json.dump(out, open(out_json, "w", encoding="utf-8"), ensure_ascii=False)
        return out
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)


def load_ctc_anchors(ctc_json, score_min):
    d = json.load(open(ctc_json, encoding="utf-8"))
    items = d["tokens"] if isinstance(d, dict) and "tokens" in d else d
    out = []
    for t in items:
        tok = str(t["token"]).strip()
        if tok and float(t.get("score", 1.0)) >= score_min:
            s = float(t["s"])
            out.append((s, float(t.get("e", s + 0.04)), tok))
    out.sort()
    return out


def build_rms(wav_path):
    w = wave.open(wav_path, "rb")
    sr = w.getframerate()
    ch = w.getnchannels()
    a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    w.close()
    if ch > 1:
        a = a.reshape(-1, ch)[:, 0]
    win, hop = int(sr * 0.02), int(sr * 0.01)
    n = (len(a) - win) // hop + 1
    idx = np.arange(n)[:, None] * hop + np.arange(win)[None, :]
    db = 20.0 * np.log10(np.sqrt(np.mean(a[idx] ** 2, axis=1) + 1e-6) / 32768.0)
    ts = np.arange(n) * (hop / sr)
    return a, sr, ts, db


def acoustic_onset(ts, db_s, lo_s, hi_s, fallback):
    m = (ts >= lo_s) & (ts <= hi_s)
    if not np.any(m):
        return fallback
    t_m, d_m = ts[m], db_s[m]
    i = 0
    while i < len(t_m):
        if d_m[i] > -31.0:
            j = i
            while j < len(t_m) and d_m[j] > -31.0:
                j += 1
            if (j - i) * 0.01 >= 0.03:
                return max(0.0, float(t_m[i]) - 0.015)
            i = j
        else:
            i += 1
    return fallback


def acoustic_offset(ts, db_s, lo_s, hi_s, fallback):
    m = (ts >= lo_s) & (ts <= hi_s)
    if not np.any(m):
        return fallback
    t_m, d_m = ts[m], db_s[m]
    i = 0
    while i < len(t_m):
        if d_m[i] < -32.0:
            j = i
            while j < len(t_m) and d_m[j] < -32.0:
                j += 1
            if (j - i) * 0.01 >= 0.04:
                return float(t_m[i]) + 0.01
            i = j
        else:
            i += 1
    return fallback


def residual_pauses(mono16, sr):
    out = {}
    win = int(sr * 0.05)
    nw = len(mono16) // win
    db = 20.0 * np.log10(np.sqrt(np.mean(mono16[:nw * win].reshape(nw, win) ** 2, axis=1)) / 32768.0 + 1e-6)
    for thr in (-35.0, -32.0):
        lens = []
        i = 0
        while i < nw:
            if db[i] < thr:
                j = i
                while j < nw and db[j] < thr:
                    j += 1
                lens.append(round((j - i) * 0.05, 2))
                i = j
            else:
                i += 1
        ge03 = [L for L in lens if L >= 0.3]
        out[str(int(thr))] = {"n_ge030": len(ge03), "n_ge040": sum(1 for L in ge03 if L >= 0.4),
                              "max_s": round(max(lens), 2) if lens else 0.0}
    return out


def main():
    ap = argparse.ArgumentParser(description="按字幕句/子簇跨度保留切掉打字声与非口播间隔（禁 Paraformer 假字补回）")
    ap.add_argument("--wav", required=True, help="当前剪辑音轨 16k 单声道 PCM wav（时间轴 = 当前剪辑）")
    ap.add_argument("--srt", required=True, help="当前剪辑对应字幕 SRT")
    ap.add_argument("--segments", required=True, help="当前剪辑源时间分段 JSON（含 intervals 秒）")
    ap.add_argument("--ctc-json", default=None, help="已有短窗 Nano CTC tokens JSON（token/s/e/score 秒）")
    ap.add_argument("--run-ctc", action="store_true", help="没有 --ctc-json 时调用 Fun-ASR-Nano 短窗跑 CTC（不单独加载 VAD）")
    ap.add_argument("--ctc-out", default=None, help="短窗 CTC 结果保存路径（默认同目录旁 <segments>.ctc.json）")
    ap.add_argument("--ctc-score-min", type=float, default=0.2)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--split-gap", type=float, default=0.70, help="句内相邻 CTC token 起点间隔超过该秒数则切子簇（打字/长停顿）")
    ap.add_argument("--gap-keep", type=float, default=0.24, help="子簇间隔不超过该秒数保留；超过者切到仅留该秒数停顿")
    ap.add_argument("--tighten", action="store_true", help="切完后再对拼接音轨跑官方 tighten_energy.py 均匀残余安静停顿")
    ap.add_argument("--thr-db", type=float, default=-32.0, help="--tighten 的能量阈值（必须高于本片实测底噪）")
    ap.add_argument("--tighten-pad", type=float, default=0.10)
    ap.add_argument("--out", required=True, help="输出新源时间分段 JSON")
    ap.add_argument("--srt-out", default=None, help="同步映射后的新 SRT（可选）")
    ap.add_argument("--report", default=None, help="诊断报告 JSON（可选）")
    ap.add_argument("--allow-short", action="store_true", help="跳过时长压缩硬检查（不建议）")
    a = ap.parse_args()

    if not a.ctc_json and not a.run_ctc:
        raise SystemExit("give --ctc-json (short-window Nano tokens) or pass --run-ctc")
    q_old = load_q(a.segments, a.fps)
    cues = parse_srt(a.srt)
    a16, sr, ts, db = build_rms(a.wav)
    db_s = np.array([np.median(db[max(0, i - 2):min(len(db), i + 3)]) for i in range(len(db))])
    cur_total_s = sum(b - a for a, b in q_old) / a.fps

    ctc_path = a.ctc_json
    if not ctc_path:
        ctc_path = a.ctc_out or (str(Path(a.segments).with_suffix("")) + ".ctc_tokens.json")
        run_short_window_nano_ctc(a.wav, ctc_path)
    ctok = load_ctc_anchors(ctc_path, a.ctc_score_min)
    N = len(cues)
    cst = np.array([c[0] for c in cues]); cen = np.array([c[1] for c in cues])

    toks_by_cue = [[] for _ in range(N)]
    for ts_s, te_s, txt in ctok:
        tc = 0.5 * (ts_s + te_s)
        d = np.where((tc >= cst) & (tc <= cen), 0.0, np.minimum(np.abs(tc - cst), np.abs(tc - cen)))
        ci = int(np.argmin(d))
        if d[ci] <= 1.2:
            toks_by_cue[ci].append((ts_s, te_s, txt))

    raw_clusters, first_tok, last_tok = [], [], []
    for ci in range(N):
        st, en = cues[ci][0], cues[ci][1]
        toks = toks_by_cue[ci]
        if not toks:
            raw_clusters.append(None)
            first_tok.append(st + 0.05); last_tok.append(max(st + 0.2, en - 0.05))
            continue
        first_tok.append(toks[0][0]); last_tok.append(toks[-1][0])
        cls, cur = [], [toks[0]]
        for tk in toks[1:]:
            if tk[0] - cur[-1][0] > a.split_gap:
                cls.append(cur); cur = [tk]
            else:
                cur.append(tk)
        cls.append(cur)
        raw_clusters.append(cls)

    bounds_mid = [0.5 * (last_tok[i] + first_tok[i + 1]) for i in range(N - 1)]
    for i in range(1, len(bounds_mid)):
        if bounds_mid[i] < bounds_mid[i - 1]:
            bounds_mid[i] = bounds_mid[i - 1]

    cue_spans = []
    for ci in range(N):
        left = max(0.0, bounds_mid[ci - 1]) if ci > 0 else 0.0
        right = min(cur_total_s, bounds_mid[ci]) if ci < N - 1 else cur_total_s
        st, en = cues[ci][0], cues[ci][1]
        cls = raw_clusters[ci]
        spans = []
        if cls is None:
            s_on = acoustic_onset(ts, db_s, max(left, st - 0.15), min(right, st + 0.35), max(left, st))
            e_off = acoustic_offset(ts, db_s, max(s_on + 0.1, en - 0.25), min(right, en + 0.1), min(right, max(s_on + 0.2, en)))
            spans.append((max(left, min(s_on, right - 0.1)), min(right, max(e_off + 0.05, s_on + 0.2))))
        else:
            for cl in cls:
                ts_s, tl_s = cl[0][0], cl[-1][0]
                s_on = acoustic_onset(ts, db_s, max(left, ts_s - 0.14), min(right, ts_s + 0.06), ts_s)
                e_off = acoustic_offset(ts, db_s, max(left, min(right - 0.05, tl_s + 0.08)), min(right, tl_s + 0.34), min(right, tl_s + 0.18))
                s0 = max(left, min(s_on, ts_s) - 0.05)
                s1 = min(right, max(e_off, tl_s + 0.12) + 0.06)
                if s1 <= s0 + 0.05:
                    s1 = min(right, s0 + 0.12)
                if s1 > s0:
                    spans.append((s0, s1))
        ms = []
        for s0, s1 in sorted(spans):
            if ms and s0 <= ms[-1][1]:
                ms[-1][1] = max(ms[-1][1], s1)
            else:
                ms.append([s0, s1])
        cue_spans.append(ms)

    raw_keep = sorted([sp for spans in cue_spans for sp in spans])
    half_keep = a.gap_keep / 2.0
    keep = []
    for x, y in raw_keep:
        if not keep:
            keep.append([x, y])
            continue
        if y == x:
            continue
        gap = x - keep[-1][1]
        if gap <= a.gap_keep:
            keep[-1][1] = max(keep[-1][1], y)
        else:
            cut_s = keep[-1][1] + half_keep
            cut_e = max(cut_s, x - half_keep)
            keep[-1][1] = cut_s
            keep.append([cut_e, y])
    keep[0][0] = max(0.0, keep[0][0] - 0.05)
    keep[-1][1] = min(cur_total_s, keep[-1][1] + 0.05)

    old_mask = np.zeros(101030, dtype=bool)
    for fa, fb in q_old:
        old_mask[fa:fb] = True
    m_off_s = []
    acc = 0.0
    for fa, fb in q_old:
        m_off_s.append(acc); acc += (fb - fa) / a.fps

    def t_to_srcsf(t):
        i = max(0, min(len(q_old) - 1, bisect.bisect_right(m_off_s, t) - 1))
        fa, fb = q_old[i]
        dt = max(0.0, min((fb - fa) / a.fps, t - m_off_s[i]))
        return fa + dt * a.fps

    m5 = np.zeros(101030, dtype=bool)
    for t0, t1 in keep:
        fa, fb = int(math.floor(t_to_srcsf(t0))), int(math.ceil(t_to_srcsf(t1)))
        m5[max(0, fa):min(101030, max(fa + 1, fb))] = True
    m5 &= old_mask
    all_spans = [sp for spans in cue_spans for sp in spans]
    restores = 0
    for _ in range(4):
        lost = []
        for s0, s1 in all_spans:
            fa = max(0, int(math.floor(t_to_srcsf(s0))))
            fb = min(101029, int(math.ceil(t_to_srcsf(s1))))
            sel = old_mask[fa:fb + 1]
            frac = float(np.sum(m5[fa:fb + 1] & sel) / np.sum(sel)) if np.any(sel) else 1.0
            if frac < 0.85:
                lost.append((fa, fb))
        if not lost:
            break
        for fa, fb in lost:
            m5[max(0, fa - 2):min(101030, fb + 3)] = True
        m5 &= old_mask
        restores += 1

    def runs_from_mask(mask):
        out, i = [], 0
        while i < 101030:
            if mask[i]:
                j = i
                while j < 101030 and mask[j]:
                    j += 1
                if j - i >= 2:
                    out.append((i, j))
                i = j
            else:
                i += 1
        return out

    q_new = runs_from_mask(m5)

    if a.tighten:
        # build q_new sub-audio wav by exact frame correspondence from current cut wav
        src_of_old = np.array([sf for fa, fb in q_old for sf in range(fa, fb)], dtype=np.int64)
        old_frame_of_src = np.full(101030, -1, dtype=np.int64)
        for mf in range(len(src_of_old)):
            old_frame_of_src[src_of_old[mf]] = mf
        samples = []
        for fa, fb in q_new:
            o0 = int(old_frame_of_src[fa])
            assert o0 >= 0
            ns = int(round((fb - fa) / a.fps * sr))
            s0 = int(round(o0 / a.fps * sr))
            seg = a16[s0:s0 + ns]
            if len(seg) < ns:
                seg = np.pad(seg, (0, ns - len(seg)))
            samples.append(seg)
        sub_a = np.concatenate(samples).astype(np.int16)
        tmpd = Path(tempfile.mkdtemp(prefix="nonspeech_tighten_"))
        try:
            sub_wav = tmpd / "sub.wav"
            with wave.open(str(sub_wav), "wb") as wf:
                wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(int(sr))
                wf.writeframes(sub_a.tobytes())
            sub_dur = len(sub_a) / sr
            fake_p = tmpd / "fake.json"
            json.dump({"intervals": [[0.0, round(sub_dur, 6)]]}, open(fake_p, "w"), indent=1)
            tj_p = tmpd / "tj.json"
            subprocess.run([sys.executable, str(SCRIPTS_DIR / "tighten_energy.py"), "--plan", str(fake_p),
                            "--wav", str(sub_wav), "--thr-db", str(a.thr_db), "--min-len", "0.22",
                            "--pad", str(a.tighten_pad), "--fps", str(a.fps), "--out", str(tj_p)],
                           check=True, capture_output=True, text=True)
            tj_ivs = json.loads(tj_p.read_text())["intervals"]
            qn_mask = np.zeros(101030, dtype=bool)
            for fa, fb in q_new:
                qn_mask[fa:fb] = True
            m_tj = np.zeros(101030, dtype=bool)
            # map sub_a time u -> q_new source slot exactly
            qn_off = []
            ac2 = 0.0
            for fa, fb in q_new:
                qn_off.append(ac2); ac2 += (fb - fa) / a.fps
            for u0, u1 in tj_ivs:
                i0 = max(0, min(len(q_new) - 1, bisect.bisect_right(qn_off, u0) - 1))
                i1 = max(0, min(len(q_new) - 1, bisect.bisect_right(qn_off, u1) - 1))
                fa0, fb0 = q_new[i0]; fa1, fb1 = q_new[i1]
                s0 = fa0 + max(0.0, min((fb0 - fa0) / a.fps, u0 - qn_off[i0])) * a.fps
                s1 = fa1 + max(0.0, min((fb1 - fa1) / a.fps, u1 - qn_off[i1])) * a.fps
                m_tj[int(math.floor(s0)):min(101030, int(math.ceil(s1)) + 1)] = True
            m_tj &= qn_mask
            q_new = runs_from_mask(m_tj)
        finally:
            shutil.rmtree(tmpd, ignore_errors=True)

    tot_t = sum(b - fa for fa, b in q_new) / a.fps
    write_ivs_json(a.out, q_new, a.fps)

    # Map SRT via exact integer frame correspondence
    if a.srt_out:
        from map_srt_through_plan import build_time_map
        T_old, T_new, _, new_total = build_time_map(q_old, q_new, a.fps)
        mapped = []
        for st, en, txt in cues:
            s = float(np.interp(st, T_old, T_new))
            if mapped and s < mapped[-1][0] + 0.20:
                s = mapped[-1][0] + 0.20
            mapped.append([s, 0.0, txt])
        for i in range(len(mapped) - 1):
            e = mapped[i + 1][0] - 0.04
            mapped[i][1] = max(mapped[i][0] + 0.10, min(e, mapped[i + 1][0] - 0.01))
        mapped[-1][1] = min(new_total, max(mapped[-1][0] + 0.12, float(np.interp(cues[-1][1], T_old, T_new))))
        if not a.allow_short:
            bad_short = []
            for ci, (s, e, txt) in enumerate(mapped):
                d = e - s
                n_cjk = sum(1 for ch in txt if "\u4e00" <= ch <= "\u9fff")
                n_l = sum(1 for ch in txt if ch.isascii() and ch.isalpha())
                nw = len([w for w in txt.replace("\n", " ").split() if any(ch.isalnum() for ch in w)])
                if n_cjk >= n_l and n_cjk > 0 and d / n_cjk < 0.11:
                    bad_short.append((ci + 1, round(d, 2), n_cjk, txt[:20]))
                elif n_l > n_cjk and nw > 0 and (d / nw < 0.14 or d / max(1, n_l) < 0.03):
                    bad_short.append((ci + 1, "en", round(d, 2), nw, txt[:20]))
            assert not bad_short, "compressed SRT cues detected (refusing to write): %s" % bad_short[:8]
        write_srt(mapped, a.srt_out)
        lint_p = SCRIPTS_DIR / "srt_lint.py"
        if lint_p.exists():
            r = subprocess.run([sys.executable, str(lint_p), a.srt_out], capture_output=True, text=True)
            print("srt_lint rc=%d: %s" % (r.returncode, r.stdout.strip()), flush=True)

    # build final 16k mono for residual pause report
    src_of_old = np.array([sf for fa, fb in q_old for sf in range(fa, fb)], dtype=np.int64)
    old_frame_of_src = np.full(101030, -1, dtype=np.int64)
    old_frame_of_src[src_of_old] = np.arange(len(src_of_old))
    pieces = []
    for fa, fb in q_new:
        o0 = int(old_frame_of_src[fa])
        ns = int(round((fb - fa) / a.fps * sr))
        s0 = int(round(o0 / a.fps * sr))
        seg = a16[s0:s0 + ns].astype(np.float32)
        if len(seg) < ns:
            seg = np.pad(seg, (0, ns - len(seg)))
        pieces.append(seg)
    final_a16 = np.concatenate(pieces)
    pauses = residual_pauses(final_a16, sr)
    old_total_s = sum(b - fa for fa, b in q_old) / a.fps
    summary = {"old_dur_s": round(old_total_s, 3), "new_dur_s": round(tot_t, 3),
               "removed_s": round(old_total_s - tot_t, 3), "segments": len(q_new), "new_frames": sum(b - fa for fa, b in q_new),
               "core_restore_rounds": restores, "residual_pauses": pauses}
    print("CUT_NONSPEECH_SUMMARY " + json.dumps(summary, ensure_ascii=False))
    if a.report:
        json.dump(summary, open(a.report, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
