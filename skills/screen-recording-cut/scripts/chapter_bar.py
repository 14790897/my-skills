#!/usr/bin/env python3
"""底部章节进度条（三段式）生成器：输出一个可叠加在成片上的 ASS。

条带固定在画面底部：半透明黑底 + 三个按真实时长等比例的章节 +
当前章节标题金色高亮 + 章节金色下划线 + 顶部每秒前进的金色进度线。

用法：
  python chapter_bar.py --duration 1467.433 \
      --boundaries 503.20,1224.60 \
      --titles "起因 · 电视盒子自由度低|改造 · Linux板子+红外模块|成果 · Kodi 影音机" \
      --out chapters.ass

烧录（放在字幕之后、链尾）：
  [vc]ass='program_scaled.ass',ass='chapters.ass'[vs]
"""
import argparse
import io


def ts(x):
    x = max(0.0, x)
    h = int(x // 3600)
    m = int((x % 3600) // 60)
    s = x % 60
    return "%d:%02d:%05.2f" % (h, m, s)


def rect(x0, y0, x1, y1):
    return "m %d %d l %d %d %d %d %d %d" % (x0, y0, x1, y0, x1, y1, x0, y1)


def ass_color(rgb_hex):
    r = int(rgb_hex[0:2], 16)
    g = int(rgb_hex[2:4], 16)
    b = int(rgb_hex[4:6], 16)
    return "&H%02X%02X%02X&" % (b, g, r)


def build(duration, boundaries, titles, width, height, band, bottom_margin,
          font_size, fg_rgb, active_rgb, band_rgb, band_alpha, sep_alpha, out):
    edges = [0.0] + list(boundaries) + [duration]
    n = len(titles)
    assert len(edges) == n + 1, "boundaries 数量应为章节数-1"

    y0 = height - band - bottom_margin
    y1 = height - bottom_margin
    yprog0, yprog1 = y0, y0 + 6
    ytxt = y0 + 12
    yul0, yul1 = y1 - 8, y1 - 2
    gold = ass_color(active_rgb)
    white = ass_color(fg_rgb)
    band_c = ass_color(band_rgb)

    ex = [0]
    for i in range(1, len(edges)):
        ex.append(ex[-1] + round(width * (edges[i] - edges[i - 1]) / duration))
    ex[-1] = width
    cx = [(ex[i] + ex[i + 1]) // 2 for i in range(n)]

    lines = []
    lines.append("[Script Info]")
    lines.append("ScriptType: v4.00+")
    lines.append("PlayResX: %d" % width)
    lines.append("PlayResY: %d" % height)
    lines.append("WrapStyle: 2")
    lines.append("ScaledBorderAndShadow: yes")
    lines.append("")
    lines.append("[V4+ Styles]")
    lines.append("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding")
    lines.append("Style: BarT,Microsoft YaHei,%d,%s,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,1,0,1,4,0,8,0,0,0,1" % (font_size, white))
    lines.append("Style: BarTA,Microsoft YaHei,%d,%s,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,1,0,1,4,0,8,0,0,0,1" % (font_size, gold))
    lines.append("Style: BarD,Microsoft YaHei,10,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1")
    lines.append("")
    lines.append("[Events]")
    lines.append("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text")

    D = "Dialogue: 0,%s,%s,%s,,0,0,0,,%s"

    lines.append(D % (ts(0), ts(duration), "BarD",
                      "{\\an7\\pos(0,0)\\p1\\c%s\\alpha&H%s&}%s{\\p0}" % (band_c, band_alpha, rect(0, y0, width, y1))))
    for x in ex[1:-1]:
        lines.append(D % (ts(0), ts(duration), "BarD",
                          "{\\an7\\pos(0,0)\\p1\\c%s\\alpha&H%s&}%s{\\p0}" % (white, sep_alpha, rect(x - 2, yprog1, x + 2, y1))))
    for i in range(n):
        lines.append(D % (ts(0), ts(duration), "BarT",
                          "{\\an8\\pos(%d,%d)}%s" % (cx[i], ytxt, titles[i])))
    for i in range(n):
        lines.append(D % (ts(edges[i]), ts(edges[i + 1]), "BarTA",
                          "{\\an8\\pos(%d,%d)}%s" % (cx[i], ytxt, titles[i])))
    for i in range(n):
        lines.append(D % (ts(edges[i]), ts(edges[i + 1]), "BarD",
                          "{\\an7\\pos(0,0)\\p1\\c%s\\alpha&H00&}%s{\\p0}" % (gold, rect(ex[i] + 10, yul0, ex[i + 1] - 10, yul1))))
    for i in range(1, int(duration) + 1):
        wpx = round(width * min(1.0, i / duration))
        lines.append(D % (ts(i - 1), ts(min(i, duration)), "BarD",
                          "{\\an7\\pos(0,0)\\p1\\c%s\\alpha&H00&}%s{\\p0}" % (gold, rect(0, yprog0, wpx, yprog1))))

    io.open(out, "w", encoding="utf-8-sig", newline="\n").write("\n".join(lines) + "\n")
    return sum(1 for ln in lines if ln.startswith("Dialogue:")), ex


def main():
    ap = argparse.ArgumentParser(description="生成底部章节进度条 ASS")
    ap.add_argument("--duration", type=float, required=True)
    ap.add_argument("--boundaries", required=True,
                    help="内部章节边界，逗号分隔（不含 0 和总长）")
    ap.add_argument("--titles", required=True, help="章节标题，竖线分隔")
    ap.add_argument("--width", type=int, default=3840)
    ap.add_argument("--height", type=int, default=2160)
    ap.add_argument("--band", type=int, default=96, help="条带高度 px")
    ap.add_argument("--bottom-margin", type=int, default=2)
    ap.add_argument("--font-size", type=int, default=60)
    ap.add_argument("--fg", default="FFFFFF", help="非当前章节标题色（通常白）")
    ap.add_argument("--active", default="FFD700", help="当前章节标题/下划线/进度线颜色，按片子主色配")
    ap.add_argument("--band-color", default="000000", help="条带底色")
    ap.add_argument("--band-alpha", default="66", help="条带透明度（ASS 十六进制，00 不透明）")
    ap.add_argument("--sep-alpha", default="80", help="章节分隔线透明度")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    boundaries = [float(x) for x in a.boundaries.split(",") if x.strip()]
    titles = [t.strip() for t in a.titles.split("|")]
    events, ex = build(a.duration, boundaries, titles, a.width, a.height,
                       a.band, a.bottom_margin, a.font_size, a.fg, a.active,
                       a.band_color, a.band_alpha, a.sep_alpha, a.out)
    print("wrote %s events=%d edges=%s" % (a.out, events, ex))


if __name__ == "__main__":
    main()
