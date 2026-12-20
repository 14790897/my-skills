#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lint a final SRT before it goes to srt2ass.py / burn (SKILL 3.2 rule 5).

Catches the typos that are invisible in the log and only show up when a burned
frame is inspected:
  errors   : repeated punctuation (。。 ，， ？？ ！！ 、、 ；； ：：), bad pairs (，。 。， ？。 ！。 。？ 。！),
             leading punctuation (on any line), empty cue, empty SRT, end <= start, overlapping cues,
             malformed timing / index lines, surrounding whitespace
  warnings : half-width punctuation (incl. .) touching CJK, double spaces, unbalanced
             “” （） 《》 「」 per file
(Line length is NOT checked here: SRT cues are whole sentences; the ≤21-char
wrapping is done by srt2ass.py — check it on the ASS with check_ass.py.)

  python scripts/srt_lint.py plan/edited.srt            # exit 1 if any error
  python scripts/srt_lint.py plan/edited.srt --strict   # warnings fail too
"""
import argparse
import re
import sys

TS_RE = re.compile(r"^(\d{2,}):(\d{2}):(\d{2})[,.](\d{3})$")
PUNCT = "。，、；：？！"
LEAD_BAD = "，。、；：？！,.;:?!"
REPEAT_RE = re.compile(r"([。，、；：？！])\1+")
BAD_PAIR_RE = re.compile(r"[，、；：][。！？；：]|[。！？；：][，、；：]|[，、][，、]|。！|。？|！。|？。")
HALF_NEAR_CJK = re.compile(r"[\u4e00-\u9fff][,.;:?!]|[,.;:?!][\u4e00-\u9fff]")
PAIR_GROUPS = [("“", "”"), ("（", "）"), ("《", "》"), ("「", "」"), ("(", ")")]


def parse_ts(s):
    m = TS_RE.match(s.strip())
    if not m:
        return None
    h, mi, se, ms = map(int, m.groups())
    if mi >= 60 or se >= 60:
        return None
    return h * 3600 + mi * 60 + se + ms / 1000.0


def parse_srt(path):
    # strip only newlines, so a space after the last line's text is still caught as whitespace
    txt = open(path, encoding="utf-8-sig").read().replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    blocks = [b for b in re.split(r"\n[ \t]*\n", txt) if b.strip()]
    cues, errs = [], []
    for bi, b in enumerate(blocks, 1):
        ls = b.split("\n")
        if len(ls) < 2:
            errs.append(("ERROR", bi, "块不完整", b[:40]))
            continue
        idx, tl, text = ls[0].strip(), ls[1], "\n".join(ls[2:])
        if not idx.isdigit():
            errs.append(("ERROR", bi, "序号行不是数字", idx[:40]))
        if "-->" not in tl:
            errs.append(("ERROR", bi, "缺时间行 -->", tl[:40]))
            continue
        a, bb = tl.split("-->", 1)
        s, e = parse_ts(a), parse_ts(bb)
        if s is None or e is None:
            errs.append(("ERROR", bi, "时间格式不是 HH:MM:SS,mmm", tl.strip()[:50]))
            continue
        cues.append({"no": idx, "block": bi, "s": s, "e": e, "text": text})
    return cues, errs


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("srt")
    ap.add_argument("--strict", action="store_true", help="warnings also fail (exit 1)")
    args = ap.parse_args()

    cues, issues = parse_srt(args.srt)
    if not cues:
        issues.append(("ERROR", "file", "空 SRT：没有解析到任何字幕条", args.srt))
    prev = None
    for c in cues:
        no, text = c["no"], c["text"]
        tag = "cue %s" % no
        if not text.strip():
            issues.append(("ERROR", tag, "空字幕", ""))
        if c["e"] <= c["s"]:
            issues.append(("ERROR", tag, "终点 <= 起点 (%.3f-%.3f)" % (c["s"], c["e"]), text.replace("\n", "\\N")[:50]))
        if prev is not None and c["s"] < prev["e"] - 1e-6:
            issues.append(("ERROR", tag, "与上一条重叠 %.3fs" % (prev["e"] - c["s"]), text.replace("\n", "\\N")[:40]))
        prev = c
        for m in REPEAT_RE.finditer(text):
            issues.append(("ERROR", tag, "重复标点「%s」@%d" % (m.group(0), m.start()), text.replace("\n", "\\N")[:50]))
        for m in BAD_PAIR_RE.finditer(text):
            if REPEAT_RE.fullmatch(m.group(0)):
                continue
            issues.append(("ERROR", tag, "错配标点「%s」@%d" % (m.group(0), m.start()), text.replace("\n", "\\N")[:50]))
        stripped = text.strip()
        if stripped and stripped[0] in LEAD_BAD:
            issues.append(("ERROR", tag, "行首标点「%s」" % stripped[0], stripped.replace("\n", "\\N")[:50]))
        for li, line in enumerate(text.split("\n"), 1):
            ls = line.strip()
            if li > 1 and ls and ls[0] in LEAD_BAD:
                issues.append(("ERROR", tag, "第%d行行首标点「%s」" % (li, ls[0]), line[:40]))
            if line != line.strip():
                issues.append(("ERROR", tag, "第%d行首尾有空白" % li, line[:40]))
            if "  " in line:
                issues.append(("WARN", tag, "第%d行有连续空格" % li, line[:40]))
            if HALF_NEAR_CJK.search(line):
                issues.append(("WARN", tag, "半角标点紧贴汉字", line[:50]))

    alltext = "\n".join(c["text"] for c in cues)
    for o, cl in PAIR_GROUPS:
        no, nc = alltext.count(o), alltext.count(cl)
        if no != nc:
            issues.append(("WARN", "file", "%s%s 配对不齐 (%d vs %d)" % (o, cl, no, nc), ""))

    errs = [i for i in issues if i[0] == "ERROR"]
    warns = [i for i in issues if i[0] == "WARN"]
    for kind, tag, msg, snip in issues:
        print("%-5s %-9s %s | %s" % (kind, tag, msg, snip))
    print("srt_lint: %d cues, %d error(s), %d warning(s) -> %s" % (
        len(cues), len(errs), len(warns), "FAIL" if (errs or (args.strict and warns)) else "PASS"))
    sys.exit(1 if (errs or (args.strict and warns)) else 0)


if __name__ == "__main__":
    main()
