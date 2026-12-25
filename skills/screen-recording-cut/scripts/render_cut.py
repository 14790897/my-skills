# -*- coding: utf-8 -*-
"""Cut and concatenate a source video according to segments.json, optionally
burning an ASS subtitle track.

  python render_cut.py --segments plan/segments.json --src in.mp4 --out out.mp4 \
         --ass plan/edited.ass --cpu

Encoder choice: NVENC by default; --cpu for libx264 at below-normal priority
(use it when OBS is recording on the same single hardware encoder).

Always render to a fresh output name. A stale ffmpeg writing the same path in
parallel corrupts the file (tens of thousands of NAL errors).
"""
import argparse, json, os, subprocess, sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--segments", required=True)
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ass", default=None, help="burn this ASS file")
    ap.add_argument("--srt", default=None, help="burn this SRT (no styling control)")
    ap.add_argument("--cpu", action="store_true", help="libx264 instead of NVENC")
    ap.add_argument("--preview", action="store_true", help="720p, fast")
    ap.add_argument("--crf", default="18")
    ap.add_argument("--maxrate", default="25M")
    args = ap.parse_args()

    segs = json.load(open(args.segments, encoding="utf-8"))["intervals"]
    parts = []
    for i, (a, b) in enumerate(segs):
        parts.append("[0:v]trim=start=%.3f:end=%.3f,setpts=PTS-STARTPTS[v%d]" % (a, b, i))
        parts.append("[0:a]atrim=start=%.3f:end=%.3f,asetpts=PTS-STARTPTS[a%d]" % (a, b, i))
    parts.append("".join("[v%d][a%d]" % (i, i) for i in range(len(segs)))
                 + "concat=n=%d:v=1:a=1[vc][ac]" % len(segs))

    vout = "[vc]"
    for opt, tag in ((args.ass, "ass"), (args.srt, "subtitles")):
        if opt:
            esc = opt.replace("\\", "/").replace(":", "\\:")
            parts.append("[vc]%s='%s'[vs]" % (tag, esc))
            vout = "[vs]"

    filt = ";".join(parts)
    filtfile = args.out + ".filter.txt"
    open(filtfile, "w", encoding="utf-8").write(filt)

    cmd = ["ffmpeg", "-y", "-hide_banner", "-stats", "-i", args.src,
           "-filter_complex_script", filtfile, "-map", vout, "-map", "[ac]"]
    if args.preview:
        cmd += ["-s", "1280x720"]
    if args.cpu:
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", args.crf,
                "-threads", "8", "-pix_fmt", "yuv420p", "-bf", "0"]
    else:
        cmd += ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21",
                "-b:v", "0", "-maxrate", args.maxrate, "-bufsize", "50M",
                "-pix_fmt", "yuv420p", "-bf", "0"]
    cmd += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", args.out]

    print("intervals %d, encoder %s" % (len(segs), "libx264" if args.cpu else "nvenc"))
    flags = subprocess.BELOW_NORMAL_PRIORITY_CLASS if (args.cpu and os.name == "nt") else 0
    subprocess.run(cmd, check=True, creationflags=flags)
    print("done", args.out, os.path.getsize(args.out))


if __name__ == "__main__":
    main()
