# -*- coding: utf-8 -*-
"""成片复听门禁：剪辑后的成片音轨重跑 FunASR(Nano) → 对照烧录字幕检查缺失。

usage: python cut_asr_timeline_check.py --nano cut_nano.json --srt plan/edited.srt \
           [--out cut_timeline_check.txt] [--min-missing 1] [--min-uncovered 0.3]

判定口径（2026-12-15 用户要求「只要时间轴少了就是漏了」）：
- 无白名单。ASR 有而字幕没有的字符，哪怕只有 1 个字（口吃/语气词/笑声/口头语），都算缺失，exit 1。
- 唯一的非缺失例外：同一个字在字幕邻近位置被调换顺序（如 ASR「新的一种」vs 字幕「一种新的」，
  以及 ASR「能还」vs 字幕「还能」）——属于词序/增删对调，计入「词序对调」不算缺失。
两类硬检查：
1) 文本完整性：字幕字符流 vs 成片 ASR 字符流做 SequenceMatcher；ASR 有而字幕没有的片段
   （insert，按 --min-missing，默认 1 字）全部列出；邻位同字 delete 可抵消的归入词序对调。
2) 时间轴覆盖：每个 ASR 字的中点必须落在某条字幕的显示区间内（±0.02s）；
   只要有任何 ASR 字未被字幕覆盖，或有语音落在字幕条间空隙里 → FAIL。
任一项不通过 → exit 1。
"""
import argparse
import difflib
import json
import re
import sys

PUNCT = set("，。！？；：、（）“”‘’,.!?;:() \t\r\n·—…《》〈〉【】[]\"'")


def norm_ch(ch):
    if re.match(r"[一-鿿]", ch):
        return ch
    if re.match(r"[A-Za-z0-9]", ch):
        return ch.lower()
    return ""


def load_nano(path):
    j = json.load(open(path, encoding="utf-8"))
    text, ts = j["text"], j["timestamp"]
    out = []
    k = 0
    for ch in text:
        if ch in PUNCT or norm_ch(ch) == "":
            continue
        if k >= len(ts):
            break
        s, e = ts[k]
        out.append((norm_ch(ch), s / 1000.0, e / 1000.0, ch))
        k += 1
    return out


def parse_srt(path):
    raw = open(path, "rb").read().decode("utf-8-sig")
    cues = []
    for block in re.split(r"\n\s*\n", raw.strip()):
        lines = [l for l in block.split("\n") if l.strip() != ""]
        if len(lines) < 3:
            continue
        m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", lines[1])
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        st = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
        en = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        cues.append((st, en, " ".join(lines[2:]).strip()))
    return cues


def tc(t):
    return "%02d:%02d.%02d" % (int(t // 60), int(t % 60), int(round((t * 100) % 100)))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--nano", default="cut_nano.json")
    ap.add_argument("--srt", default="plan/edited.srt")
    ap.add_argument("--out", default=None)
    ap.add_argument("--min-missing", type=int, default=1)
    ap.add_argument("--min-uncovered", type=float, default=0.30)
    args = ap.parse_args()

    A = load_nano(args.nano)
    cues = parse_srt(args.srt)
    S = []  # (char, cue_idx)
    for ci, (st, en, txt) in enumerate(cues):
        for ch in txt:
            nc = norm_ch(ch)
            if nc:
                S.append((nc, ci))

    lines = []

    def W(s=""):
        lines.append(s)
        print(s)

    W("== 成片复听门禁（FunASR-Nano on cut vs 字幕；零白名单，少一个字也不通过） ==")
    W("ASR: %s  非标点字 %d，%.2fs–%.2fs" % (args.nano, len(A), A[0][1] if A else 0, A[-1][2] if A else 0))
    W("字幕: %s  %d 条 / 非标点字 %d，%.2fs–%.2fs" % (args.srt, len(cues), len(S), cues[0][0], cues[-1][1]))

    # ---------- 1) text completeness ----------
    fa = "".join(x[0] for x in A)
    fs = "".join(x[0] for x in S)
    sm = difflib.SequenceMatcher(None, fs, fa, autojunk=False)
    opcodes = sm.get_opcodes()
    deletes = []  # (i1, i2, text)
    for tag, i1, i2, j1, j2 in opcodes:
        if tag in ("delete", "replace"):
            d = "".join(x[0] for x in S[i1:i2])
            if d:
                deletes.append((i1, i2, d))

    missing = []
    reorders = []
    changed = []
    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "equal":
            continue
        alen = j2 - j1
        slen = i2 - i1
        if alen == 0:
            continue  # 字幕比 ASR 多字（不是缺失）
        t0, t1 = A[j1][1], A[j2 - 1][2]
        atxt = "".join(x[3] for x in A[j1:j2])
        atxt_n = "".join(x[0] for x in A[j1:j2])
        stxt = "".join(x[0] for x in S[i1:i2])
        if tag == "insert" or slen == 0:
            if alen >= args.min_missing:
                swapped = any(d[2] == atxt_n and abs(d[0] - i1) <= 20 for d in deletes)
                if swapped:
                    reorders.append((t0, t1, atxt, alen))
                else:
                    missing.append((t0, t1, atxt, alen))
        else:
            # replace：字幕有对应但字不同；ASR 侧字数 >= 字幕侧时列出供人工看
            if alen >= args.min_missing and alen >= slen:
                changed.append((t0, t1, atxt, stxt, alen, slen))

    W("\n--- 1) 文本缺失：ASR 有、字幕没有（insert，≥%d 字；零白名单）: %d 处 ---" % (args.min_missing, len(missing)))
    for t0, t1, txt, n in missing:
        ci = next((c for c, (st, en, _) in enumerate(cues) if en > t0 - 0.5 and st < t1 + 0.5), None)
        near = ("字幕#%d %s–%s「%s」" % (ci + 1, tc(cues[ci][0]), tc(cues[ci][1]), cues[ci][2][:40])) if ci is not None else "（无邻近字幕）"
        W("  [%s–%s] %d字「%s」 | 邻近: %s" % (tc(t0), tc(t1), n, txt, near))

    W("\n--- 词序/增删对调（同一串字在字幕邻近位置被调换，不算缺失）: %d 处 ---" % len(reorders))
    for t0, t1, txt, n in reorders:
        W("  [%s–%s] %d字「%s」" % (tc(t0), tc(t1), n, txt))

    W("\n--- 替换差异：字幕字数 <= ASR 字数且 ≥%d 字（replace，需人工看是否同音/改写）: %d 处 ---" % (args.min_missing, len(changed)))
    for t0, t1, atxt, stxt, n, m in changed:
        W("  [%s–%s] ASR「%s」→ 字幕「%s」" % (tc(t0), tc(t1), atxt, stxt))

    # ---------- 2) time-axis coverage ----------
    starts = [c[0] for c in cues]
    ends = [c[1] for c in cues]
    uncovered = []
    for ch, s, e, _ in A:
        mid = (s + e) / 2.0
        covered = any(st - 0.02 <= mid <= en + 0.02 for st, en in zip(starts, ends))
        if not covered:
            uncovered.append((ch, s, e))
    spans = []
    cur = None
    for ch, s, e in uncovered:
        if cur is None:
            cur = [s, e, ch]
        elif s - cur[1] <= 0.45:
            cur[1] = e
            cur[2] += ch
        else:
            spans.append(cur)
            cur = [s, e, ch]
    if cur:
        spans.append(cur)
    bad_spans = [x for x in spans if len(x[2]) >= 1 and (x[1] - x[0]) >= 0.0]
    W("\n--- 2) 时间轴覆盖：ASR 有声但没有任何字幕覆盖的时段（列出 ≥%.2fs 的片段）: %d 处（未覆盖 ASR 字 %d 个） ---" % (args.min_uncovered, len([x for x in spans if (x[1] - x[0]) >= args.min_uncovered]), len(uncovered)))
    for s, e, txt in spans:
        W("  [%s–%s] %.2fs「%s」" % (tc(s), tc(e), e - s, txt))

    # gaps between cues containing speech
    gap_bad = []
    for i in range(len(cues) - 1):
        g0, g1 = cues[i][1], cues[i + 1][0]
        if g1 - g0 <= 0.05:
            continue
        chars = [x for x in A if g0 < (x[1] + x[2]) / 2.0 < g1]
        if chars:
            gap_bad.append((g0, g1, "".join(x[3] for x in chars)))
    W("\n--- 字幕条间空隙里有语音: %d 处 ---" % len(gap_bad))
    for g0, g1, txt in gap_bad:
        W("  [%s–%s] 「%s」" % (tc(g0), tc(g1), txt))

    # ---------- 3) sync stats on matched chars ----------
    offs_start = []
    offs_end = []
    for tag, i1, i2, j1, j2 in opcodes:
        if tag != "equal":
            continue
        k = 0
        while k < (j2 - j1):
            ci = S[i1 + k][1]
            m = k
            while k < (j2 - j1) and S[i1 + k][1] == ci:
                k += 1
            firstA = A[j1 + m]
            lastA = A[j1 + k - 1]
            st, en, _ = cues[ci]
            offs_start.append(firstA[1] - st)
            offs_end.append(lastA[2] - en)

    def med(v):
        v = sorted(v)
        return v[len(v) // 2] if v else 0.0

    if offs_start:
        W("\n--- 3) 时间对齐（等字匹配的 ASR 字时间 vs 字幕条时间）---")
        W("  条起点差中位 %+.2fs（ASR首字 − 字幕起点）；条终点差中位 %+.2fs（ASR末字 − 字幕终点）" % (med(offs_start), med(offs_end)))

    ok = (len(missing) == 0) and (len(uncovered) == 0) and (len(gap_bad) == 0)
    W("\n== 判定: %s （文本缺失 %d 处；未覆盖 ASR 字 %d 个；空隙语音 %d 处；词序对调 %d 处；替换差异 %d 处待人工看） ==" % (
        "PASS" if ok else "FAIL", len(missing), len(uncovered), len(gap_bad), len(reorders), len(changed)))
    if args.out:
        open(args.out, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
