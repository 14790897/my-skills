# -*- coding: utf-8 -*-
"""Post-redaction OCR gate (§17): read the OCR results of the REDACTED video frames (re-OCR'd
after redaction, never derived from the plan) and assert zero sensitive hits on every kept
frame of the sensitive windows.

usage:
  python scripts/verify_redaction.py --dir redact/ocr_verify --plan plan/cut_plan.json ^
    --windows "4372:4548,6082:6523" --phone-digits "182,1576" ^
    --id-strings "2649182,649182,49182" --out redact/verify_report.txt

PASS (exit 0) = missing==0 and PHONE_HITS==0 and ID_HITS==0 and merged-line hits==0.
ANY_DIGIT_OTHER is INFO only (status bar / ICP / 10086 / timestamps ...): read those lines;
never round the gate down to "no hits" without looking.
--dir holds s%05d.json written by ocr_dense.py on src_redacted.mp4:
  {"frame": f, "t": .., "items": [{"text":.., "score":.., "box":[x,y]*4}]}
--windows = windows where sensitive content may appear (a:b, a inclusive, b exclusive).
--plan    = cut plan ("segments":[{"f0":..,"f1":..}]) -> kept source frames.
"""
import argparse
import glob
import json
import os
import re
import sys


def bbox(box):
    return [round(min(box[0::2]), 1), round(min(box[1::2]), 1),
            round(max(box[0::2]), 1), round(max(box[1::2]), 1)]


def build_patterns(a):
    phone = []
    for d in [x.strip() for x in a.phone_digits.split(",") if x.strip()]:
        phone.append(("digits" + d, re.compile(re.escape(d))))
    phone += [
        ("mobile11", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
        ("masked", re.compile(r"\d{3,4}\s*[\*＊xX•·]{2,}\s*\d{3,4}")),
        ("partial_head", re.compile(r"1[3-9]\d\s*[\*＊xX•·]{2,}")),
        ("partial_tail", re.compile(r"[\*＊xX•·]{2,}\s*\d{4}")),
    ]
    ids = [("OP_id", re.compile(r"(?i)OP\s*\d"))]
    for s in [x.strip() for x in a.id_strings.split(",") if x.strip()]:
        ids.append(("id_" + s, re.compile(re.escape(s))))
    return phone, ids


def merged_lines(items, gap):
    """Join boxes on the same text line (|center dy| <= 0.6*line height, horizontal gap <= gap px)
    so a number split across boxes ("182" / "****" / "1576") is still tested as one string."""
    its = []
    for it in items:
        x0, y0, x1, y1 = bbox(it["box"])
        its.append((x0, y0, x1, y1, it["text"]))
    its.sort(key=lambda t: ((t[1] + t[3]) / 2.0, t[0]))
    used = [False] * len(its)
    out = []
    for i in range(len(its)):
        if used[i]:
            continue
        x0, y0, x1, y1, t = its[i]
        cy, lh = (y0 + y1) / 2.0, y1 - y0
        used[i] = True
        line = [(x0, x1, t)]
        changed = True
        while changed:
            changed = False
            lx0 = min(q[0] for q in line)
            lx1 = max(q[1] for q in line)
            for k in range(len(its)):
                if used[k]:
                    continue
                a0, b0, a1, b1, tt = its[k]
                if abs((b0 + b1) / 2.0 - cy) <= 0.6 * max(lh, b1 - b0) \
                        and a0 <= lx1 + gap and a1 >= lx0 - gap:
                    line.append((a0, a1, tt))
                    used[k] = True
                    changed = True
        if len(line) > 1:
            line.sort()
            out.append(" ".join(q[2] for q in line))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="redact/ocr_verify")
    ap.add_argument("--plan", default="plan/cut_plan.json")
    ap.add_argument("--windows", required=True,
                    help="sensitive windows a:b,c:d (source frame idx, a inclusive, b exclusive)")
    ap.add_argument("--phone-digits", default="",
                    help="comma separated literal digit runs that must never appear (e.g. 182,1576)")
    ap.add_argument("--id-strings", default="",
                    help="comma separated literal ID digit runs (e.g. 2649182,649182,49182)")
    ap.add_argument("--benign", default="备案号,ICP,Copyright",
                    help="substrings that make a 5+ digit item benign for the INFO count")
    ap.add_argument("--merge-gap", type=float, default=80.0)
    ap.add_argument("--out", default="redact/verify_report.txt")
    a = ap.parse_args()
    phone, ids = build_patterns(a)
    benign = [x.strip() for x in a.benign.split(",") if x.strip()]
    anyd = re.compile(r"\d{5,}")
    wins = []
    for part in a.windows.split(","):
        s, e = part.split(":")
        wins.append((int(s), int(e)))
    plan = json.load(open(a.plan, encoding="utf-8"))
    kept = set()
    for s in plan["segments"]:
        kept.update(range(s["f0"], s["f1"]))
    files = sorted(glob.glob(os.path.join(a.dir, "s*.json")))
    lines = []
    n_phone = n_id = n_dig = n_merge = 0
    covered = {}
    for fp in files:
        j = json.load(open(fp, encoding="utf-8"))
        f = j["frame"]
        if f not in kept:
            continue
        covered[f] = 0
        for it in j["items"]:
            t = it["text"]
            tags = [n for n, rx in phone if rx.search(t)]
            itags = [n for n, rx in ids if rx.search(t)]
            if tags:
                n_phone += 1
                lines.append("PHONE HIT f%05d %r %s %s" % (f, t, tags, bbox(it["box"])))
            if itags:
                n_id += 1
                lines.append("ID HIT f%05d %r %s %s" % (f, t, itags, bbox(it["box"])))
            if anyd.search(t) and not any(b in t for b in benign):
                n_dig += 1
                lines.append("ANY-DIGIT f%05d %r %s" % (f, t, bbox(it["box"])))
        for ln in merged_lines(j["items"], a.merge_gap):
            m_tags = [n for n, rx in phone if rx.search(ln)]
            m_itags = [n for n, rx in ids if rx.search(ln)]
            if m_tags:
                n_merge += 1
                lines.append("MERGED PHONE HIT f%05d %r %s" % (f, ln, m_tags))
            if m_itags:
                n_merge += 1
                lines.append("MERGED ID HIT f%05d %r %s" % (f, ln, m_itags))
    exp = [f for f in sorted(kept) if any(s <= f < e for s, e in wins)]
    missing = [f for f in exp if f not in covered]
    hdr = [
        "files=%d kept_covered=%d expected=%d missing=%d" % (len(files), len(covered), len(exp), len(missing)),
        "PHONE_HITS=%d ID_HITS=%d MERGED_HITS=%d ANY_DIGIT_OTHER=%d (INFO only: status bar / ICP / 10086 etc.)"
        % (n_phone, n_id, n_merge, n_dig),
    ]
    if missing:
        hdr.append("MISSING: %s" % missing[:50])
    for h in hdr:
        print(h)
    for l in lines[:60]:
        print("  " + l)
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        open(a.out, "w", encoding="utf-8").write("\n".join(hdr + lines) + "\n")
    ok = (n_phone == 0 and n_id == 0 and n_merge == 0 and not missing)
    print("VERIFY", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
