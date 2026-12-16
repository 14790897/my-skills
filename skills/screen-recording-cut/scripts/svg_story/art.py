# -*- coding: utf-8 -*-
"""Q-version line-art characters for the Weicheng6 overlay strip.

Canvas 560x760, feet at y=740. Two permanent characters:
Fang Hongjian (left) and Tang Xiaofu (right); Su Wenwan peeks in from the
left edge for a few reaction shots.
"""
import math
import cairosvg

W, H = 560, 760
INK = "#241C18"
SKIN_F = "#F2CFAD"
SKIN_T = "#FBE0C8"
HAIR = "#241C18"
FANG_SUIT = "#52657A"
FANG_PANTS = "#333F4B"
FANG_TIE = "#8C3A3A"
SHIRT = "#F6F2E8"
TANG_DRESS = "#F3E3CB"
TANG_SASH = "#D98C9C"
TANG_SHOE = "#C97B8A"
SU_DRESS = "#8E2F3C"


def esc(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def ellipse(cx, cy, rx, ry, fill, stroke=INK, sw=8, opacity=1.0):
    st = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
    return (f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" '
            f'fill="{fill}" opacity="{opacity}"{st}/>')


def path(d, fill, stroke=INK, sw=8, opacity=1.0):
    st = f' stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round" stroke-linecap="round"' if stroke else ""
    return f'<path d="{d}" fill="{fill}" opacity="{opacity}"{st}/>'


def stroke(d, color, sw, opacity=1.0):
    return (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" '
            f'stroke-linecap="round" stroke-linejoin="round" opacity="{opacity}"/>')


def txt(x, y, s, size=46, fill=INK, anchor="middle", weight="bold", stroke=None, sw=0):
    st = f' stroke="{stroke}" stroke-width="{sw}" paint-order="stroke"' if stroke else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="Microsoft YaHei, SimHei, sans-serif" '
            f'font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}" '
            f'dominant-baseline="middle"{st}>{esc(s)}</text>')


def group(body, x=0.0, y=0.0, rot=0.0, scale=1.0, ox=0.0, oy=0.0):
    return (f'<g transform="translate({x:.2f},{y:.2f}) rotate({rot:.2f},{ox:.2f},{oy:.2f}) '
            f'translate({ox:.2f},{oy:.2f}) scale({scale:.4f}) translate({-ox:.2f},{-oy:.2f})">'
            + body + '</g>')


def heart(cx, cy, s, fill="#E2556B", opacity=1.0):
    d = (f"M {cx} {cy+s*0.35} C {cx-s} {cy-s*0.35} {cx-s*0.55} {cy-s*1.05} {cx} {cy-s*0.5} "
         f"C {cx+s*0.55} {cy-s*1.05} {cx+s} {cy-s*0.35} {cx} {cy+s*0.35} Z")
    return path(d, fill, None, 0, opacity)


def bubble(cx, cy, text, size=50, fill="#FFFFFF", text_fill=INK, tail="down"):
    w = max(130, len(text) * size + 52)
    h = size + 48
    x0, y0 = cx - w / 2, cy - h / 2
    if tail == "down":
        t = f"M {cx-18} {y0+h-1} L {cx+2} {y0+h+26} L {cx+18} {y0+h-1} Z"
    else:
        t = f"M {cx-18} {y0+1} L {cx+2} {y0-26} L {cx+18} {y0+1} Z"
    return (path(f"M {x0+18} {y0} L {x0+w-18} {y0} Q {x0+w} {y0} {x0+w} {y0+18} "
                 f"L {x0+w} {y0+h-18} Q {x0+w} {y0+h} {x0+w-18} {y0+h} "
                 f"L {x0+18} {y0+h} Q {x0} {y0+h} {x0} {y0+h-18} "
                 f"L {x0} {y0+18} Q {x0} {y0} {x0+18} {y0} Z", fill, INK, 6)
            + path(t, fill, INK, 6)
            + txt(cx, cy + 2, text, size, text_fill))


def arm(sx, sy, hx, hy, color, w=30, skin=None):
    """Limb drawn as an outlined thick stroke; hand circle at the end."""
    d = f"M {sx} {sy} Q {(sx+hx)/2 + (8 if hx>sx else -8)} {(sy+hy)/2 + 6} {hx} {hy}"
    out = stroke(d, INK, w + 10)
    out += stroke(d, color, w)
    if skin:
        out += ellipse(hx, hy, 19, 19, skin, INK, 7)
    return out


def pose_hand(pose, side, sx, sy):
    s = -1 if side == "L" else 1
    if pose == "down":
        return sx + 18 * s, sy + 150
    if pose == "up":
        return sx + 6 * s, sy - 128
    if pose == "wave":
        return sx + 42 * s, sy - 112
    if pose == "hips":
        return sx + 44 * s, sy + 62
    if pose == "shrug":
        return sx + 62 * s, sy + 46
    if pose == "letter":
        return sx + 58 * s, sy - 58
    if pose == "point":
        return sx + 92 * s, sy + 18
    if pose == "chest":
        return sx + 30 * s, sy - 30
    if pose == "face":
        return sx + 52 * s, sy - 95
    if pose == "glasses":
        return (208, 352) if side == "R" else (92, 352)
    if pose == "hair":
        return (340, 330) if side == "L" else (480, 330)
    return sx + 18 * s, sy + 150


# ---------------------------------------------------------------- faces
def eye(cx, cy, state, look=0.0, rx=9, ry=11, skin=SKIN_F):
    if state == "closed":
        return stroke(f"M {cx-rx} {cy} Q {cx} {cy+ry*0.55} {cx+rx} {cy}", INK, 6)
    if state == "happy":
        return stroke(f"M {cx-rx} {cy+3} Q {cx} {cy-ry*0.7} {cx+rx} {cy+3}", INK, 6)
    if state == "heart":
        return heart(cx, cy, rx * 1.15)
    if state == "wide":
        return (ellipse(cx, cy, rx + 2, ry + 3, "#FFFFFF", INK, 5)
                + ellipse(cx + look * 3, cy, rx * 0.62, ry * 0.68, INK, None, 0))
    if state == "teary":
        return (ellipse(cx, cy, rx, ry + 1, "#FFFFFF", INK, 5)
                + ellipse(cx + look * 3, cy + 1, rx * 0.55, ry * 0.62, INK, None, 0)
                + path(f"M {cx-rx*0.7} {cy+ry*0.7} Q {cx} {cy+ry*1.25} {cx+rx*0.7} {cy+ry*0.7} "
                       f"Q {cx} {cy+ry*1.05} {cx-rx*0.7} {cy+ry*0.7} Z", "#8FD3F4", None, 0))
    return (ellipse(cx, cy, rx, ry, INK, None, 0)
            + ellipse(cx + look * 3 - 2, cy - 3, 3, 3.4, "#FFFFFF", None, 0))


def brow(cx, cy, state, side, w=30):
    s = -1 if side == "L" else 1
    if state == "angry":
        return stroke(f"M {cx-w*0.55} {cy-6*s} L {cx+w*0.55} {cy+6*s}", INK, 7)
    if state == "sad":
        return stroke(f"M {cx-w*0.55} {cy+5} L {cx+w*0.55} {cy-5}", INK, 7)
    if state == "raised":
        return stroke(f"M {cx-w*0.55} {cy-4} Q {cx} {cy-14} {cx+w*0.55} {cy-4}", INK, 7)
    return stroke(f"M {cx-w*0.5} {cy} Q {cx} {cy-6} {cx+w*0.5} {cy}", INK, 6)


def mouth(cx, cy, state, size=1.0):
    if state == "smile":
        return stroke(f"M {cx-14*size} {cy} Q {cx} {cy+12*size} {cx+14*size} {cy}", INK, 6)
    if state == "grin":
        return (path(f"M {cx-17*size} {cy-1} Q {cx} {cy+17*size} {cx+17*size} {cy-1} Z",
                     "#8C3A3A", INK, 5)
                + path(f"M {cx-10*size} {cy+7*size} Q {cx} {cy+13*size} {cx+10*size} {cy+7*size} Z",
                       "#E27A87", None, 0))
    if state == "open":
        return ellipse(cx, cy + 5 * size, 9 * size, 12 * size, "#8C3A3A", INK, 5)
    if state == "frown":
        return stroke(f"M {cx-14*size} {cy+6*size} Q {cx} {cy-8*size} {cx+14*size} {cy+6*size}", INK, 6)
    if state == "wavy":
        return stroke(f"M {cx-15*size} {cy} Q {cx-7*size} {cy-7*size} {cx} {cy} "
                      f"Q {cx+7*size} {cy+7*size} {cx+15*size} {cy}", INK, 6)
    if state == "shout":
        return (ellipse(cx, cy + 6 * size, 14 * size, 18 * size, "#7A2E34", INK, 5)
                + ellipse(cx, cy + 13 * size, 7 * size, 6 * size, "#E27A87", None, 0))
    if state == "small":
        return stroke(f"M {cx-7*size} {cy} Q {cx} {cy+6*size} {cx+7*size} {cy}", INK, 5)
    return stroke(f"M {cx-11*size} {cy} L {cx+11*size} {cy}", INK, 5)


def blush(cx1, cx2, cy):
    return (ellipse(cx1, cy, 19, 10, "#F3A0A6", None, 0, 0.6)
            + ellipse(cx2, cy, 19, 10, "#F3A0A6", None, 0, 0.6))


def sweat(x, y, s=1.0):
    return path(f"M {x} {y-10*s} C {x+10*s} {y} {x+9*s} {y+12*s} {x} {y+12*s} "
                f"C {x-9*s} {y+12*s} {x-10*s} {y} {x} {y-10*s} Z", "#8FD3F4", INK, 4)


def anger_mark(x, y, s=1.0):
    return (stroke(f"M {x-10*s} {y-10*s} L {x+10*s} {y+10*s}", "#C43B45", 7)
            + stroke(f"M {x+10*s} {y-10*s} L {x-10*s} {y+10*s}", "#C43B45", 7))


def tear(x, y, s=1.0):
    return path(f"M {x} {y} C {x+7*s} {y+9*s} {x+6*s} {y+18*s} {x} {y+18*s} "
                f"C {x-6*s} {y+18*s} {x-7*s} {y+9*s} {x} {y} Z", "#8FD3F4", INK, 3)


# ---------------------------------------------------------------- Fang
def draw_fang(st):
    x = st.get("x", 0.0)
    y = st.get("y", 0.0)
    s = st.get("scale", 1.0)
    rot = st.get("rot", 0.0)
    armL = st.get("armL", "down")
    armR = st.get("armR", "down")
    eyes = st.get("eyes", "open")
    browst = st.get("brow", "neutral")
    mouthst = st.get("mouth", "smile")
    look = st.get("look", 0.0)
    skin = SKIN_F
    g = []
    # back arm
    sx, sy = 86, 470
    hx, hy = pose_hand(armL, "L", sx, sy)
    g.append(arm(sx, sy, hx, hy, FANG_SUIT, 30, skin))
    # legs
    g.append(path("M 108 596 L 142 596 L 142 724 L 108 724 Z", FANG_PANTS, INK, 8))
    g.append(path("M 158 596 L 192 596 L 192 724 L 158 724 Z", FANG_PANTS, INK, 8))
    g.append(ellipse(125, 733, 30, 13, INK, None, 0))
    g.append(ellipse(175, 733, 30, 13, INK, None, 0))
    # jacket
    g.append(path("M 70 460 Q 58 442 78 432 L 106 418 Q 150 404 194 418 "
                  "L 222 432 Q 242 442 230 460 L 236 590 Q 236 612 214 612 "
                  "L 86 612 Q 64 612 64 590 Z", FANG_SUIT, INK, 8))
    g.append(path("M 124 416 L 150 470 L 176 416 Z", SHIRT, INK, 6))
    g.append(path("M 144 448 L 156 448 L 160 502 L 150 518 L 140 502 Z", FANG_TIE, INK, 5))
    # ears
    g.append(ellipse(58, 350, 18, 22, skin, INK, 7))
    g.append(ellipse(242, 350, 18, 22, skin, INK, 7))
    # head
    g.append(ellipse(150, 342, 92, 90, skin, INK, 8))
    # hair back/fringe
    g.append(path("M 60 334 C 54 258 96 226 150 224 C 204 226 246 258 240 334 "
                  "C 230 300 216 284 204 280 C 196 300 186 306 178 290 "
                  "C 168 310 158 312 150 294 C 140 312 128 310 120 290 "
                  "C 110 306 100 300 96 280 C 82 286 70 300 60 334 Z", HAIR, INK, 7))
    # glasses
    g.append(f'<circle cx="114" cy="352" r="30" fill="#FFFFFF" fill-opacity="0.10" '
             f'stroke="{INK}" stroke-width="7"/>')
    g.append(f'<circle cx="186" cy="352" r="30" fill="#FFFFFF" fill-opacity="0.10" '
             f'stroke="{INK}" stroke-width="7"/>')
    g.append(stroke("M 144 352 L 156 352", INK, 6))
    g.append(stroke("M 84 348 L 62 342", INK, 5))
    g.append(stroke("M 216 348 L 238 342", INK, 5))
    # eyes / brows / nose / mouth
    g.append(eye(114, 354, eyes, look, 8, 9, skin))
    g.append(eye(186, 354, eyes, look, 8, 9, skin))
    g.append(brow(114, 316, browst, "L", 28))
    g.append(brow(186, 316, browst, "R", 28))
    g.append(stroke("M 150 374 Q 145 382 153 384", INK, 5))
    g.append(mouth(150, 410, mouthst, 1.0))
    # front arm (after the face so a raised hand is visible)
    sx, sy = 214, 470
    hx, hy = pose_hand(armR, "R", sx, sy)
    g.append(arm(sx, sy, hx, hy, FANG_SUIT, 30, skin))
    if armR == "letter":
        ex, ey = hx + 6, hy - 18
        g.append(f'<g transform="translate({ex},{ey}) rotate(-12)">'
                 + path("M -46 -30 L 46 -30 L 46 30 L -46 30 Z", "#FFFDF6", INK, 6)
                 + stroke("M -46 -30 L 0 6 L 46 -30", INK, 5)
                 + heart(0, -6, 10, "#E2556B") + '</g>')
    if st.get("blush"):
        g.append(blush(90, 210, 392))
    if st.get("sweat"):
        g.append(sweat(224, 300))
    if st.get("tears"):
        g.append(tear(108, 372))
        g.append(tear(192, 372))
    body = "".join(g)
    return group(body, x, y, rot, s, 150, 740)


# ---------------------------------------------------------------- Tang
def draw_tang(st):
    x = st.get("x", 0.0)
    y = st.get("y", 0.0)
    s = st.get("scale", 1.0)
    rot = st.get("rot", 0.0)
    armL = st.get("armL", "down")
    armR = st.get("armR", "down")
    eyes = st.get("eyes", "open")
    browst = st.get("brow", "neutral")
    mouthst = st.get("mouth", "smile")
    look = st.get("look", 0.0)
    skin = SKIN_T
    g = []
    # legs
    g.append(path("M 380 646 L 404 646 L 404 724 L 380 724 Z", skin, INK, 7))
    g.append(path("M 416 646 L 440 646 L 440 724 L 416 724 Z", skin, INK, 7))
    g.append(ellipse(391, 733, 24, 12, TANG_SHOE, INK, 6))
    g.append(ellipse(429, 733, 24, 12, TANG_SHOE, INK, 6))
    # dress
    g.append(path("M 340 460 Q 334 444 354 432 L 382 420 Q 410 412 438 420 "
                  "L 466 432 Q 486 444 480 460 L 500 640 Q 502 662 480 662 "
                  "L 340 662 Q 318 662 320 640 Z", TANG_DRESS, INK, 8))
    g.append(path("M 342 520 Q 410 504 478 520 L 481 552 Q 410 536 339 552 Z",
                  TANG_SASH, INK, 5))
    # ears
    g.append(ellipse(320, 350, 16, 20, skin, INK, 7))
    g.append(ellipse(500, 350, 16, 20, skin, INK, 7))
    # head
    g.append(ellipse(410, 342, 90, 88, skin, INK, 8))
    # back hair
    g.append(path("M 318 340 C 312 250 350 224 410 222 C 470 224 508 250 502 340 "
                  "L 502 430 Q 486 400 482 340 L 338 340 Q 334 400 318 430 Z",
                  HAIR, INK, 7))
    # bangs
    g.append(path("M 320 330 C 322 262 358 240 410 238 C 462 240 498 262 500 330 "
                  "C 486 292 466 278 446 276 C 434 300 420 304 410 282 "
                  "C 396 306 380 304 370 280 C 350 284 332 300 320 330 Z",
                  HAIR, INK, 7))
    # bow
    g.append(path("M 486 276 L 506 262 L 506 292 Z", "#D9536A", INK, 5))
    g.append(path("M 486 276 L 466 262 L 466 292 Z", "#D9536A", INK, 5))
    g.append(ellipse(486, 277, 7, 7, "#D9536A", INK, 4))
    # eyes / brows / mouth
    g.append(eye(378, 352, eyes, look, 12, 15, skin))
    g.append(eye(442, 352, eyes, look, 12, 15, skin))
    # lashes
    if eyes not in ("closed", "happy"):
        g.append(stroke("M 364 342 L 358 334", INK, 4))
        g.append(stroke("M 456 342 L 462 334", INK, 4))
    g.append(brow(378, 318, browst, "L", 26))
    g.append(brow(442, 318, browst, "R", 26))
    g.append(stroke("M 410 376 Q 406 382 412 384", INK, 4))
    g.append(mouth(410, 408, mouthst, 0.95))
    # arms (after the face so raised hands are visible)
    sx, sy = 352, 470
    hx, hy = pose_hand(armL, "L", sx, sy)
    g.append(arm(sx, sy, hx, hy, skin, 26, skin))
    sx, sy = 468, 470
    hx, hy = pose_hand(armR, "R", sx, sy)
    g.append(arm(sx, sy, hx, hy, skin, 26, skin))
    if st.get("bundle"):
        for ang in (-16, 0, 16):
            g.append(f'<g transform="translate(410,512) rotate({ang})">'
                     + path("M -46 -30 L 46 -30 L 46 30 L -46 30 Z", "#FFFDF6", INK, 5)
                     + stroke("M -46 -30 L 0 6 L 46 -30", INK, 4) + '</g>')
    if st.get("blush"):
        g.append(blush(348, 472, 392))
    if st.get("sweat"):
        g.append(sweat(484, 300))
    if st.get("tears"):
        g.append(tear(372, 374))
        g.append(tear(448, 374))
    body = "".join(g)
    return group(body, x, y, rot, s, 410, 740)


# ---------------------------------------------------------------- Su
def draw_su(st):
    x = st.get("x", -110.0)
    y = st.get("y", 0.0)
    s = st.get("scale", 1.0)
    rot = st.get("rot", 0.0)
    eyes = st.get("eyes", "open")
    browst = st.get("brow", "neutral")
    mouthst = st.get("mouth", "smile")
    head_only = st.get("head_only", 0)
    skin = SKIN_T
    g = []
    if head_only:
        g.append(path("M -70 530 L -70 500 Q -60 460 -10 448 L 90 448 Q 140 460 150 500 "
                      "L 150 530 Z", SU_DRESS, INK, 8))
    else:
        g.append(path("M -70 760 L -70 500 Q -60 460 -10 448 L 90 448 Q 140 460 150 500 "
                      "L 150 760 Z", SU_DRESS, INK, 8))
    g.append(ellipse(40, 370, 78, 82, skin, INK, 8))
    # wavy hair
    g.append(path("M -40 380 C -46 296 -8 266 40 264 C 88 266 126 296 120 380 "
                  "C 112 340 100 326 88 322 C 80 344 70 348 62 332 "
                  "C 52 352 42 352 36 336 C 26 350 14 346 8 328 C -6 342 -24 350 -40 380 Z",
                  HAIR, INK, 7))
    g.append(stroke("M 40 300 Q 10 330 8 400", HAIR, 5))
    g.append(stroke("M 46 300 Q 74 330 76 400", HAIR, 5))
    # eyes
    g.append(eye(14, 378, eyes, 0, 8, 10, skin))
    g.append(eye(70, 378, eyes, 0, 8, 10, skin))
    g.append(brow(14, 346, browst, "L", 24))
    g.append(brow(70, 346, browst, "R", 24))
    g.append(mouth(42, 418, mouthst, 0.9))
    # earring
    g.append(ellipse(112, 404, 6, 6, "#F2D27A", INK, 3))
    if not head_only:
        # fan
        g.append(path("M 118 528 A 62 62 0 0 1 214 590 L 160 590 Z", "#F6E7D8", INK, 6))
        g.append(stroke("M 118 528 L 166 590", INK, 4))
        g.append(stroke("M 150 543 L 170 590", INK, 4))
    body = "".join(g)
    return group(body, x, y, rot, s, 40, 740)


def effects(st):
    out = []
    for h in st.get("heart_list", []):
        out.append(heart(h[0], h[1], h[2], "#E2556B", h[3] if len(h) > 3 else 1.0))
    if st.get("rain"):
        cx, cy, phase = st["rain"]
        out.append(path(f"M {cx-70} {cy+20} Q {cx-70} {cy-18} {cx-30} {cy-18} "
                        f"Q {cx-10} {cy-42} {cx+18} {cy-30} Q {cx+44} {cy-44} {cx+58} {cy-16} "
                        f"Q {cx+92} {cy-14} {cx+92} {cy+20} Z", "#B9C3CC", INK, 6))
        for i in range(7):
            rx = cx - 60 + i * 20
            ry = cy + 30 + ((i * 13 + phase * 40) % 40)
            out.append(stroke(f"M {rx} {ry} L {rx-6} {ry+26}", "#7FB6D9", 5))
    if st.get("sparkle"):
        for sx, sy, r in st["sparkle"]:
            out.append(stroke(f"M {sx-r} {sy} L {sx+r} {sy}", "#E8B33A", 5))
            out.append(stroke(f"M {sx} {sy-r} L {sx} {sy+r}", "#E8B33A", 5))
    if st.get("anger"):
        ax, ay = st["anger"]
        out.append(anger_mark(ax, ay, 1.1))
    if st.get("qmarks"):
        for qx, qy, size in st["qmarks"]:
            out.append(txt(qx, qy, "?", size, "#3B6EA5", "middle", "bold", "#FFFFFF", 8))
    if st.get("dash"):
        for dx, dy, dl in st["dash"]:
            out.append(stroke(f"M {dx} {dy} L {dx+dl} {dy}", "#6F7B86", 6))
    if st.get("fly_env"):
        ex, ey, er, es = st["fly_env"]
        out.append(f'<g transform="translate({ex:.1f},{ey:.1f}) rotate({er:.1f}) scale({es:.2f})">'
                   + path("M -52 -34 L 52 -34 L 52 34 L -52 34 Z", "#FFFDF6", INK, 6)
                   + stroke("M -52 -34 L 0 8 L 52 -34", INK, 5)
                   + heart(0, -8, 11, "#E2556B") + '</g>')
    if st.get("ring"):
        rx, ry = st["ring"]
        out.append(ellipse(rx, ry, 22, 22, "#F2D27A", INK, 5))
        out.append(path(f"M {rx} {ry-34} L {rx-14} {ry-14} L {rx} {ry-2} L {rx+14} {ry-14} Z",
                        "#BFE3F7", INK, 4))
        out.append(stroke(f"M {rx-36} {ry-30} L {rx-24} {ry-30}", "#E8B33A", 4))
        out.append(stroke(f"M {rx-30} {ry-36} L {rx-30} {ry-24}", "#E8B33A", 4))
    if st.get("bubble"):
        bx, by, btext, bsize = st["bubble"]
        out.append(bubble(bx, by, btext, bsize))
    return "".join(out)


def scene_svg(fang=None, tang=None, su=None, fx=None):
    body = ""
    if su and su.get("show"):
        body += draw_su(su)
    body += draw_fang(fang or {})
    body += draw_tang(tang or {})
    body += effects(fx or {})
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
            f'viewBox="0 0 {W} {H}">{body}</svg>')


def render(svg, out):
    cairosvg.svg2png(bytestring=svg.encode("utf-8"), write_to=out,
                     output_width=W, output_height=H)
    return out


def idle_scene():
    return scene_svg(
        fang=dict(eyes="open", brow="neutral", mouth="smile", armL="down", armR="down"),
        tang=dict(eyes="open", brow="neutral", mouth="smile", armL="down", armR="down"),
    )


def angry_scene():
    return scene_svg(
        fang=dict(eyes="wide", brow="sad", mouth="wavy", sweat=1, scale=0.94, y=10),
        tang=dict(eyes="open", brow="angry", mouth="frown", armL="point", armR="hips",
                  blush=1, rot=-2, anger=(505, 280)),
        fx=dict(anger=(505, 280)),
    )


def rain_scene():
    return scene_svg(
        fang=dict(eyes="teary", brow="sad", mouth="frown", tears=1, y=8),
        tang=dict(eyes="teary", brow="sad", mouth="frown", blush=1),
        fx=dict(rain=(150, 150, 0)),
    )


def bubble_scene():
    return scene_svg(
        fang=dict(eyes="wide", brow="sad", mouth="wavy", sweat=1),
        tang=dict(eyes="open", brow="angry", mouth="shout", armL="point", armR="hips",
                  blush=1, anger=(505, 280)),
        fx=dict(bubble=(410, 148, "心机", 44), anger=(505, 280)),
    )


if __name__ == "__main__":
    import os
    os.makedirs("stills", exist_ok=True)
    render(idle_scene(), "stills/idle.png")
    render(angry_scene(), "stills/angry.png")
    render(rain_scene(), "stills/rain.png")
    render(bubble_scene(), "stills/bubble.png")
    print("rendered stills")
