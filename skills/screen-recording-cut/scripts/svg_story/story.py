# -*- coding: utf-8 -*-
"""Story-driven character overlay: 37 beats covering the whole 881.3 s cut.

Each beat sets both characters' expression, pose and props; numeric params
(y/scale/rot/look) blend over 0.45 s at beat boundaries, while blinking and
breathing run underneath. Bubbles and ambient effects are keyed to the
narration.
"""
import math
import multiprocessing as mp
import os
import shutil

from art import scene_svg, render

FPS = 30
TOTAL = 881.300
NFRAMES = 26439
OUTDIR = "overlay_story"


def clamp(v, a=0.0, b=1.0):
    return max(a, min(b, v))


def seg(t, a, b):
    if b <= a:
        return 1.0 if t >= b else 0.0
    return clamp((t - a) / (b - a))


def smooth(p):
    return p * p * (3 - 2 * p)


def back(p):
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (p - 1) ** 3 + c1 * (p - 1) ** 2


BEATS = [
    dict(name="开场", start=0.0, end=8.6,
         fang=dict(eyes="wide", look=-1, mouth="wavy", brow="sad", armR="chest"),
         tang=dict(brow="raised", look=-1)),
    dict(name="写信", start=8.6, end=23.5,
         fang=dict(armR="letter", eyes="open", look=1, mouth="grin", brow="raised"),
         tang=dict(eyes="open", mouth="small", brow="raised")),
    dict(name="自信", start=23.5, end=43.5,
         fang=dict(armL="hips", armR="hips", eyes="happy", mouth="grin", brow="raised"),
         tang=dict(mouth="smile")),
    dict(name="学历", start=43.5, end=63.0,
         fang=dict(eyes="wide", look=-1, brow="sad", mouth="wavy", sweat=1),
         tang=dict(brow="raised", mouth="small", look=1)),
    dict(name="临阵脱逃", start=63.0, end=74.0,
         fang=dict(rot=-8, sweat=1, eyes="wide", brow="sad", mouth="shout",
                   armL="up", armR="up"),
         tang=dict(eyes="open", brow="neutral", mouth="small")),
    dict(name="羞愧", start=74.0, end=88.0,
         fang=dict(y=8, scale=0.95, sweat=1, eyes="closed", brow="sad", mouth="wavy"),
         tang=dict(brow="sad", mouth="small", look=-1)),
    dict(name="说教", start=88.0, end=145.0,
         fang=dict(y=9, scale=0.93, sweat=1, eyes="closed", brow="sad", mouth="wavy"),
         tang=dict(brow="angry", mouth="frown", armL="chest", armR="chest")),
    dict(name="降智", start=145.0, end=156.0,
         fang=dict(eyes="wide", mouth="open", brow="raised"),
         tang=dict(eyes="wide", brow="raised"),
         su=dict(show=1, x=60, y=-215, head_only=1, eyes="open", brow="raised",
                 mouth="smile")),
    dict(name="电话解释", start=156.0, end=180.0,
         fang=dict(look=-1, mouth="wavy", brow="sad"),
         tang=dict(mouth="neutral", brow="neutral")),
    dict(name="苏心机", start=180.0, end=224.0,
         fang=dict(eyes="open", brow="raised", mouth="small"),
         tang=dict(brow="angry", mouth="small", armL="chest", armR="chest"),
         su=dict(show=1, x=60, y=-215, head_only=1, eyes="open", brow="raised",
                 mouth="grin")),
    dict(name="等分手", start=224.0, end=248.0,
         fang=dict(look=-1, mouth="wavy", brow="sad"),
         tang=dict(eyes="open", mouth="neutral", brow="raised",
                   rot=3, armL="chest", armR="chest")),
    dict(name="矜持", start=248.0, end=267.0,
         fang=dict(look=-1, mouth="wavy", brow="sad", sweat=1),
         tang=dict(eyes="open", mouth="small", brow="raised",
                   rot=3, armL="chest", armR="chest")),
    dict(name="逼坦白", start=267.0, end=296.0,
         fang=dict(sweat=1, eyes="wide", look=-1, mouth="wavy", brow="sad"),
         tang=dict(brow="angry", mouth="small")),
    dict(name="旧婚", start=296.0, end=311.0,
         fang=dict(sweat=1, eyes="wide", look=-1, mouth="wavy", brow="sad"),
         tang=dict(brow="angry", mouth="frown", blush=1)),
    dict(name="鲍小姐", start=311.0, end=330.0,
         fang=dict(sweat=1, eyes="teary", look=-1, mouth="wavy", brow="sad"),
         tang=dict(brow="angry", mouth="frown", blush=1)),
    dict(name="心机", start=330.0, end=347.0,
         fang=dict(eyes="open", look=1, mouth="small", brow="raised"),
         tang=dict(brow="angry", mouth="frown", blush=1, armL="point", armR="hips")),
    dict(name="心软", start=347.0, end=359.0,
         fang=dict(eyes="teary", brow="sad", mouth="frown"),
         tang=dict(eyes="teary", brow="sad", mouth="frown", blush=1)),
    dict(name="无法接受", start=359.0, end=386.0,
         fang=dict(eyes="teary", brow="sad", mouth="frown", tears=1),
         tang=dict(eyes="teary", brow="sad", mouth="frown", blush=1)),
    dict(name="麻木", start=386.0, end=403.0,
         fang=dict(eyes="closed", brow="sad", mouth="neutral", tears=1),
         tang=dict(eyes="teary", brow="sad", mouth="frown")),
    dict(name="自责", start=403.0, end=440.0,
         fang=dict(eyes="teary", brow="sad", mouth="wavy"),
         tang=dict(eyes="teary", brow="sad", mouth="frown", tears=1,
                   armL="chest", armR="chest", blush=1)),
    dict(name="光亮", start=440.0, end=471.0,
         fang=dict(eyes="open", brow="raised", mouth="small"),
         tang=dict(eyes="teary", brow="sad", mouth="frown", blush=1)),
    dict(name="泪干", start=471.0, end=488.0,
         fang=dict(eyes="closed", brow="sad", mouth="frown", tears=1),
         tang=dict(eyes="teary", brow="sad", mouth="frown", tears=1)),
    dict(name="淋雨", start=488.0, end=520.0,
         fang=dict(y=6, eyes="closed", brow="sad", mouth="frown", tears=1),
         tang=dict(rot=8, eyes="closed", brow="sad", mouth="frown", tears=1,
                   armL="chest", armR="chest")),
    dict(name="误会电话", start=520.0, end=544.0,
         fang=dict(armR="up", brow="angry", mouth="shout", eyes="open"),
         tang=dict(eyes="teary", brow="sad", mouth="frown", tears=1,
                   armL="face", armR="face")),
    dict(name="怒骂挂断", start=544.0, end=563.0,
         fang=dict(armR="up", brow="angry", mouth="shout", eyes="open"),
         tang=dict(rot=8, armL="chest", armR="chest", eyes="closed",
                   mouth="frown", tears=1)),
    dict(name="根因", start=563.0, end=600.0,
         fang=dict(sweat=1, eyes="wide", brow="raised", mouth="small"),
         tang=dict(rot=8, armL="chest", armR="chest", eyes="closed",
                   mouth="frown", tears=1)),
    dict(name="撒谎多情", start=600.0, end=650.0,
         fang=dict(sweat=1, look=1, mouth="wavy", brow="sad"),
         tang=dict(rot=8, armL="chest", armR="chest", eyes="closed",
                   mouth="neutral")),
    dict(name="自作自受", start=650.0, end=676.0,
         fang=dict(eyes="closed", brow="sad", mouth="wavy", y=6),
         tang=dict(rot=8, armL="chest", armR="chest", eyes="closed",
                   mouth="neutral")),
    dict(name="撒谎", start=676.0, end=694.0,
         fang=dict(sweat=1, look=1, mouth="wavy", brow="sad"),
         tang=dict(rot=8, armL="chest", armR="chest", eyes="closed",
                   mouth="neutral")),
    dict(name="婚姻假设", start=694.0, end=722.0,
         fang=dict(eyes="closed", brow="sad", mouth="wavy", y=6),
         tang=dict(rot=8, armL="chest", armR="chest", eyes="closed",
                   mouth="neutral")),
    dict(name="退信", start=722.0, end=749.0,
         fang=dict(eyes="wide", brow="raised", mouth="open"),
         tang=dict(rot=3, armL="chest", armR="chest", brow="sad",
                   mouth="frown", bundle=1)),
    dict(name="看信", start=749.0, end=780.0,
         fang=dict(eyes="open", brow="raised", mouth="small"),
         tang=dict(rot=3, armL="chest", armR="chest", eyes="teary",
                   brow="sad", mouth="frown", blush=1, bundle=1)),
    dict(name="高傲", start=780.0, end=790.0,
         fang=dict(eyes="closed", brow="sad", mouth="wavy", y=6),
         tang=dict(rot=8, armL="chest", armR="chest", eyes="closed",
                   brow="sad", mouth="frown", bundle=1)),
    dict(name="订婚", start=790.0, end=838.0,
         fang=dict(eyes="wide", brow="raised", mouth="open"),
         tang=dict(eyes="wide", brow="raised", mouth="open", blush=1),
         su=dict(show=1, x=60, y=-215, head_only=1, eyes="happy",
                 brow="raised", mouth="grin")),
    dict(name="厌恶殷勤", start=838.0, end=860.0,
         fang=dict(mouth="wavy", look=1, brow="sad"),
         tang=dict(look=1, brow="angry", mouth="frown", rot=5,
                   armL="chest", armR="chest")),
    dict(name="收尾", start=860.0, end=877.0,
         fang=dict(sweat=1, look=1, mouth="wavy", brow="sad", armR="chest"),
         tang=dict(eyes="closed", brow="neutral", mouth="smile")),
    dict(name="再见", start=877.0, end=TOTAL,
         fang=dict(armR="wave", eyes="happy", mouth="grin", brow="raised"),
         tang=dict(armL="wave", eyes="happy", mouth="grin", brow="raised", blush=1)),
]

BUBBLES = [
    (8.8, 13.0, "写信", "fang"),
    (27.0, 31.0, "自信", "fang"),
    (44.0, 48.0, "假学历", "fang"),
    (68.6, 72.8, "不进去了", "fang"),
    (139.0, 145.0, "懦夫", "tang"),
    (146.0, 152.0, "去唐家", "su"),
    (218.0, 224.0, "心机", "su"),
    (243.0, 250.0, "五天…", "fang"),
    (544.0, 550.0, "嫁不了", "fang"),
    (550.0, 556.0, "啪", "tang"),
    (723.0, 730.0, "退信", "tang"),
    (791.0, 799.0, "订婚", "su"),
    (877.3, 881.3, "再见", "fang"),
]
ANCHORS = {"fang": (150, 138), "tang": (410, 138), "su": (120, 75)}


def beat_at(t):
    idx = 0
    for i, b in enumerate(BEATS):
        if t >= b["start"]:
            idx = i
    return (BEATS[idx - 1] if idx > 0 else BEATS[0]), BEATS[idx]


def blend(a, b, u):
    out = dict(b)
    for k, dflt in (("x", 0.0), ("y", 0.0), ("scale", 1.0), ("rot", 0.0), ("look", 0.0)):
        va = a.get(k, dflt)
        vb = b.get(k, dflt)
        out[k] = va + (vb - va) * u
    return out


def micro(st, t, phase, who):
    st = dict(st)
    st["y"] = st.get("y", 0.0) + 2.2 * math.sin(2 * math.pi * t / 6.0 + phase)
    if st.get("eyes", "open") == "open" and ((t + phase * 3.0) % 5.6) < 0.14:
        st["eyes"] = "closed"
    free = (st.get("armL", "down") == "down" and st.get("armR", "down") == "down"
            and not st.get("tears")
            and st.get("eyes", "open") not in ("teary", "closed"))
    if free:
        tg = (t + phase * 5.0) % 19.0
        if who == "fang" and 6.0 <= tg < 7.4:
            st["armR"] = "glasses"
        if who == "fang" and 12.0 <= tg < 14.0:
            st["armR"] = "shrug"
        if who == "tang" and 2.0 <= tg < 3.4:
            st["armL"] = "hair"
    return st


def scene_at(t):
    prev, cur = beat_at(t)
    u = clamp((t - cur["start"]) / 0.45) if cur is not prev else 1.0
    fang = blend(prev.get("fang", {}), cur.get("fang", {}), u)
    tang = blend(prev.get("tang", {}), cur.get("tang", {}), u)
    fang = micro(fang, t, 0.0, "fang")
    tang = micro(tang, t, 0.8, "tang")

    name = cur["name"]
    if name == "说教" and t >= 110.7:
        tang["armL"] = "point"
        tang["armR"] = "hips"

    if t < 1.8:
        pf = back(seg(t, 0.0, 1.1))
        pt = back(seg(t, 0.2, 1.35))
        fang["x"] = fang.get("x", 0.0) - 300 * (1 - pf)
        tang["x"] = tang.get("x", 0.0) - 560 * (1 - pt)

    su = None
    if cur.get("su"):
        su = dict(cur["su"])
        p = smooth(clamp((t - cur["start"]) / 0.6))
        su["y"] = su.get("y", 0.0) + (1 - p) * 18
        su["rot"] = su.get("rot", 0.0) - 3 * (1 - p)

    fx = {}
    if name == "自信":
        tw = 1.0 + 0.25 * math.sin(2 * math.pi * t / 0.8)
        fx["sparkle"] = [(92, 300, 13 * tw), (208, 296, 11 * tw), (150, 232, 15 * tw)]
    if name == "临阵脱逃":
        fx["dash"] = [(10, 520, 52), (0, 566, 74), (18, 612, 44)]
    if name == "说教" and 110.7 <= t < 145.0:
        fx["anger"] = (505, 280)
    if 386.0 <= t < 520.0:
        fx["rain"] = (150, 150, (t * 0.9) % 1.0)
    if name in ("误会电话", "怒骂挂断"):
        fx["anger"] = (230, 300)
    if name == "退信":
        if t < 726.0:
            p = smooth(seg(t, 722.0, 724.4))
            fx["fly_env"] = (470 - 250 * p, 360 - 46 * math.sin(math.pi * p),
                             -8 + 16 * p, 1.0)
    if name == "订婚":
        fx["ring"] = (215, 125)

    for a, b, text, anchor in BUBBLES:
        if a <= t < b:
            bx, by = ANCHORS[anchor]
            fx["bubble"] = (bx, by, text, 50)
            break

    return scene_svg(fang=fang, tang=tang, su=su, fx=fx)


def render_range(args):
    lo, hi = args
    for i in range(lo, hi):
        render(scene_at(i / FPS), os.path.join(OUTDIR, "f%05d.png" % i))
    return hi - lo


def preview():
    os.makedirs("stills", exist_ok=True)
    times = [3, 12, 30, 50, 70, 110, 150, 230, 300, 370, 410, 455, 500, 530,
             560, 730, 760, 800, 850, 878]
    for t in times:
        render(scene_at(t), "stills/story_%03d.png" % t)
    from PIL import Image
    tiles = []
    for t in times:
        im = Image.open("stills/story_%03d.png" % t).convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        tiles.append(bg.convert("RGB").resize((280, 380), Image.LANCZOS))
    cols = 5
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (280 * cols, 380 * rows), "white")
    for i, tile in enumerate(tiles):
        sheet.paste(tile, ((i % cols) * 280, (i // cols) * 380))
    sheet.save("stills/story_contact.png")
    print("preview", len(times))


def main():
    if os.path.isdir(OUTDIR):
        shutil.rmtree(OUTDIR)
    os.makedirs(OUTDIR)
    nproc = min(6, max(2, (os.cpu_count() or 4) - 1))
    step = (NFRAMES + nproc - 1) // nproc
    chunks = [(k * step, min(NFRAMES, (k + 1) * step)) for k in range(nproc)]
    chunks = [c for c in chunks if c[0] < c[1]]
    print("workers", len(chunks), "chunks", chunks, flush=True)
    with mp.Pool(len(chunks)) as pool:
        print("rendered", pool.map(render_range, chunks), flush=True)


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "preview":
        preview()
    else:
        main()
