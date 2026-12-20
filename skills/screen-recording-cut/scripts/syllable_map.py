#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""30 ms RMS energy profile of a wav window with ASR char timings overlaid.

Adjudication helper for the listening gate (SKILL 4.3.2): count the energy
syllables between two anchors and compare with how many characters Nano /
Paraformer heard there. Also prints the blob count so "one more character than
syllables" (ASR multi-split) vs "one more syllable than characters" (a soft
syllable ASR missed) can be told apart.

Example:
  python scripts/syllable_map.py --wav chk/final_preview_16k.wav --a 101.0 --b 104.0 `
      --chars PF=chk/cut_para_final.json --chars NF=chk/cut_nano_final.json --label "cue 33"

JSON format: the JSON written by nano_transcribe.py (one ms timestamp per
non-punctuation char) or funasr_transcribe.py / raw Paraformer (one timestamp per
char, one per contiguous ASCII alnum run — the run's span is split evenly across
its chars). Punctuation is whatever the producers exclude: PUNCT below.
"""
import argparse
import json
import math
import os
import struct
import wave

PUNCT = set("，。！？；：、（）“”‘’,.!?;:() \n\r\t")


def rms_frames(wav_path, a, b, step):
    w = wave.open(wav_path, "rb")
    sr = w.getframerate()
    ch = w.getnchannels()
    sw = w.getsampwidth()
    out = []
    t = a
    while t < b - 1e-9:
        f0 = int(round(t * sr))
        n = int(round(step * sr))
        w.setpos(min(max(f0, 0), w.getnframes()))
        raw = w.readframes(n)
        if not raw:
            break
        if sw == 2:
            vals = struct.unpack("<%dh" % (len(raw) // 2), raw)
            vals = [v / 32768.0 for v in vals]
        elif sw == 1:
            vals = [(v - 128) / 128.0 for v in raw]
        elif sw == 4:
            vals = [v / 2147483648.0 for v in struct.unpack("<%di" % (len(raw) // 4), raw)]
        else:
            raise SystemExit("unsupported sample width %d (mono 16-bit recommended)" % sw)
        if ch > 1 and len(vals) >= ch:
            vals = vals[::ch]
        s = sum(v * v for v in vals) / max(1, len(vals))
        out.append((t, 10.0 * math.log10(s + 1e-12)))
        t += step
    w.close()
    return out


def asr_chars(path, a, b):
    """[(start_s, end_s, char)] whose midpoint falls in [a, b], plus an info string."""
    with open(path, encoding="utf-8-sig") as f:
        d = json.load(f)
    r = d[0] if isinstance(d, list) else d
    txt = r.get("text", "")
    ts = r.get("timestamp")
    if ts is None:
        if r.get("timestamps"):
            raise SystemExit("%s: raw Nano output (timestamps as dicts) is not supported; pass the "
                             "nano_transcribe.py JSON (text + timestamp ms pairs)" % path)
        ts = []
    units = []  # timestamp units: one per non-punct char, or per ASCII alnum run (Paraformer)
    i, n = 0, len(txt)
    while i < n:
        c = txt[i]
        if c in PUNCT:
            i += 1
            continue
        if ord(c) < 128 and c.isalnum():
            k = i
            while k < n and ord(txt[k]) < 128 and txt[k].isalnum():
                k += 1
            units.append(txt[i:k])
            i = k
        else:
            units.append(c)
            i += 1
    n_chars = sum(len(u) for u in units)
    if not ts:
        mode, seq = "none", []
    elif len(ts) == len(units):
        # Paraformer: 1 ts per char / ASCII run; "1:1" when there are no ASCII runs to split
        mode, seq = ("1:1" if len(units) == n_chars else "unit"), units
    elif len(ts) == n_chars:
        mode, seq = "char", list("".join(units))      # Nano: 1 ts per non-punct char
    elif len(ts) < len(units):
        mode, seq = "unit-prefix", units[:len(ts)]    # long-audio tail may miss timestamps
    else:
        raise SystemExit("%s: %d timestamps vs %d units / %d chars — cannot pair text with timestamps "
                         "(is this a nano_transcribe.py / funasr_transcribe.py JSON?)"
                         % (path, len(ts), len(units), n_chars))
    out = []
    for u, t in zip(seq, ts):
        s, e = t[0] / 1000.0, t[1] / 1000.0
        nu = len(u)
        for k, ch in enumerate(u):  # an ASCII run's span is split evenly across its chars
            cs = s + (e - s) * k / nu
            ce = s + (e - s) * (k + 1) / nu
            if a <= (cs + ce) / 2.0 <= b:
                out.append((cs, ce, ch))
    info = "%s: %d ts / %d units / %d chars, %s mode" % (os.path.basename(path), len(ts), len(units), n_chars, mode)
    if not ts:
        info += " (no timestamps)"
    elif len(seq) < len(units):
        info += " (%d tail units have no timestamp)" % (len(units) - len(seq))
    return out, info


def blobs(frames, step, syll_db, min_gap):
    """Group frames >= syll_db into blobs; merge blobs split by < min_gap seconds."""
    groups = []
    cur = None
    for t, db in frames:
        if db >= syll_db:
            if cur is None:
                cur = [t, t + step]
            else:
                cur[1] = t + step
        else:
            if cur is not None:
                groups.append(cur)
                cur = None
    if cur is not None:
        groups.append(cur)
    merged = []
    for g in groups:
        if merged and g[0] - merged[-1][1] < min_gap:
            merged[-1][1] = g[1]
        else:
            merged.append(g)
    return merged


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--wav", required=True, help="16k mono wav (e.g. chk/final_preview_16k.wav)")
    ap.add_argument("--a", type=float, required=True, help="window start (s)")
    ap.add_argument("--b", type=float, required=True, help="window end (s)")
    ap.add_argument("--step", type=float, default=0.03, help="frame step in seconds (default 0.03)")
    ap.add_argument("--chars", action="append", default=[], metavar="TAG=JSON",
                    help="ASR json to overlay; repeatable (first letter of TAG marks frames)")
    ap.add_argument("--label", default="", help="window label printed in the header")
    ap.add_argument("--floor", type=float, default=-70.0, help="dB mapped to the empty bar (default -70)")
    ap.add_argument("--db-per-char", type=float, default=1.5, help="dB per bar character (default 1.5)")
    ap.add_argument("--bar-width", type=int, default=46, help="max bar width in characters")
    ap.add_argument("--syll-db", type=float, default=-30.0,
                    help="energy threshold for syllable blobs (default -30 dB)")
    ap.add_argument("--min-gap", type=float, default=0.06,
                    help="blobs closer than this are merged (default 0.06 s)")
    ap.add_argument("--no-bar", action="store_true", help="print table without the ASCII bar")
    args = ap.parse_args()
    if args.b <= args.a:
        raise SystemExit("--b must be > --a")

    frames = rms_frames(args.wav, args.a, args.b, args.step)
    overlays = []
    for item in args.chars:
        if "=" not in item:
            raise SystemExit("--chars expects TAG=JSON, got %r" % item)
        tag, p = item.split("=", 1)
        cl, info = asr_chars(p, args.a, args.b)
        overlays.append((tag, cl, info))

    print("## %s %s  %.2f-%.2f  step %.0f ms" % (args.label, args.wav, args.a, args.b, args.step * 1000))
    for tag, cl, info in overlays:
        print("  %-6s %s" % (tag, " ".join("%s[%.2f-%.2f]" % (c, s, e) for s, e, c in cl)))
        print("         (%s)" % info)
    bl = blobs(frames, args.step, args.syll_db, args.min_gap)
    print("  energy blobs >= %.0f dB (gap >= %.2f s): %d  [%s]" % (
        args.syll_db, args.min_gap, len(bl), " ".join("%.2f-%.2f(%.2fs)" % (s, e, e - s) for s, e in bl)))
    for t, db in frames:
        marks = "".join(tag[0] for tag, cl, info in overlays for s, e, c in cl if s <= t + args.step / 2.0 <= e)
        line = "%8.3f %6.1f %-4s" % (t, db, marks)
        if not args.no_bar:
            n = int(round((db - args.floor) / args.db_per_char)) if db > args.floor else 0
            line += " " + "#" * max(0, min(args.bar_width, n))
        print(line)


if __name__ == "__main__":
    main()
