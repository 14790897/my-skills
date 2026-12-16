# -*- coding: utf-8 -*-
"""Build a speech-driven cut list: every silent gap compressed to --gap seconds.

Outputs in --out-dir:
  segments.json  [[src_start, src_end], ...]  intervals to keep
  edited.srt     subtitles retimed onto the cut timeline (cues spanning a cut
                 are clipped to the kept segments; only cues entirely inside a
                 removed gap are dropped)
  gaps.csv       removed gaps + where each one would be re-inserted (add-back menu)
  plan.md        human summary

Example:
  python cutplan.py --srt lecture.srt --out-dir plan --drop 885.73:1209.7 --gap 0.30
"""
import argparse, csv, io, json, os, re, sys

FILLER_WORDS = {
    "嗯", "啊", "呃", "额", "唉", "哎", "哦", "喔", "噢", "哈", "嘿", "诶", "欸",
    "那个", "这个", "就是", "然后", "呃那个", "嗯嗯", "对对", "是是", "好好",
    "行行", "ok", "okay", "那", "对", "嗯嗯嗯", "对对对", "啊啊",
    "即系", "即係", "即是",
}
PUNCT = "，。！？、…～~,.!?;；:：\"'“”‘’()（）[]【】 \t"


def parse_srt(path):
    txt = io.open(path, encoding="utf-8-sig", errors="replace").read().replace("\r\n", "\n")
    cues = []
    for b in re.split(r"\n\s*\n", txt.strip()):
        lines = [l for l in b.split("\n") if l.strip()]
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", b)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
        e = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        started = False
        text = []
        for l in lines:
            if "-->" in l:
                started = True
                continue
            if started:
                text.append(l)
        cues.append({"start": a, "end": e, "text": "".join(text).strip()})
    return cues


def is_filler(text):
    s = text.strip(PUNCT).lower()
    if not s:
        return True
    if len(s) <= 1 and s not in "好行对是不是":
        return True
    return s in {w.lower() for w in FILLER_WORDS}


def fmt_ts(sec):
    ms = max(0, int(round(sec * 1000)))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--srt", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--drop", default="", help="整段丢弃的源区间，如 885.73:1209.7,1500:1520")
    ap.add_argument("--gap", type=float, default=0.30, help="允许保留的最大空档（秒）")
    ap.add_argument("--pad", type=float, default=0.08, help="每句前后留白")
    ap.add_argument("--merge", type=float, default=0.12, help="相邻句小于此间隔直接合并")
    ap.add_argument("--keep-filler", action="store_true", help="不剔除语气词")
    args = ap.parse_args()

    drops = []
    for part in filter(None, args.drop.split(",")):
        a, b = part.split(":")
        drops.append((float(a), float(b)))

    os.makedirs(args.out_dir, exist_ok=True)
    cues = parse_srt(args.srt)
    total = cues[-1]["end"]

    def in_drop(c):
        return any(a <= c["start"] < b for a, b in drops)

    remaining = [c for c in cues if not in_drop(c)]
    if args.keep_filler:
        kept, removed = remaining, []
    else:
        kept = [c for c in remaining if not is_filler(c["text"])]
        removed = [c for c in remaining if is_filler(c["text"])]

    raw = [[max(0.0, c["start"] - args.pad), min(total, c["end"] + args.pad)] for c in kept]
    merged = []
    for a, b in raw:
        if merged and a - merged[-1][1] <= args.merge:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])

    half = args.gap * 0.5
    final = []
    for a, b in merged:
        if final and a > final[-1][1]:
            gap = a - final[-1][1]
            if gap <= args.gap:
                final[-1][1] = a
            else:
                final[-1][1] += half
                a -= half
        final.append([a, b])

    def clip(iv):
        a, b = iv
        for da, db in drops:
            if b <= da or a >= db:
                continue
            if a < da < b:
                b = da
            if a < db < b:
                a = db
        return [a, b]

    intervals = [clip(iv) for iv in final]
    intervals = [iv for iv in intervals if iv[1] - iv[0] > 0.10]
    out_dur = sum(b - a for a, b in intervals)

    json.dump({"source_duration": total, "intervals": intervals},
              open(os.path.join(args.out_dir, "segments.json"), "w"), indent=1)

    mapping, t0 = [], 0.0
    for a, b in intervals:
        mapping.append((a, b, t0))
        t0 += b - a
    total_out = t0

    def locate(t):
        for i, (a, b, _) in enumerate(mapping):
            if a <= t <= b:
                return i
        return None

    out_cues, lost = [], 0
    for c in kept:
        a, b = c["start"], c["end"]
        ia = locate(a)
        if ia is None:
            for j, (sa, _, _) in enumerate(mapping):
                if sa > a:
                    ia, a = j, sa
                    break
            if ia is None:
                lost += 1
                continue
        ib = locate(b)
        if ib is None:
            prev = None
            for j, (_, sb, _) in enumerate(mapping):
                if sb <= b + 1e-6:
                    prev = j
                else:
                    break
            if prev is None or prev < ia:
                lost += 1
                continue
            ib, b = prev, mapping[prev][1]
        oa = mapping[ia][2] + (a - mapping[ia][0])
        ob = mapping[ib][2] + (b - mapping[ib][0])
        if ob - oa < 0.2:
            ob = min(total_out, oa + 0.85)
        out_cues.append((oa, ob, c["text"]))
    out_cues.sort()
    fixed = []
    for a, b, text in out_cues:
        if fixed:
            a = max(a, fixed[-1][1] + 0.03)
        if b - a < 0.2:
            continue
        fixed.append((a, b, text))
    out_cues = fixed
    with io.open(os.path.join(args.out_dir, "edited.srt"), "w", encoding="utf-8") as f:
        for i, (a, b, t) in enumerate(out_cues, 1):
            f.write("%d\n%s --> %s\n%s\n\n" % (i, fmt_ts(a), fmt_ts(b), t))

    # add-back menu: every removed gap, with the output time it would go back to
    rows = []
    for i in range(len(intervals) - 1):
        gs, ge = intervals[i][1], intervals[i + 1][0]
        if ge - gs < 0.20:
            continue
        cut_at = sum(x[1] - x[0] for x in intervals[:i + 1])
        rows.append({
            "gap_s": round(ge - gs, 2),
            "src_start": round(gs, 2), "src_end": round(ge, 2),
            "insert_at_out": round(cut_at, 2),
            "src_before": next((c["text"] for c in kept if c["end"] <= gs + 0.05), "")[-40:],
            "src_after": next((c["text"] for c in kept if c["start"] >= ge - 0.05), "")[:40],
        })
    with io.open(os.path.join(args.out_dir, "gaps.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["gap_s"])
        w.writeheader()
        w.writerows(rows)

    with io.open(os.path.join(args.out_dir, "plan.md"), "w", encoding="utf-8") as f:
        f.write("# 剪辑计划\n\n")
        f.write("- 源片总长 %.1fs（%d:%02d）\n" % (total, total // 60, total % 60))
        f.write("- 保留 %d 段，成片 %.1fs（%d:%02d）\n" % (len(intervals), out_dur, out_dur // 60, out_dur % 60))
        f.write("- 剔除语气词 %d 条；丢弃区间 %s\n" % (len(removed), drops or "无"))
        f.write("- 丢句 %d 条（应为 0）\n\n" % lost)
        f.write("## 被剪掉的空档（前 40 条，按插入点排序）\n\n")
        f.write("| 源起点 | 时长 | 插回成片位置 | 前一句 | 后一句 |\n|---|---|---|---|---|\n")
        for r in rows[:40]:
            f.write("| %d:%05.2f | %.1fs | %d:%05.2f | %s | %s |\n" % (
                r["src_start"] // 60, r["src_start"] % 60, r["gap_s"],
                r["insert_at_out"] // 60, r["insert_at_out"] % 60,
                r["src_before"], r["src_after"]))

    print("intervals %d  output %.1fs (%d:%02d)  cues %d  lost %d  gaps %d"
          % (len(intervals), out_dur, out_dur // 60, out_dur % 60, len(out_cues), lost, len(rows)))
    if lost:
        print("WARNING: %d cues fell entirely inside removed gaps" % lost, file=sys.stderr)


if __name__ == "__main__":
    main()
