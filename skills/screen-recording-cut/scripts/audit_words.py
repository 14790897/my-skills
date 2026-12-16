# -*- coding: utf-8 -*-
"""Word-level completeness audit for a speech-driven cut.

For every gap between kept intervals (>= --min-gap), transcribe the gap edges
with faster-whisper word timestamps and report words whose coverage by
segments.json is below --min-cov. These are candidates for add-back.

  python audit_words.py --src in.mp4 --segments plan/segments.json --out audit.json --rms

Whisper stretches a word across a pause; --rms prints a 50 ms RMS profile so
those false positives can be rejected (all < -70 dB = silence, do not add).

Requires faster-whisper (CUDA recommended) and ffmpeg on PATH.
"""
import argparse
import glob
import json
import os
import re
import site
import subprocess
import tempfile

import numpy as np

BLOCK_DEFAULT = ("谢谢|謝謝|中文字幕|点赞|订阅|转发|打赏|明镜|点点栏目|感谢观看|"
                 "李宗盛|響鐘|下期再见|放入冰箱|请不吝|字幕由|请勿模仿|关注我|"
                 "冰箱|冷藏|MING|PAO|CANADA|TORONTO")


def add_cuda_dlls():
    if os.name != "nt":
        return
    for sp in site.getsitepackages():
        for d in glob.glob(os.path.join(sp, "nvidia", "*", "bin")):
            try:
                os.add_dll_directory(d)
            except OSError:
                pass
            os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--segments", required=True)
    ap.add_argument("--out", default="audit_words.json")
    ap.add_argument("--model", default="large-v3")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--compute-type", default="float16")
    ap.add_argument("--language", default="zh")
    ap.add_argument("--prompt", default="")
    ap.add_argument("--min-gap", type=float, default=0.8)
    ap.add_argument("--min-cov", type=float, default=0.5)
    ap.add_argument("--boost", type=float, default=12.0)
    ap.add_argument("--edge", type=float, default=0.6)
    ap.add_argument("--tail", type=float, default=1.2)
    ap.add_argument("--long-gap", type=float, default=30.0)
    ap.add_argument("--max-clip", type=float, default=31.2)
    ap.add_argument("--rms", action="store_true")
    ap.add_argument("--block", default=BLOCK_DEFAULT)
    args = ap.parse_args()

    plan = json.load(open(args.segments, encoding="utf-8"))["intervals"]

    def coverage(a, b):
        if b <= a:
            return 0.0
        return sum(max(0.0, min(b, y) - max(a, x)) for x, y in plan) / (b - a)

    gaps = [(plan[i][1], plan[i + 1][0]) for i in range(len(plan) - 1)
            if plan[i + 1][0] - plan[i][1] >= args.min_gap]
    print("gaps to audit:", len(gaps), flush=True)

    add_cuda_dlls()
    from faster_whisper import WhisperModel
    model = WhisperModel(args.model, device=args.device, compute_type=args.compute_type)
    block = re.compile(args.block)

    def pcm(a, b):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "%.4f" % a, "-t", "%.4f" % (b - a),
                              "-i", args.src, "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                             capture_output=True).stdout
        return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0

    flags, seen = [], set()
    with tempfile.TemporaryDirectory() as tmp:
        wav = os.path.join(tmp, "audit.wav")
        for a, b in gaps:
            start = max(0.0, a - args.edge)
            parts = [(start, min(b + args.tail, start + args.max_clip))]
            if b - a > args.long_gap:
                start = max(0.0, b - max(0.0, args.max_clip - args.tail))
                parts.append((start, min(b + args.tail, start + args.max_clip)))
            for pa, pb in parts:
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "%.4f" % pa,
                                "-t", "%.4f" % (pb - pa), "-i", args.src,
                                "-af", "volume=%.1fdB" % args.boost,
                                "-ac", "1", "-ar", "16000", wav], check=True)
                segs, _ = model.transcribe(wav, language=args.language, beam_size=5,
                                           condition_on_previous_text=False, vad_filter=False,
                                           no_speech_threshold=1.0, word_timestamps=True,
                                           initial_prompt=args.prompt or None)
                for s in segs:
                    if block.search(s.text) or s.no_speech_prob > 0.75:
                        continue
                    for w in (s.words or []):
                        word = w.word.strip()
                        ws, we = pa + w.start, pa + w.end
                        if not word or we - ws < 0.08:
                            continue
                        c = coverage(ws, we)
                        if c >= args.min_cov:
                            continue
                        key = (round(ws, 1), word)
                        if key in seen:
                            continue
                        seen.add(key)
                        flags.append({"gap": [round(a, 2), round(b, 2)],
                                      "s": round(ws, 2), "e": round(we, 2),
                                      "cov": round(c, 2), "w": word,
                                      "seg": s.text.strip()})

    json.dump(flags, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("flagged words:", len(flags))
    for f in flags:
        print("%.2f-%.2f cov %3.0f%% %-8s | %s" % (
            f["s"], f["e"], 100 * f["cov"], f["w"], f["seg"][:50]))
        if args.rms:
            a = max(0.0, f["s"] - 0.3)
            b = f["e"] + 0.3
            x = pcm(a, b)
            hop = 800
            fr = len(x) // hop
            if fr:
                db = 20 * np.log10(np.sqrt((x[:fr * hop].reshape(fr, hop) ** 2).mean(axis=1)) + 1e-12)
                print("    rms: min %.0f  median %.0f  max %.0f dB" % (
                    db.min(), np.median(db), db.max()))
    print("wrote", args.out)


if __name__ == "__main__":
    main()
