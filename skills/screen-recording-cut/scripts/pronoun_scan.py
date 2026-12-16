# -*- coding: utf-8 -*-
"""他/她 指代审核：列出 SRT 里所有含「他/她」的字幕，按人名性别表打 WARN。

用法:
  python scripts/pronoun_scan.py --srt lecture.patched.srt
  python scripts/pronoun_scan.py --srt lecture.patched.srt --names "王夫人:女,凤姐:女,袭人:女,龄官:女,黛玉:女,宝玉:男,贾蔷:男,贾政:男"

说明:
  ASR 对 tā 一律输出「他」，女角色的「他」必须人工改「她」。
  脚本只负责列清单和同句人名冲突预警，最终指代（尤其跨句的「他」）要人看上下文定。
"""
import argparse
import io
import re


def parse_srt(path):
    raw = io.open(path, encoding="utf-8-sig").read().strip()
    cues = []
    for blk in re.split(r"\n\s*\n", raw):
        lines = blk.split("\n")
        if len(lines) >= 3 and "-->" in lines[1]:
            start = lines[1].split("-->")[0].strip()
            text = "".join(lines[2:]).strip()
            cues.append((lines[0].strip(), start, text))
    return cues


def main():
    ap = argparse.ArgumentParser(description="他/她 指代审核清单")
    ap.add_argument("--srt", required=True)
    ap.add_argument("--names", default="", help="人名:性别 逗号分隔，如 王夫人:女,凤姐:女,宝玉:男")
    a = ap.parse_args()

    sex = {}
    for item in a.names.split(","):
        item = item.strip()
        if ":" in item:
            name, s = item.split(":", 1)
            if name.strip() and s.strip() in ("男", "女"):
                sex[name.strip()] = s.strip()

    cues = parse_srt(a.srt)
    hits = [c for c in cues if ("他" in c[2] or "她" in c[2])]
    n_ta = sum(c[2].count("他") for c in cues)
    n_ta_f = sum(c[2].count("她") for c in cues)

    print("cues %d, 含他/她 %d 条；他 x%d，她 x%d" % (len(cues), len(hits), n_ta, n_ta_f))
    print("ASR 默认「他」，女角色指代需人工改「她」；跨句代词看上一句主语。")
    print("-" * 60)

    warns = 0
    for idx, start, text in hits:
        print("%4s %s  %s" % (idx, start, text))
        if sex:
            names_here = [n for n in sex if n in text]
            if names_here:
                has_m = "他" in text
                has_f = "她" in text
                for n in names_here:
                    if sex[n] == "女" and has_m:
                        print("     WARN 同句有女名「%s」却出现「他」，核对指代" % n)
                        warns += 1
                    if sex[n] == "男" and has_f:
                        print("     WARN 同句有男名「%s」却出现「她」，核对指代" % n)
                        warns += 1
    print("-" * 60)
    print("cues %d 条，WARN %d 处" % (len(hits), warns))


if __name__ == "__main__":
    main()
