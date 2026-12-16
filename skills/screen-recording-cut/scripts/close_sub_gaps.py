# -*- coding: utf-8 -*-
"""Close subtitle gaps after retiming.

- A filler gap <= --hold-max: hold the previous cue through it (end = next.start - 0.06).
- A longer gap that still contains real speech (>= --min-meaning non-filler chars):
  add a new cue for that speech, taken from the cut-audio ASR timestamps.
This turns "subtitle disappears for seconds" into continuous coverage without
inventing text.
"""
import argparse
import io
import json
import re

PUNCT = set("，。！？；：、（）“”‘’,.!?;:() \n\r\t")
FILL = set("嗯啊呃哎哦诶呀嘛吧哇哈")


def parse_srt(path):
    txt = io.open(path, encoding="utf-8-sig").read().replace("\r\n", "\n")
    cues = []
    for block in re.split(r"\n\s*\n", txt.strip()):
        ls = block.split("\n")
        ti = next(i for i, l in enumerate(ls) if "-->" in l)
        m = re.search(r"(\d+):(\d+):(\d+),(\d+) --> (\d+):(\d+):(\d+),(\d+)", ls[ti])
        g = [int(x) for x in m.groups()]
        a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
        b = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        cues.append({"a": a, "b": b, "text": "\n".join(ls[ti + 1:]).strip("\n")})
    return cues


def fmt(t):
    ms = max(0, int(round(t * 1000)))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--srt", required=True, help="retimed SRT")
    ap.add_argument("--asr", required=True, help="FunASR json on the same cut audio")
    ap.add_argument("--out", required=True)
    ap.add_argument("--hold-max", type=float, default=2.2)
    ap.add_argument("--min-meaning", type=int, default=4)
    ap.add_argument("--min-cue", type=float, default=0.6)
    ap.add_argument("--gap-min", type=float, default=0.04)
    a = ap.parse_args()

    cues = parse_srt(a.srt)
    r = json.load(io.open(a.asr, encoding="utf-8"))[0]
    text, ts = r["text"], r["timestamp"]
    chars = []
    j = 0
    for c in text:
        if c in PUNCT:
            continue
        if j < len(ts):
            s, e = ts[j][0] / 1000.0, ts[j][1] / 1000.0
        else:
            s, e = ts[-1][0] / 1000.0, ts[-1][1] / 1000.0
        j += 1
        chars.append((c, s, e))

    added = []
    changes = []
    for i in range(len(cues) - 1):
        g0, g1 = cues[i]["b"], cues[i + 1]["a"]
        if g1 - g0 <= a.gap_min:
            continue
        inside = [c for c in chars if g0 <= (c[1] + c[2]) / 2 <= g1]
        raw = "".join(c[0] for c in inside)
        cleaned = raw.strip("".join(FILL)).strip()
        meaning = sum(1 for ch in cleaned if ch not in FILL)
        if meaning >= a.min_meaning and inside:
            s = max(g0, inside[0][1] - 0.06)
            e = min(g1, inside[-1][2] + 0.14)
            if e > s:
                added.append({"a": s, "b": e, "text": cleaned + "，"})
                changes.append("#%d->%d ADD %.2f-%.2f |%s| (raw |%s|)"
                               % (i + 1, i + 2, s, e, cleaned, raw))
                continue
        if g1 - g0 <= a.hold_max:
            cues[i]["b"] = g1 - 0.06
            changes.append("#%d->%d HOLD %.2fs |%s|" % (i + 1, i + 2, g1 - g0, raw))

    merged = cues + [{"a": x["a"], "b": x["b"], "text": x["text"]} for x in added]
    merged.sort(key=lambda c: c["a"])

    fixed = []
    for c in merged:
        if fixed and c["a"] < fixed[-1]["b"] + 0.04:
            c["a"] = fixed[-1]["b"] + 0.04
        if c["b"] <= c["a"] + 0.2:
            c["b"] = c["a"] + a.min_cue
        fixed.append(c)

    with io.open(a.out, "w", encoding="utf-8") as f:
        for i, c in enumerate(fixed, 1):
            f.write("%d\n%s --> %s\n%s\n\n" % (i, fmt(c["a"]), fmt(c["b"]), c["text"]))

    print("cues %d -> %d (added %d)" % (len(cues), len(fixed), len(added)))
    for line in changes:
        print(" ", line)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
