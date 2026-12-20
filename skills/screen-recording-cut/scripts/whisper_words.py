#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Short-clip Whisper large-v3 arbitration with word timestamps (gate helper, SKILL 4.3.2).

Only for SHORT windows (a few seconds): boosting a doubtful spot by +12~20 dB
(e.g. a soft sentence-final 了, a breath-like blob between two words) and
checking whether Whisper hears a character there. Never use for long audio.

  python scripts/whisper_words.py --wav asr/source_16k.wav --clips clips.txt --gain-db 20 `
      --prompt "以下是《红楼梦》讲解：林黛玉、薛宝钗、贾宝玉。"

clips.txt lines:  tag a b   or   [tag with spaces] a b   (seconds in the wav).
The wav MUST be 16 kHz mono 16-bit (faster-whisper assumes 16 kHz; the script
refuses other rates instead of silently transcribing at the wrong speed).
Each clip is padded with 0.3 s silence on both sides; printed word times are
relative to the clip start (padding already subtracted).

Windows note: ctranslate2 loads cublas/cudnn lazily by name and fails with
"Library cublas64_12.dll is not found" unless the nvidia/*/bin directories of
site-packages are added AND the DLLs are preloaded with ctypes.WinDLL before
importing faster_whisper — handled below automatically.
"""
import argparse
import ctypes
import os
import re
import site
import sys
import wave

import numpy as np


def preload_cuda_dlls(verbose=False):
    if os.name != "nt":
        return []
    roots = []
    try:
        roots += list(site.getsitepackages())
    except Exception:
        pass
    try:
        roots.append(site.getusersitepackages())
    except Exception:
        pass
    roots.append(os.path.join(sys.prefix, "Lib", "site-packages"))
    seen = set()
    loaded = []
    for root in roots:
        for sub, dlls in (("cublas", ("cublasLt64_12.dll", "cublas64_12.dll")),
                          ("cudnn", ("cudnn64_9.dll",)),
                          ("cuda_nvrtc", ()),
                          ("cuda_runtime", ("cudart64_12.dll",))):
            d = os.path.join(root, "nvidia", sub, "bin")
            if not os.path.isdir(d) or d in seen:
                continue
            seen.add(d)
            try:
                os.add_dll_directory(d)
            except Exception:
                pass
            for dll in dlls:
                f = os.path.join(d, dll)
                if os.path.isfile(f):
                    try:
                        ctypes.WinDLL(f)
                        loaded.append(f)
                    except Exception as e:
                        if verbose:
                            print("preload failed:", f, e, file=sys.stderr)
    return loaded


def ensure_dlls_on_path():
    """Also prepend nvidia/*/bin to PATH (older ctranslate2 builds search PATH)."""
    dirs = [os.path.dirname(p) for p in preload_cuda_dlls()]
    if dirs:
        os.environ["PATH"] = os.pathsep.join(dirs) + os.pathsep + os.environ.get("PATH", "")


CLIP_RE = re.compile(r"^\s*(?:\[([^\]]+)\]|(\S+))\s+(\S+)\s+(\S+)\s*$")


def read_clips(path):
    clips = []
    with open(path, encoding="utf-8-sig") as f:
        for lineno, line in enumerate(f, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            m = CLIP_RE.match(s)
            if not m:
                raise SystemExit("%s:%d: bad clip line %r (expected: tag a b, or [tag] a b)" % (path, lineno, s))
            try:
                a, b = float(m.group(3)), float(m.group(4))
            except ValueError:
                raise SystemExit("%s:%d: clip times must be numbers: %r" % (path, lineno, s))
            clips.append((m.group(1) or m.group(2), a, b))
    if not clips:
        raise SystemExit("%s: no clips" % path)
    return clips


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--wav", required=True, help="16k mono 16-bit wav")
    ap.add_argument("--clips", required=True, help="file with lines: tag a b")
    ap.add_argument("--gain-db", type=float, default=0.0,
                    help="boost before ASR (tanh soft-clip, default 0 = off; try 12~20)")
    ap.add_argument("--model", default="large-v3")
    ap.add_argument("--device", default="cuda", help="cuda | cpu")
    ap.add_argument("--compute-type", default="", help="default float16 on cuda, int8 on cpu")
    ap.add_argument("--prompt", default="", help="initial_prompt (context: names / chapter titles)")
    ap.add_argument("--pad", type=float, default=0.3, help="silence padding each side (s)")
    ap.add_argument("--no-words", action="store_true", help="print only segment text")
    args = ap.parse_args()

    ensure_dlls_on_path()
    from faster_whisper import WhisperModel

    w = wave.open(args.wav, "rb")
    sr = w.getframerate()
    if w.getsampwidth() != 2:
        raise SystemExit("need 16-bit wav")
    if sr != 16000:
        raise SystemExit("need 16 kHz wav, got %d Hz (extract: ffmpeg -i in.mp4 -vn -ac 1 -ar 16000 out.wav)" % sr)
    ch = w.getnchannels()
    raw = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    w.close()
    if ch > 1:
        raw = raw.reshape(-1, ch).mean(axis=1)
    dur = len(raw) / float(sr)
    clips = read_clips(args.clips)
    for tag, a, b in clips:
        if not (0.0 <= a < b <= dur + 1e-6):
            raise SystemExit("clip [%s] %.2f-%.2f: need 0 <= a < b <= %.2f s (wav length)" % (tag, a, b, dur))
    if args.gain_db:
        raw = np.tanh(raw * (10 ** (args.gain_db / 20.0)))

    ct = args.compute_type or ("float16" if args.device.startswith("cuda") else "int8")
    model = WhisperModel(args.model, device=args.device, compute_type=ct, download_root=None)
    for tag, a, b in clips:
        seg = raw[int(round(a * sr)): int(round(b * sr))].copy()
        pad = np.zeros(int(args.pad * sr), dtype=np.float32)
        seg = np.concatenate([pad, seg, pad])
        segs, _info = model.transcribe(
            seg, language="zh", beam_size=5, vad_filter=False, word_timestamps=not args.no_words,
            no_speech_threshold=1.0, condition_on_previous_text=False,
            initial_prompt=args.prompt or None, temperature=0.0,
        )
        for s in segs:
            print("[%s] %.2f-%.2f: %s" % (tag, a, b, s.text.strip()), flush=True)
            if not args.no_words:
                for wd in (s.words or []):
                    print("    %-8s %6.2f-%6.2f  p=%.2f" % (wd.word.strip(), wd.start - args.pad, wd.end - args.pad, wd.probability),
                          flush=True)


if __name__ == "__main__":
    main()
