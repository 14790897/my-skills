# -*- coding: utf-8 -*-
"""Four-ratio delivery covers from REAL frames of the finished film + title typography.

Why real frames: for real-shot films (unboxing / assembly / review / product demo)
an AI "studio still-life" cover gets rejected by the user as fake ("这封面不真实"):
the screen content and the arrangement are not what the footage shows.  Extract
2-3 frames from the delivered mp4 itself (chapter-bar rows cut off), then draw
the title in code.  No AI imagery involved.  For real-shot films the skill asks
for BOTH an AI version (Codex with the same real frames as references, kept in
covers/ai/) and this real-frame version (covers/real/); the user picks one.

  python real_frame_covers.py --printer covers/final_frames/f6390.png \
      --piece covers/final_frames/f7419.png --box covers/final_frames/f780.png \
      --line1 "拓竹 A1 开箱" --line2 "从拆箱到打出第一件" --out-dir covers/real

  printer  the hero frame: whole product + result + screen (16:9 / 4:3 full bleed,
           plus the wide strip on 9:16 / 3:4)
  piece    close-up of the finished product (bottom-left tile on 9:16 / 3:4)
  box      the unboxing moment (bottom-right tile on 9:16 / 3:4)
  line1    white first title line; line2 gold second title line (Noto Sans SC Black,
           stroked + soft shadow)

Layouts (base 1920x1080 frames; --clean-h default 1026 = rows above the 48 px chapter bar):
  169  1920x1080  printer frame fills the cover (scaled by height, centre-cropped 1920),
                  two-line title top-left over a dark top gradient
  43   1440x1080  printer frame centre-cropped to 4:3 (centre x --printer-cx, default 1000),
                  title top-left
  916  1080x1920  dark header 368 px (titles centred + 6 px gold rule) + printer strip
                  1080x770 + piece | box 540x770 each (6 px gutters)
  34   1080x1440  dark header 348 px + printer strip 1080x540 (rows 60..1020) +
                  piece | box 540x540 each

Frames are cropped around --piece-cx / --box-cx (base px, default 1100 / 960); 4K frames
(W=3840) work too: every base coordinate is multiplied by frame_width / 1920.
Outputs <out-dir>/cover_169|43|916|34.png (the names package_delivery.py and
resize_covers.py expect) + 320 px thumbnails in --thumb-dir (default <out-dir>/thumb).
Check the titles by zooming into them afterwards; font file default is the Windows
Noto Sans SC variable font.
"""
import argparse
import os
import sys

from PIL import Image, ImageDraw, ImageFont, ImageFilter

WHITE = (255, 255, 255)
INK = (13, 14, 16)


def hex_rgb(s):
    s = s.lstrip("#")
    if len(s) != 6:
        raise SystemExit("bad colour %r (want RRGGBB)" % s)
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


class Composer:
    def __init__(self, a):
        self.a = a
        self.gold = hex_rgb(a.gold)
        self.font_path = a.font
        self.weight = a.weight
        im0 = Image.open(a.printer)
        self.S = im0.width / 1920.0
        self.clean_base = 1026.0 if a.clean_h is None else a.clean_h / self.S
        self.clean_px = int(round(self.clean_base * self.S))
        self._cache = {}

    def load(self, path):
        if path not in self._cache:
            im = Image.open(path).convert("RGB")
            if abs(im.width / 1920.0 - self.S) > 1e-6:
                sys.exit("frame %s is %dx%d but --printer is scaled %.3f (all frames must share the width)" % (
                    path, im.width, im.height, self.S))
            self._cache[path] = im.crop((0, 0, im.width, self.clean_px))
        return self._cache[path]

    def cut(self, im, x0, y0, x1, y1, w, h):
        S = self.S
        return im.crop((int(round(x0 * S)), int(round(y0 * S)), int(round(x1 * S)), int(round(y1 * S)))
                       ).resize((w, h), Image.LANCZOS)

    def font(self, size):
        f = ImageFont.truetype(self.font_path, size)
        try:
            f.set_variation_by_name(self.weight)
        except Exception as e:  # static font / non-variable: keep the default instance
            print("font variation %r not applied: %s" % (self.weight, e))
        return f

    @staticmethod
    def line_metrics(text, fnt, sw):
        tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        b = tmp.textbbox((0, 0), text, font=fnt, stroke_width=sw)
        return b[0], b[1], b[2], b[3]   # ink bbox relative to draw origin

    def draw_title(self, layer, lines, x, y_top, align_w=None, gap=10, shadow_blur=10, shadow_alpha=190, shadow_off=(0, 7)):
        placed, cur_y = [], y_top
        for ln in lines:
            fnt = self.font(ln["size"])
            sw = ln["sw"]
            b = self.line_metrics(ln["text"], fnt, sw)
            w, h = b[2] - b[0], b[3] - b[1]
            x0 = ((align_w - w) // 2 - b[0]) if align_w is not None else (x - b[0])
            placed.append((ln, fnt, sw, x0, cur_y - b[1], w, h))
            cur_y += h + gap
        sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        ds = ImageDraw.Draw(sh)
        for ln, fnt, sw, x0, y0, w, h in placed:
            ds.text((x0 + shadow_off[0], y0 + shadow_off[1]), ln["text"], font=fnt,
                    fill=(0, 0, 0, shadow_alpha), stroke_width=sw, stroke_fill=(0, 0, 0, shadow_alpha))
        layer.alpha_composite(sh.filter(ImageFilter.GaussianBlur(shadow_blur)))
        dt = ImageDraw.Draw(layer)
        for ln, fnt, sw, x0, y0, w, h in placed:
            dt.text((x0, y0), ln["text"], font=fnt, fill=ln["color"] + (255,),
                    stroke_width=sw, stroke_fill=(0, 0, 0, 255))
        return cur_y - gap

    @staticmethod
    def top_scrim(size, y_full, max_alpha=225):
        w, h = size
        grad = Image.new("L", (1, h), 0)
        px = grad.load()
        for y in range(h):
            px[0, y] = int(max_alpha * (1 - y / y_full) ** 1.35) if y < y_full else 0
        sc = Image.new("RGBA", (w, h), (0, 0, 0, 255))
        sc.putalpha(grad.resize((w, h)))
        return sc

    def header_band(self, W, H, l1, l2, sw1, sw2, gap=10):
        band = Image.new("RGBA", (W, H), INK + (255,))
        grad = Image.new("L", (1, H))
        for y in range(H):
            grad.putpixel((0, y), int(255 * (1 - y / H)))
        light = Image.new("RGBA", (W, H), (40, 42, 48, 255))
        light.putalpha(grad.resize((W, H)).point(lambda v: int(v * 0.28)))
        band.alpha_composite(light)
        lines = [dict(text=self.a.line1, size=l1, color=WHITE, sw=sw1),
                 dict(text=self.a.line2, size=l2, color=self.gold, sw=sw2)]
        hs = [self.line_metrics(ln["text"], self.font(ln["size"]), ln["sw"]) for ln in lines]
        block = sum(b[3] - b[1] for b in hs) + gap
        self.draw_title(band, lines, 0, (H - block) // 2, align_w=W, gap=gap)
        return band

    def save_all(self, img, tag):
        img = img.convert("RGB")
        p = os.path.join(self.a.out_dir, "cover_%s.png" % tag)
        img.save(p)
        t = img.copy()
        t.thumbnail((320, 320), Image.LANCZOS)
        t.save(os.path.join(self.a.thumb_dir, "cover_%s.png" % tag))
        print("%-4s %dx%d -> %s (%d bytes), thumb %dx%d" % (tag, img.width, img.height, p, os.path.getsize(p), t.width, t.height))

    def cover_169(self):
        a = self.a
        pr = self.load(a.printer)
        big = pr.resize((round(pr.width * 1080.0 / self.clean_px), 1080), Image.LANCZOS)
        x0 = (big.width - 1920) // 2
        base = big.crop((x0, 0, x0 + 1920, 1080)).convert("RGBA")
        base.alpha_composite(self.top_scrim(base.size, 600, 225))
        self.draw_title(base, [dict(text=a.line1, size=150, color=WHITE, sw=10),
                               dict(text=a.line2, size=140, color=self.gold, sw=10)], 64, 36, gap=12)
        self.save_all(base, "169")

    def cover_43(self):
        a = self.a
        pr = self.load(a.printer)
        cw = self.clean_base * 4.0 / 3.0
        x0 = a.printer_cx - cw / 2.0
        base = self.cut(pr, x0, 0, x0 + cw, self.clean_base, 1440, 1080).convert("RGBA")
        base.alpha_composite(self.top_scrim(base.size, 600, 225))
        self.draw_title(base, [dict(text=a.line1, size=140, color=WHITE, sw=9),
                               dict(text=a.line2, size=128, color=self.gold, sw=9)], 44, 26, gap=10)
        self.save_all(base, "43")

    def cover_916(self):
        a = self.a
        W, H, HD, LINE, GAP = 1080, 1920, 368, 6, 6
        out = Image.new("RGBA", (W, H), INK + (255,))
        out.paste(self.header_band(W, HD, 148, 106, 9, 7), (0, 0))
        ImageDraw.Draw(out).rectangle([0, HD, W, HD + LINE - 1], fill=self.gold + (255,))
        y = HD + LINE
        pr, pc, bx = self.load(a.printer), self.load(a.piece), self.load(a.box)
        cw = round(self.clean_base * W / 770.0)
        x0 = 1030 - cw // 2
        out.paste(self.cut(pr, x0, 0, x0 + cw, self.clean_base, W, 770), (0, y)); y += 770 + GAP
        cw2 = round(self.clean_base * 540 / 770.0)
        xp = a.piece_cx - cw2 // 2
        out.paste(self.cut(pc, xp, 0, xp + cw2, self.clean_base, 540, 770), (0, y))
        xb = a.box_cx - cw2 // 2
        out.paste(self.cut(bx, xb, 0, xb + cw2, self.clean_base, 540, 770), (540 + GAP, y))
        self.save_all(out, "916")

    def cover_34(self):
        a = self.a
        W, H, HD, LINE, GAP = 1080, 1440, 348, 6, 6
        out = Image.new("RGBA", (W, H), INK + (255,))
        out.paste(self.header_band(W, HD, 140, 102, 9, 7), (0, 0))
        ImageDraw.Draw(out).rectangle([0, HD, W, HD + LINE - 1], fill=self.gold + (255,))
        y = HD + LINE
        pr, pc, bx = self.load(a.printer), self.load(a.piece), self.load(a.box)
        out.paste(self.cut(pr, 0, 60, 1920, 60 + 960, W, 540), (0, y)); y += 540 + GAP
        cw2 = self.clean_base
        xp = a.piece_cx - cw2 // 2
        out.paste(self.cut(pc, xp, 0, xp + cw2, self.clean_base, 540, 540), (0, y))
        xb = a.box_cx - cw2 // 2
        out.paste(self.cut(bx, xb, 0, xb + cw2, self.clean_base, 540, 540), (540 + GAP, y))
        self.save_all(out, "34")


def main():
    ap = argparse.ArgumentParser(description="Four-ratio delivery covers from real frames + typography")
    ap.add_argument("--printer", required=True, help="hero frame (whole product + result)")
    ap.add_argument("--piece", required=True, help="finished-product close-up frame")
    ap.add_argument("--box", required=True, help="unboxing frame")
    ap.add_argument("--line1", required=True, help="first title line (white)")
    ap.add_argument("--line2", required=True, help="second title line (gold)")
    ap.add_argument("--out-dir", default="covers")
    ap.add_argument("--thumb-dir", default=None, help="default <out-dir>/thumb")
    ap.add_argument("--ratios", default="169,43,916,34")
    ap.add_argument("--font", default="C:/Windows/Fonts/NotoSansSC-VF.ttf")
    ap.add_argument("--weight", default="Black", help="variable-font instance (Noto Sans SC: Black/Bold/...)")
    ap.add_argument("--gold", default="FFC818", help="hex RGB of the second title line")
    ap.add_argument("--clean-h", type=int, default=None,
                    help="frame rows to keep (cut the chapter bar); default 1026 base px * frame scale")
    ap.add_argument("--printer-cx", type=float, default=1000.0, help="4:3 crop centre x (base px)")
    ap.add_argument("--piece-cx", type=float, default=1100.0, help="piece tile crop centre x (base px)")
    ap.add_argument("--box-cx", type=float, default=960.0, help="box tile crop centre x (base px)")
    a = ap.parse_args()
    a.thumb_dir = a.thumb_dir or os.path.join(a.out_dir, "thumb")
    os.makedirs(a.out_dir, exist_ok=True)
    os.makedirs(a.thumb_dir, exist_ok=True)
    tags = [t.strip() for t in a.ratios.split(",") if t.strip()]
    bad = [t for t in tags if t not in ("169", "43", "916", "34")]
    if bad:
        sys.exit("unknown ratios %s (use 169,43,916,34)" % bad)
    c = Composer(a)
    for t in tags:
        {"169": c.cover_169, "43": c.cover_43, "916": c.cover_916, "34": c.cover_34}[t]()


if __name__ == "__main__":
    main()
