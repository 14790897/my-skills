# -*- coding: utf-8 -*-
"""SRT -> ASS with a 4K-friendly Chinese subtitle style.

  python srt2ass.py plan/edited.srt plan/edited.ass
  python srt2ass.py in.srt out.ass --size 72 --margin-v 180 --font "Microsoft YaHei"
  python srt2ass.py in.srt out.ass --preset camera-right

Defaults match 3840x2160: 120 px font (72 proved too small on 4K screen
recordings), 5 px outline, bottom-centre, MarginV 180 (clears most
screen-recording UI such as docked chat panels). --preset camera-right
switches to 108 px bold, outline 6, shadow 2, still bottom-centre
(Alignment 2, margins 160/160) for recordings with a camera bubble in the
bottom-right: centred lines stay clear of the bubble because the longest
21-character line reaches well short of the right edge.
"""
import argparse, io, re, sys


def parse_srt(path):
    txt = io.open(path, encoding="utf-8-sig", errors="replace").read().replace("\r\n", "\n")
    cues = []
    for block in re.split(r"\n\s*\n", txt.strip()):
        lines = block.split("\n")
        idx = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if idx is None:
            continue
        text = [l.strip() for l in lines[idx + 1:] if l.strip()]
        if text:
            cues.append((lines[idx], "\\N".join(text)))
    return cues


def to_ass_ts(x):
    # ASS uses H:MM:SS.cc (centiseconds), not SRT's 3-digit milliseconds.
    # Writing .680 makes libass read 680 cs = 6.8 s. Truncate to 2 digits, but
    # carry a rounded 100 cs into the seconds field.
    h, m, rest = x.strip().split(":")
    s, frac = re.split(r"[,.]", rest)
    ms = int(frac.ljust(3, "0")[:3])
    cs = int(round(ms / 10.0))
    si = int(s)
    if cs >= 100:
        si += 1
        cs -= 100
    return "%d:%02d:%02d.%02d" % (int(h), int(m), si, cs)


def wrap_text(text, max_chars):
    """按标点就近断行：每行 <= max_chars 字，返回用 \\N 连接的多行。"""
    parts = []
    for line in text.split("\\N"):
        rest = line
        while len(rest) > max_chars:
            cands = [i + 1 for i, c in enumerate(rest[:max_chars])
                     if c in "，。！？；：、,.!?;:"]
            p = max(cands) if cands else max_chars
            parts.append(rest[:p])
            rest = rest[p:]
        parts.append(rest)
    return "\\N".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("srt")
    ap.add_argument("ass")
    ap.add_argument("--font", default="Microsoft YaHei")
    ap.add_argument("--size", type=int, default=120)
    ap.add_argument("--margin-v", type=int, default=180)
    ap.add_argument("--margin-l", type=int, default=160)
    ap.add_argument("--margin-r", type=int, default=160)
    ap.add_argument("--outline", type=int, default=5)
    ap.add_argument("--shadow", type=int, default=2)
    ap.add_argument("--align", type=int, default=2, help="ASS alignment (2 bottom-centre, 1 bottom-left)")
    ap.add_argument("--max-line", type=int, default=21,
                    help="每行最多字数，超过按标点断成多行（0 = 不换行）")
    ap.add_argument("--preset", choices=["generic", "camera-right"], default="generic",
                    help="camera-right overrides style flags for a bottom-right camera bubble")
    ap.add_argument("--play-res", default="3840x2160")
    args = ap.parse_args()
    if args.preset == "camera-right":
        args.size, args.outline, args.shadow = 108, 6, 2
        args.align, args.margin_l, args.margin_r, args.margin_v = 2, 160, 160, 180

    prx, pry = args.play_res.lower().split("x")
    header = (
        "[Script Info]\nScriptType: v4.00+\n"
        "PlayResX: %s\nPlayResY: %s\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: CN,%s,%d,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,"
        "1,%d,%d,%d,%d,%d,%d,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        % (prx, pry, args.font, args.size, args.outline, args.shadow,
           args.align, args.margin_l, args.margin_r, args.margin_v)
    )

    cues = parse_srt(args.srt)
    with io.open(args.ass, "w", encoding="utf-8") as f:
        f.write(header)
        for timing, text in cues:
            a, b = [x.strip() for x in timing.split("-->")]
            if args.max_line > 0:
                text = wrap_text(text, args.max_line)
            f.write("Dialogue: 0,%s,%s,CN,,0,0,0,,%s\n" % (to_ass_ts(a), to_ass_ts(b), text))
    print("wrote", args.ass, len(cues), "cues")


if __name__ == "__main__":
    main()
