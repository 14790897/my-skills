#!/usr/bin/env python3
"""Compile an LLM-designed motion-effects JSON into an ASS overlay layer.

Designed for a screen recording whose subtitles are already burned in.
All effects are drawn with libass on top; no video filtering beyond one ass pass.

Plan schema (one object per effect):
  {"id": 1, "cue": 12, "offset": 0.0, "duration": 3.0, "type": "pop_card",
   "text": "...", "subtext": "...", "anchor": "left-upper",
   "region": [x0, y0, x1, y1], "items": ["...", "..."], "note": "why"}

Supported types:
  pop_card | stamp | checklist | callout_box | arrow_label | compare |
  underline | chapter_flash
(progress bar is chapter_bar.py from the parent skill, not here.)

Usage:
  python compile_effects.py --srt dialogue_final.srt --plan kimi_plan.json \
      --out plan/effects.ass --manifest effects_manifest.json
"""
import argparse
import json
import math
import re
import sys

GOLD = "&H004AC9FF&"      # #FFC94A
WHITE = "&H00FFFFFF&"
MUTED = "&H00DFD2C7&"     # #C7D2DF
DIM = "&H00B8A593&"       # #93A5B8
RED = "&H005A5AE0&"       # #E05A5A
DARK = "&H33140E0A&"      # #0A0E14 @ 80% opacity
BLACK_OUT = "&H00101010&"


def parse_srt(path):
    with open(path, encoding="utf-8-sig") as f:
        text = f.read().replace("\r\n", "\n")
    cues = {}
    for b in re.split(r"\n\s*\n", text.strip()):
        lines = [l for l in b.split("\n") if l.strip()]
        if len(lines) < 3:
            continue

        def sec(s):
            s = s.strip().replace(",", ".")
            h, m, sec = s.split(":")
            return int(h) * 3600 + int(m) * 60 + float(sec)

        t0, t1 = lines[1].split("-->")
        cues[int(lines[0].strip())] = (sec(t0), sec(t1),
                                       " ".join(l.strip() for l in lines[2:]))
    return cues


def ass_time(t):
    t = max(0.0, t)
    cs = int(round(t * 100))
    h = cs // 360000
    cs -= h * 360000
    m = cs // 6000
    cs -= m * 6000
    s = cs // 100
    cs -= s * 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def textw(s, size):
    w = 0.0
    for ch in s:
        o = ord(ch)
        if o > 0x2E80:
            w += size * 1.02
        elif ch == " ":
            w += size * 0.30
        else:
            w += size * 0.56
    return w


def rrect(x0, y0, x1, y1, r):
    k = r * 0.5523
    return (
        f"m {x0 + r} {y0} l {x1 - r} {y0} "
        f"b {x1 - r + k} {y0} {x1} {y0 + r - k} {x1} {y0 + r} "
        f"l {x1} {y1 - r} "
        f"b {x1} {y1 - r + k} {x1 - r + k} {y1} {x1 - r} {y1} "
        f"l {x0 + r} {y1} "
        f"b {x0 + r - k} {y1} {x0} {y1 - r + k} {x0} {y1 - r} "
        f"l {x0} {y0 + r} "
        f"b {x0} {y0 + r - k} {x0 + r - k} {y0} {x0 + r} {y0}"
    )


def esc(s):
    return str(s).replace("{", "(").replace("}", ")")


class Builder:
    def __init__(self, width, height, font, safe_bottom_ratio):
        self.W = width
        self.H = height
        self.font = font
        self.safe_bottom = int(height * safe_bottom_ratio)
        self.events = []
        self.manifest = []

    # ---- low level -------------------------------------------------
    def add(self, layer, start, end, style, text, extra=""):
        # 10 fields: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
        self.events.append((start, layer,
                            f"Dialogue: 0,{ass_time(start)},{ass_time(end)},"
                            f"{style},,0,0,0,,{{{extra}}}{text}"))

    def raw_event(self, layer, start, end, style, body):
        self.events.append((start, layer,
                            f"Dialogue: 0,{ass_time(start)},{ass_time(end)},"
                            f"{style},,0,0,0,,{body}"))

    def emit_card(self, x0, y0, x1, y1, start, end, radius=26):
        path = rrect(x0, y0, x1, y1, radius)
        self.raw_event(5, start, end, "CardDraw",
                       "{\\p1\\pos(0,0)\\bord0\\1c" + DARK +
                       "\\fad(140,180)}" + path)
        self.raw_event(6, start, end, "CardBorder",
                       "{\\p1\\pos(0,0)\\bord3\\1a&HFF&\\3c" + GOLD +
                       "\\fad(140,180)}" + path)

    def anchor_pos(self, anchor, cw, ch):
        m = 140
        if anchor == "left-upper":
            return m, 300
        if anchor == "left-mid":
            return m, 900
        if anchor == "left-lower":
            return m, max(300, self.safe_bottom - ch)
        if anchor == "right-upper":
            return self.W - m - cw, 300
        if anchor == "right-mid":
            return self.W - m - cw, 900
        if anchor == "top-center":
            return (self.W - cw) // 2, 150
        if anchor == "bottom-left":
            return m, max(300, self.safe_bottom - ch)
        return m, 900

    # ---- effect emitters ------------------------------------------
    def emit_pop_card(self, e, start, end):
        text = esc(e.get("text", ""))
        sub = esc(e.get("subtext", "") or "")
        size_m, size_s = 120, 64
        cw = max(textw(text, size_m), textw(sub, size_s) if sub else 0) + 140
        cw = min(cw, 1720)
        ch = 320 if sub else 200
        x0, y0 = self.anchor_pos(e.get("anchor", "left-upper"), cw, ch)
        y0 = min(y0, self.safe_bottom - ch)
        self.emit_card(x0, y0, x0 + cw, y0 + ch, start, end)
        self.add(7, start, end, "CardText",
                 f"{{\\an7\\pos({x0 + 70},{y0 + 28})\\fad(120,160)}}{text}")
        if sub:
            self.add(7, start, end, "SubText",
                     f"{{\\an7\\pos({x0 + 70},{y0 + 182})\\fad(160,160)}}{sub}")
        self.manifest.append({"id": e.get("id"), "type": "pop_card",
                              "t": [start, end], "text": text})

    def emit_stamp(self, e, start, end):
        text = esc(e.get("text", ""))
        pos = {"left-upper": (700, 560), "left-mid": (760, 980),
               "left-lower": (760, 1380), "right-upper": (3150, 520),
               "right-mid": (3150, 980), "top-center": (1920, 430),
               "bottom-left": (760, 1380)}.get(e.get("anchor", "left-mid"),
                                               (760, 980))
        self.add(8, start, end, "Stamp",
                 f"{{\\an5\\pos({pos[0]},{pos[1]})\\fscx55\\fscy55\\fad(0,140)"
                 f"\\t(0,150,\\fscx114\\fscy114)\\t(150,260,\\fscx100\\fscy100)}}{text}")
        self.manifest.append({"id": e.get("id"), "type": "stamp",
                              "t": [start, end], "text": text})

    def emit_checklist(self, e, start, end):
        items = [esc(x) for x in e.get("items", [])][:5] or [esc(e.get("text", ""))]
        size, line_h = 92, 128
        cw = max(textw("✓  " + it, size) for it in items) + 160
        cw = min(cw, 1720)
        ch = len(items) * line_h + 80
        x0, y0 = self.anchor_pos(e.get("anchor", "left-upper"), cw, ch)
        y0 = min(y0, self.safe_bottom - ch)
        self.emit_card(x0, y0, x0 + cw, y0 + ch, start, end)
        for i, it in enumerate(items):
            t_in = min(start + i * 0.55, end - 0.4)
            self.add(7, t_in, end, "CheckItem",
                     f"{{\\an7\\pos({x0 + 64},{y0 + 40 + i * line_h})\\fad(120,120)}}"
                     f"{{\\c" + GOLD + f"}}✓{{\\c" + WHITE + f"}}  {it}")
        self.manifest.append({"id": e.get("id"), "type": "checklist",
                              "t": [start, end], "items": items})

    def emit_callout(self, e, start, end):
        r = e.get("region") or [0.15, 0.3, 0.55, 0.75]
        x0, y0 = int(r[0] * self.W), int(r[1] * self.H)
        x1, y1 = int(r[2] * self.W), int(r[3] * self.H)
        if x0 > x1:
            x0, x1 = x1, x0
        if y0 > y1:
            y0, y1 = y1, y0
        x0, x1 = max(20, x0), min(self.W - 20, x1)
        y0, y1 = max(20, y0), min(self.safe_bottom - 20, y1)
        if y1 - y0 < 120:
            y0 = max(20, y1 - 260)
        if x1 - x0 < 120:
            x1 = min(self.W - 20, x0 + 260)
        path = rrect(x0, y0, x1, y1, 10)
        self.raw_event(4, start, end, "CardBorder",
                       "{\\p1\\pos(0,0)\\bord6\\1a&HFF&\\3c" + GOLD +
                       "\\fad(160,200)}" + path)
        label = esc(e.get("text", ""))
        if label:
            lw = textw(label, 60) + 100
            lx = x0
            ly = y0 - 130 if y0 - 130 > 160 else y1 + 30
            self.emit_card(lx, ly, lx + lw, ly + 100, start, end)
            self.add(7, start, end, "Label",
                     f"{{\\an7\\pos({lx + 44},{ly + 22})\\fad(160,160)}}{label}")
            if ly < y0:
                self.raw_event(4, start, end, "CardBorder",
                               "{\\p1\\pos(0,0)\\bord3\\1a&HFF&\\3c" + GOLD +
                               f"\\fad(160,200)}}m {lx + lw // 2} {ly + 100} "
                               f"l {lx + lw // 2} {y0 - 6}")
        self.manifest.append({"id": e.get("id"), "type": "callout_box",
                              "t": [start, end], "region": r})

    def emit_arrow(self, e, start, end):
        r = e.get("region") or [0.3, 0.3, 0.5, 0.5]
        tx, ty = int((r[0] + r[2]) / 2 * self.W), int((r[1] + r[3]) / 2 * self.H)
        label = esc(e.get("text", ""))
        lw = textw(label, 60) + 100 if label else 0
        anchor = e.get("anchor", "left-upper")
        if anchor.startswith("left") or anchor == "top-center":
            lx, ly = 140, int((r[1] + r[3]) / 2 * self.H) - 50
            ex, ey = tx - 40, ty
            lx1 = lx + lw
        else:
            lx, ly = self.W - 140 - lw, int((r[1] + r[3]) / 2 * self.H) - 50
            ex, ey = tx + 40, ty
            lx1 = lx
        if label:
            self.emit_card(lx, ly, lx + lw, ly + 100, start, end)
            self.add(7, start, end, "Label",
                     f"{{\\an7\\pos({lx + 44},{ly + 22})\\fad(160,160)}}{label}")
        sx, sy = lx1, ly + 50
        ang = math.atan2(ey - sy, ex - sx)
        a1, a2 = ang + math.radians(152), ang - math.radians(152)
        hx, hy = ex - 46 * math.cos(ang), ey - 46 * math.sin(ang)
        p1x, p1y = hx + 26 * math.cos(a1), hy + 26 * math.sin(a1)
        p2x, p2y = hx + 26 * math.cos(a2), hy + 26 * math.sin(a2)
        path = (f"m {sx} {sy} l {hx:.0f} {hy:.0f} "
                f"m {ex} {ey} l {p1x:.0f} {p1y:.0f} l {p2x:.0f} {p2y:.0f}")
        self.raw_event(4, start, end, "CardBorder",
                       "{\\p1\\pos(0,0)\\bord6\\1a&HFF&\\3c" + GOLD +
                       "\\fad(160,200)}" + path)
        self.manifest.append({"id": e.get("id"), "type": "arrow_label",
                              "t": [start, end], "region": r})

    def emit_compare(self, e, start, end):
        items = e.get("items") or []
        if len(items) >= 2:
            bad, good = items[0].strip(), items[1].strip()
            for pref in ("× ", "×", "x ", "✗ "):
                if bad.startswith(pref):
                    bad = bad[len(pref):].strip()
                    break
            for pref in ("✓ ", "✓"):
                if good.startswith(pref):
                    good = good[len(pref):].strip()
                    break
        else:
            bad = e.get("bad", e.get("text", ""))
            good = e.get("good", e.get("subtext", ""))
        bad, good = esc(bad), esc(good)
        size, ch = 96, 340
        cw = max(textw("× " + bad, size), textw("✓ " + good, size)) + 140
        x0, y0 = self.anchor_pos(e.get("anchor", "left-mid"), cw, ch)
        y0 = min(y0, self.safe_bottom - ch)
        self.emit_card(x0, y0, x0 + cw, y0 + ch, start, end)
        self.add(7, start, end, "Compare",
                 f"{{\\an7\\pos({x0 + 64},{y0 + 52})\\fad(140,160)\\c" + RED +
                 f"}}×  {bad}\\N{{\\c" + GOLD + f"}}✓  {good}")
        self.manifest.append({"id": e.get("id"), "type": "compare",
                              "t": [start, end]})

    def emit_underline(self, e, start, end):
        r = e.get("region")
        if r:
            x0, x1 = int(r[0] * self.W), int(r[2] * self.W)
        else:
            x0, x1 = self.W // 2 - 300, self.W // 2 + 300
        y = int(self.H * 0.779)
        cx, w2 = (x0 + x1) // 2, (x1 - x0) // 2
        path = (f"m {cx - w2} {y} l {cx + w2} {y} l {cx + w2} {y + 10} "
                f"l {cx - w2} {y + 10}")
        self.raw_event(4, start, end, "CardBorder",
                       "{\\p1\\pos(0,0)\\bord0\\1c" + GOLD +
                       f"\\1a&H00&\\org({cx},{y})\\fscx0\\fad(0,180)"
                       f"\\t(0,260,\\fscx100)}}" + path)
        self.manifest.append({"id": e.get("id"), "type": "underline",
                              "t": [start, end]})

    def emit_flash(self, e, start, end):
        path = f"m 0 0 l {self.W} 0 l {self.W} {self.H} l 0 {self.H}"
        self.raw_event(2, start, end, "CardDraw",
                       "{\\p1\\pos(0,0)\\bord0\\1c" + WHITE +
                       "\\alpha&H50&\\fad(120,180)}" + path)
        self.manifest.append({"id": e.get("id"), "type": "chapter_flash",
                              "t": [start, end]})

    # ---- driver ----------------------------------------------------
    def build(self, plan, cues, total_end):
        emitters = {
            "pop_card": self.emit_pop_card,
            "stamp": self.emit_stamp,
            "checklist": self.emit_checklist,
            "callout_box": self.emit_callout,
            "arrow_label": self.emit_arrow,
            "compare": self.emit_compare,
            "underline": self.emit_underline,
            "chapter_flash": self.emit_flash,
        }
        for e in plan.get("effects", []):
            cue = int(e.get("cue", 1))
            if cue not in cues:
                continue
            start = cues[cue][0] + float(e.get("offset", 0))
            start = max(0.1, min(start, total_end - 1.0))
            dur = max(0.8, float(e.get("duration", 3.0)))
            end = min(start + dur, total_end - 0.05)
            fn = emitters.get(e.get("type"))
            if fn:
                fn(e, start, end)

    def header(self):
        f = self.font
        return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {self.W}
PlayResY: {self.H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: CardText,{f},120,&H00FFFFFF&,&H00FFFFFF&,&H00101010&,&H80000000&,1,0,0,0,100,100,1,0,1,3,1,7,0,0,0,1
Style: SubText,{f},64,&H00DFD2C7&,&H00FFFFFF&,&H00101010&,&H80000000&,0,0,0,0,100,100,1,0,1,2,1,7,0,0,0,1
Style: Compare,{f},96,&H00FFFFFF&,&H00FFFFFF&,&H00101010&,&H80000000&,1,0,0,0,100,100,1,0,1,3,1,7,0,0,0,1
Style: CheckItem,{f},92,&H00FFFFFF&,&H00FFFFFF&,&H00101010&,&H80000000&,1,0,0,0,100,100,1,0,1,2,1,7,0,0,0,1
Style: Stamp,{f},240,&H004AC9FF&,&H00FFFFFF&,&H00101010&,&H80000000&,1,0,0,0,100,100,2,-4,1,6,3,5,0,0,0,1
Style: Label,{f},60,&H00FFFFFF&,&H00FFFFFF&,&H00101010&,&H80000000&,1,0,0,0,100,100,1,0,1,2,1,7,0,0,0,1
Style: CardDraw,{f},40,&H00FFFFFF&,&H00FFFFFF&,&H00101010&,&H80000000&,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
Style: CardBorder,{f},40,&H00FFFFFF&,&H00FFFFFF&,&H00101010&,&H80000000&,0,0,0,0,100,100,0,0,1,3,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    def write(self, out_path):
        self.events.sort(key=lambda x: (x[0], x[1]))
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(self.header())
            for _, _, line in self.events:
                f.write(line + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--srt", required=True, help="成片字幕（cues 编号即方案里的 cue）")
    ap.add_argument("--plan", required=True, help="LLM 输出的动效 JSON")
    ap.add_argument("--out", required=True, help="输出 ASS 路径")
    ap.add_argument("--manifest", default=None, help="解析后的时间清单 JSON（可选）")
    ap.add_argument("--width", type=int, default=3840)
    ap.add_argument("--height", type=int, default=2160)
    ap.add_argument("--font", default="Microsoft YaHei")
    ap.add_argument("--safe-bottom-ratio", type=float, default=0.77,
                    help="卡片/框选的下边界上限（占总高比例，默认 0.77 避开字幕带）")
    ap.add_argument("--total", type=float, default=None,
                    help="成片总长（秒）；默认取 SRT 最后一条的结束时间")
    args = ap.parse_args()

    cues = parse_srt(args.srt)
    total = args.total or (max(v[1] for v in cues.values()) + 0.5)
    plan = json.load(open(args.plan, encoding="utf-8"))
    b = Builder(args.width, args.height, args.font, args.safe_bottom_ratio)
    b.build(plan, cues, total)
    b.write(args.out)
    if args.manifest:
        json.dump(b.manifest, open(args.manifest, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
    print(f"events={len(b.events)} effects={len(b.manifest)} -> {args.out}")


if __name__ == "__main__":
    main()
