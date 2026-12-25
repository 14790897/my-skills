# -*- coding: utf-8 -*-
"""Frame-exact split render: encode each kept interval separately, concatenate
video with the concat demuxer and audio as PCM, burn ASS, then mux AAC.

  python render_split.py --segments plan/segments.q.json --src in.mp4 --out out.mp4 \
         --ass plan/edited.ass --workers 2

Why: a single trim+concat filter pass adds a few ms per interval and a
per-segment AAC concat adds ~25 ms per interval. Splitting video and PCM avoids
both, so the output duration matches the plan and subtitles do not need a
global scale.

NVENC occasionally fails on one interval; each interval is retried --retries
times (plus the first attempt) with ffmpeg stderr printed. Use --cpu when OBS
is holding the encoder.
"""
import argparse
import json
import os
import shutil
import subprocess
import tempfile
import time
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--segments", required=True)
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ass", default=None)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--crf", default="20")
    ap.add_argument("--maxrate", default="20M")
    ap.add_argument("--preset", default="p4")
    ap.add_argument("--cpu", action="store_true")
    ap.add_argument("--audio-rate", type=int, default=48000)
    ap.add_argument("--audio-channels", type=int, default=2)
    args = ap.parse_args()

    segs = json.load(open(args.segments, encoding="utf-8"))["intervals"]
    tmp = tempfile.mkdtemp(prefix="cutav_")
    print("segments", len(segs), "tmp", tmp, flush=True)

    def vcodec_args():
        # -bf 0: no B-frames -> first video DTS/PTS = 0 and video elst media_time = 0,
        # so players that ignore edit lists cannot show the picture 0.1 s early (A/V sync).
        if args.cpu:
            return ["-c:v", "libx264", "-preset", "veryfast", "-crf", args.crf, "-threads", "8", "-bf", "0"]
        return ["-c:v", "h264_nvenc", "-preset", args.preset, "-rc", "vbr",
                "-cq", args.crf, "-b:v", "0", "-maxrate", args.maxrate, "-bufsize", "40M", "-bf", "0"]

    def encode_one(i, a, b):
        vid = os.path.join(tmp, "v_%04d.mp4" % i)
        aud = os.path.join(tmp, "a_%04d.wav" % i)
        cmd = ["ffmpeg", "-y", "-v", "error", "-ss", "%.6f" % a, "-to", "%.6f" % b,
               "-i", args.src, "-map", "0:v:0"] + vcodec_args() + \
              ["-pix_fmt", "yuv420p", "-an", vid,
               "-map", "0:a:0", "-vn", "-ac", str(args.audio_channels),
               "-ar", str(args.audio_rate), "-c:a", "pcm_s16le", aud]
        last = ""
        for attempt in range(args.retries + 1):
            p = subprocess.run(cmd, capture_output=True, text=True,
                               creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS
                               if os.name == "nt" else 0)
            if p.returncode == 0:
                return i, vid, aud
            last = (p.stderr or "").strip().splitlines()[-6:]
            print("segment %d attempt %d failed: %s" % (
                i, attempt + 1, " | ".join(last)), flush=True)
            time.sleep(0.5 * (attempt + 1))
        raise RuntimeError("segment %d failed: %s" % (i, last))

    try:
        parts = [None] * len(segs)
        wavs = [None] * len(segs)
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = [ex.submit(encode_one, i, a, b) for i, (a, b) in enumerate(segs)]
            done = 0
            for f in as_completed(futs):
                i, vid, aud = f.result()
                parts[i] = vid
                wavs[i] = aud
                done += 1
                if done % 20 == 0 or done == len(segs):
                    print("encoded %d/%d" % (done, len(segs)), flush=True)

        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w", encoding="utf-8") as f:
            for p in parts:
                safe = p.replace("\\", "/").replace("'", "'\\''")
                f.write("file '%s'\n" % safe)
        video = os.path.join(tmp, "video.mp4")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst,
                        "-c", "copy", "-movflags", "+faststart", video], check=True)
        print("video concat", os.path.getsize(video), flush=True)

        audio = os.path.join(tmp, "audio.wav")
        with wave.open(audio, "wb") as out:
            params = None
            for p in wavs:
                with wave.open(p, "rb") as w:
                    if params is None:
                        params = w.getparams()
                        out.setparams(params)
                    elif (w.getnchannels(), w.getsampwidth(), w.getframerate()) != \
                            (params.nchannels, params.sampwidth, params.framerate):
                        raise RuntimeError("wav params mismatch at " + p)
                    out.writeframes(w.readframes(w.getnframes()))
        print("audio concat", os.path.getsize(audio), flush=True)

        if args.ass:
            esc = args.ass.replace("\\", "/").replace(":", "\\:")
            burned = os.path.join(tmp, "burned.mp4")
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", video,
                            "-vf", "ass='%s'" % esc, "-an", "-movflags", "+faststart"]
                           + vcodec_args() + ["-pix_fmt", "yuv420p", burned], check=True)
        else:
            burned = video

        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", burned, "-i", audio,
                        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                        "-c:a", "aac", "-b:a", "192k", "-ar", str(args.audio_rate),
                        "-ac", str(args.audio_channels), "-movflags", "+faststart", args.out],
                       check=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("done", args.out, os.path.getsize(args.out))


if __name__ == "__main__":
    main()
