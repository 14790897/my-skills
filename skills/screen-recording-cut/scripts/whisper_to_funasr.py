# -*- coding: utf-8 -*-
"""Convert whisper word-level JSON to FunASR-style text+char timestamps."""
import argparse
import json
import re

PUNCT = set("，。！？；：、（）“”‘’,.!?;:() \n\r\t…—")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    d = json.load(open(a.src, encoding="utf-8"))
    text = []
    ts = []
    for w in d["words"]:
        word = w["w"]
        chars = [c for c in word if c not in PUNCT]
        if not chars:
            continue
        dur = max(0.001, w["e"] - w["s"])
        n = len(chars)
        for k, c in enumerate(chars):
            text.append(c)
            ts.append([int(round((w["s"] + dur * k / n) * 1000)),
                       int(round((w["s"] + dur * (k + 1) / n) * 1000))])
    out = [{"key": "whisper", "text": "".join(text), "timestamp": ts}]
    json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False)
    print("chars", len(text), "->", a.out)


if __name__ == "__main__":
    main()
