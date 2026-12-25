# -*- coding: utf-8 -*-
"""Render an arbitrary sequence of pieces taken from several source files.

pieces.json:
  {"pieces": [
     {"src": 0, "start": 0.0, "end": 631.2},
     {"src": 1, "start": 140.0, "end": 205.0},   # inserted take
     {"src": 0, "start": 631.2, "end": 1102.8}
  ]}

  python render_pieces.py --pieces pieces.json --inputs a.mp4 b.mp4 --out out.mp4 --ass sub.ass --cpu
"""
import argparse, json, os, subprocess

ap = argparse.ArgumentParser()
ap.add_argument("--pieces", required=True)
ap.add_argument("--inputs", nargs="+", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--ass", default=None)
ap.add_argument("--cpu", action="store_true")
ap.add_argument("--crf", default="18")
ap.add_argument("--gains", default=None,
                help="comma list of dB gains, one per input, applied before concat")
ap.add_argument("--piece-gains", default=None,
                help="json with a 'gains' list, one dB value per piece (overrides --gains)")
ap.add_argument("--master", default="loudnorm=I=-14:TP=-1:LRA=11,aresample=48000",
                help="master audio chain after concat ('' to disable)")
args = ap.parse_args()

gains = [float(x) for x in args.gains.split(",")] if args.gains else []
if gains and len(gains) != len(args.inputs):
    raise SystemExit("--gains needs one value per input (%d != %d)" % (len(gains), len(args.inputs)))

pieces = json.load(open(args.pieces, encoding="utf-8"))["pieces"]
pgains = json.load(open(args.piece_gains, encoding="utf-8"))["gains"] if args.piece_gains else []
if pgains and len(pgains) != len(pieces):
    raise SystemExit("--piece-gains has %d values for %d pieces" % (len(pgains), len(pieces)))
parts = []
labels = []
for i, p in enumerate(pieces):
    k = p["src"]
    parts.append("[%d:v]trim=start=%.3f:end=%.3f,setpts=PTS-STARTPTS[v%d]" % (k, p["start"], p["end"], i))
    g = pgains[i] if pgains else (gains[k] if gains else 0.0)
    again = ",volume=%.2fdB" % g if g else ""
    parts.append("[%d:a]atrim=start=%.3f:end=%.3f,asetpts=PTS-STARTPTS%s[a%d]"
                 % (k, p["start"], p["end"], again, i))
    labels.append("[v%d][a%d]" % (i, i))
parts.append("".join(labels) + "concat=n=%d:v=1:a=1[vc][ac0]" % len(pieces))

acout = "[ac0]"
if args.master:
    parts.append("[ac0]%s[ac]" % args.master)
    acout = "[ac]"

vout = "[vc]"
if args.ass:
    esc = args.ass.replace("\\", "/").replace(":", "\\:")
    parts.append("[vc]ass='%s'[vs]" % esc)
    vout = "[vs]"

filt = ";".join(parts)
filtfile = args.out + ".filter.txt"
open(filtfile, "w", encoding="utf-8").write(filt)

cmd = ["ffmpeg", "-y", "-hide_banner", "-stats"]
for f in args.inputs:
    cmd += ["-i", f]
cmd += ["-filter_complex_script", filtfile, "-map", vout, "-map", acout]
if args.cpu:
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", args.crf,
            "-threads", "8", "-pix_fmt", "yuv420p", "-bf", "0"]
else:
    cmd += ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21", "-b:v", "0",
            "-maxrate", "25M", "-bufsize", "50M", "-pix_fmt", "yuv420p", "-bf", "0"]
cmd += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", args.out]

print("pieces %d, encoder %s" % (len(pieces), "libx264" if args.cpu else "nvenc"))
flags = subprocess.BELOW_NORMAL_PRIORITY_CLASS if (args.cpu and os.name == "nt") else 0
subprocess.run(cmd, check=True, creationflags=flags)
print("done", args.out, os.path.getsize(args.out))
