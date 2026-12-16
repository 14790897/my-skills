# -*- coding: utf-8 -*-
"""Report subtitle blank time and whether each gap contains speech.

Use it after retiming/gap-closing to answer "字幕空隙太大":
blank total, blank-with-speech and the largest gaps, with the neighbouring
cue texts so you can judge each one.
"""
import argparse
import io
import re
import wave

import numpy as np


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
        cues.append((a, b, "\n".join(ls[ti + 1:]).strip("\n")))
    return cues


class Energy:
    def __init__(self, wav_path):
        with wave.open(wav_path, "rb") as w:
            assert w.getsampwidth() == 2 and w.getnchannels() == 1
            self.sr = w.getframerate()
            raw = w.readframes(w.getnframes())
        self.x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        self.hop = int(0.02 * self.sr)

    def speech_fraction(self, a, b, thr):
        i0 = max(0, int(a * self.sr))
        i1 = min(len(self.x), int(b * self.sr))
        if i1 <= i0:
            return 0.0
        n = (i1 - i0) // self.hop
        if n <= 0:
            return 0.0
        seg = self.x[i0:i0 + n * self.hop].reshape(n, self.hop)
        rms = np.sqrt((seg * seg).mean(axis=1))
        db = 20 * np.log10(np.maximum(rms, 1e-9))
        return float((db > thr).mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--srt", required=True)
    ap.add_argument("--wav", default=None,
                    help="16k mono wav of the same cut; enables speech fraction")
    ap.add_argument("--thr", type=float, default=-45.0)
    ap.add_argument("--big", type=float, default=0.6)
    a = ap.parse_args()

    cues = parse_srt(a.srt)
    E = Energy(a.wav) if a.wav else None

    gaps = []
    for i in range(len(cues) - 1):
        g0, g1 = cues[i][1], cues[i + 1][0]
        if g1 - g0 > 0.05:
            frac = E.speech_fraction(g0, g1, a.thr) if E else None
            gaps.append((i, g0, g1, g1 - g0, frac))

    if E:
        print("cues %d, gaps>%.2fs %d, with speech>50%% %d"
              % (len(cues), a.big, sum(1 for g in gaps if g[3] > a.big),
                 sum(1 for g in gaps if g[3] > a.big and g[4] > 0.5)))
        print("blank total %.1fs; blank-with-speech %.1fs"
              % (sum(g[3] for g in gaps), sum(g[3] for g in gaps if g[4] > 0.5)))
    else:
        print("cues %d, gaps>%.2fs %d" % (len(cues), a.big,
                                          sum(1 for g in gaps if g[3] > a.big)))
        print("blank total %.1fs" % sum(g[3] for g in gaps))

    print("\nlargest gaps with speech:")
    shown = 0
    for i, g0, g1, d, f in sorted(gaps, key=lambda g: -g[3]):
        if E and f is None or (E and f <= 0.5):
            continue
        if E and d <= 0.05:
            continue
        print("#%3d->%3d  %7.2f-%7.2f  %5.2fs  speech %s  |%s| -> |%s|"
              % (i + 1, i + 2, g0, g1, d,
                 ("%3.0f%%" % (f * 100)) if E else "?",
                 cues[i][2].replace("\n", "/")[-22:],
                 cues[i + 1][2].replace("\n", "/")[:22]))
        shown += 1
        if shown >= 12:
            break

    print("\nlargest blank-only gaps:")
    shown = 0
    for i, g0, g1, d, f in sorted(gaps, key=lambda g: -g[3]):
        if E and f is not None and f > 0.5:
            continue
        print("#%3d->%3d  %7.2f-%7.2f  %5.2fs  speech %s  |%s| -> |%s|"
              % (i + 1, i + 2, g0, g1, d,
                 ("%3.0f%%" % (f * 100)) if E else "?",
                 cues[i][2].replace("\n", "/")[-22:],
                 cues[i + 1][2].replace("\n", "/")[:22]))
        shown += 1
        if shown >= 8:
            break


if __name__ == "__main__":
    main()
