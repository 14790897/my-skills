# -*- coding: utf-8 -*-
"""Full-file faster-whisper transcription with word timestamps (no filtering)."""
import argparse
import glob
import json
import os
import site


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
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="large-v3")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--compute-type", default="float16")
    ap.add_argument("--prompt", default="")
    args = ap.parse_args()

    add_cuda_dlls()
    from faster_whisper import WhisperModel
    model = WhisperModel(args.model, device=args.device,
                         compute_type=args.compute_type)
    segs, info = model.transcribe(
        args.src, language="zh", beam_size=5, vad_filter=False,
        no_speech_threshold=1.0, condition_on_previous_text=False,
        word_timestamps=True, initial_prompt=args.prompt or None)
    words = []
    texts = []
    for s in segs:
        texts.append(s.text.strip())
        for w in (s.words or []):
            words.append({"w": w.word.strip(), "s": round(w.start, 3),
                          "e": round(w.end, 3), "p": round(w.probability, 3)})
        print("[%7.2f-%7.2f] %s" % (s.start, s.end, s.text.strip()), flush=True)
    json.dump({"text": "".join(texts), "words": words},
              open(args.out, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("words", len(words), "->", args.out, flush=True)


if __name__ == "__main__":
    main()
