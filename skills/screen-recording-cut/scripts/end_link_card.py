# -*- coding: utf-8 -*-
"""片尾链接卡（2026-12-27 用户要求：口播里提到的链接 → 片尾以「链接 + 二维码 + 怎么用」单独出现）。

渲染一张 3840×2160 的链接卡 PNG：标题 + 大号可复制链接 + 二维码 + 1–3 步「怎么用」，
并从 4K / 1080p / 720p 三档缩图回读二维码自检（可扫才写出）。可选 --clip 直接出 30fps 静音卡段。

用法：
  python end_link_card.py --url "https://github.com/DMontgomery40/bambu-printer-mcp" \
      --title "Bambu Printer MCP" --subtitle "让 Agent 操作拓竹 A1 的开源 MCP 工具" \
      --steps "扫码或打开上面的 GitHub 链接，进入仓库看 README|把仓库链接复制给你的 Agent，告诉它：安装这个 MCP|打印机先开启 局域网模式 + 开发者模式，再按 README 填 IP / 访问码" \
      --footer "本片的安装演示见 00:57 起 · 使用前请以 GitHub 仓库 README 为准" \
      --out plan/endcard_mcp.png --clip plan/endcard_6s.mp4 --seconds 6

烧进成片（烧录 pass 里叠加，不要单独 concat 以免 SPS/PPS 不一致）：
  ffmpeg ... -i master.mp4 -loop 1 -framerate 30 -i plan/endcard_mcp.png \
    -filter_complex "[0:v]tpad=stop_mode=clone:stop_duration=6[v0];[v1]...;[v0][1:v]overlay=0:0:format=yuv420:enable='gte(t,252.366667)'[vbg];[vbg]ass=dialogue.ass,ass=chapters.ass,format=yuv420p[v];[0:a]loudnorm=...,aresample=48000,apad=pad_dur=6[a]" \
    -map "[v]" -map "[a]" -t 258.366667 ...（-t 必须给：apad 会一直补静音）
  坑：overlay 的主输入（成片）一 EOF 就停，必须先 tpad=stop_mode=clone 把主画面续够卡片的秒数，卡片才叠得上去；
  时长 = 原时长 + 卡片秒数，成片名时长标签 / 会话标题随之更新；字幕 SRT 与章节条不用加卡片段（卡上文字已烧死）。
"""
import argparse
import os
import subprocess
import sys

import numpy as np
import qrcode
from PIL import Image, ImageDraw, ImageFont

W, H = 3840, 2160
GREEN = (0, 200, 83)


def pick_font(cands):
    for p in cands:
        if os.path.isfile(p):
            return p
    raise SystemExit("找不到字体：%s" % cands)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--title", default=None)
    ap.add_argument("--subtitle", default="")
    ap.add_argument("--label", default="片尾链接 · 视频里提到的工具")
    ap.add_argument("--steps", default="", help="用 | 分隔，1–3 步")
    ap.add_argument("--footer", default="")
    ap.add_argument("--out", required=True, help="输出 PNG（3840×2160）")
    ap.add_argument("--preview", default="", help="可选 1920×1080 JPG 预览")
    ap.add_argument("--clip", default="", help="可选：输出静音卡段 mp4")
    ap.add_argument("--seconds", type=float, default=6.0)
    ap.add_argument("--cpu", action="store_true", help="--clip 用 libx264 而不是 NVENC")
    ap.add_argument("--no-decode-check", action="store_true")
    args = ap.parse_args()

    win = os.name == "nt"
    f_bold = pick_font([r"C:/Windows/Fonts/msyhbd.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
                        "/System/Library/Fonts/PingFang.ttc"])
    f_reg = pick_font([r"C:/Windows/Fonts/msyh.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                       f_bold])
    mono_c = [r"C:/Windows/Fonts/consolab.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"]
    f_mono = next((p for p in mono_c if os.path.isfile(p)), None) if win else next((p for p in mono_c if os.path.isfile(p)), f_bold)
    if not f_mono:
        f_mono = f_bold

    def font(path, size):
        return ImageFont.truetype(path, size)

    def fit(draw, s, path, size, max_w):
        while size > 24:
            f = font(path, size)
            if draw.textlength(s, font=f) <= max_w:
                return f
            size -= 2
        return font(path, size)

    url = args.url
    title = args.title or url.rstrip("/").rsplit("/", 1)[-1]
    steps = [s.strip() for s in args.steps.split("|") if s.strip()][:3]
    if not steps:
        steps = ["扫码或打开上面的链接", "把链接复制给你的 Agent / 浏览器，按页面说明操作"]

    # ---------- 背景：深绿渐变 + 左上绿光 + 点阵 ----------
    yy = np.linspace(0, 1, H)[:, None]
    xx = np.linspace(0, 1, W)[None, :]
    c0 = np.array([7, 18, 14], float)
    c1 = np.array([13, 40, 29], float)
    g = yy * 0.75 + xx * 0.25
    bg = c0[None, None, :] * (1 - g[..., None]) + c1[None, None, :] * g[..., None]

    def glow(cx, cy, rx, ry, col, strength):
        d2 = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2
        return (np.exp(-d2 * 2.2) * strength)[..., None] * np.array(col, float)[None, None, :]

    bg = bg + glow(0.10, 0.05, 0.55, 0.75, GREEN, 0.16) + glow(0.95, 1.0, 0.50, 0.60, (0, 160, 255), 0.05)
    img = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    dots = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dots)
    for y in range(96, H, 120):
        for x in range(96, W, 120):
            dd.ellipse((x - 2, y - 2, x + 2, y + 2), fill=(255, 255, 255, 16))
    img = Image.alpha_composite(img, dots)

    def overlay_draw(fn):
        nonlocal img
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fn(ImageDraw.Draw(ov))
        img = Image.alpha_composite(img, ov)

    d = ImageDraw.Draw(img)
    X0 = 180
    card_w = 1140
    card_x = W - 160 - card_w
    MAXW = card_x - X0 - 80  # 左栏最大文字宽

    # ---------- 顶部标签 ----------
    if args.label:
        f_pill = font(f_bold, 50)
        pw = d.textlength(args.label, font=f_pill)
        overlay_draw(lambda od: od.rounded_rectangle((X0, 140, X0 + pw + 96, 240), radius=50,
                                                     fill=(0, 200, 83, 34), outline=GREEN, width=4))
        d = ImageDraw.Draw(img)
        d.text((X0 + 48, 190), args.label, font=f_pill, fill=(120, 235, 175), anchor="lm")

    # ---------- 竖条 + 标题 + 副标题 ----------
    overlay_draw(lambda od: od.rounded_rectangle((X0, 322, X0 + 18, 540), radius=9, fill=GREEN))
    d = ImageDraw.Draw(img)
    f_title = fit(d, title, f_bold, 178, MAXW - 60)
    d.text((X0 + 52, 318), title, font=f_title, fill=(255, 255, 255))
    if args.subtitle:
        f_sub = fit(d, args.subtitle, f_bold, 82, MAXW - 60)
        d.text((X0 + 52, 560), args.subtitle, font=f_sub, fill=GREEN)

    # ---------- 链接 ----------
    d.text((X0, 752), "链接地址（复制或扫码）", font=font(f_reg, 52), fill=(150, 172, 162))
    f_url = fit(d, url, f_mono, 92, MAXW - 72)
    uw = d.textlength(url, font=f_url)
    overlay_draw(lambda od: od.rounded_rectangle((X0, 838, X0 + uw + 72, 1000), radius=28,
                                                 fill=(255, 255, 255, 22), outline=(255, 255, 255, 60), width=3))
    d = ImageDraw.Draw(img)
    d.text((X0 + 36, 919), url, font=f_url, fill=(255, 255, 255), anchor="lm")

    # ---------- 怎么用 ----------
    f_step = None
    for s in steps:
        f = fit(d, s, f_bold, 62, MAXW - 150)
        f_step = f if f_step is None else (f if f.size < f_step.size else f_step)
    f_step = font(f_bold, f_step.size)
    f_num = font(f_bold, 54)
    y = 1078
    for i, s in enumerate(steps, 1):
        cy = y + 46
        overlay_draw(lambda od, cy=cy: od.ellipse((X0, cy - 46, X0 + 92, cy + 46), fill=GREEN))
        d = ImageDraw.Draw(img)
        d.text((X0 + 46, cy - 2), str(i), font=f_num, fill=(6, 24, 16), anchor="mm")
        d.text((X0 + 128, cy), s, font=f_step, fill=(238, 246, 242), anchor="lm")
        y += 162

    if args.footer:
        d.text((X0, 1982), args.footer, font=font(f_reg, 46), fill=(132, 152, 144))

    # ---------- 二维码卡片 ----------
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=1, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    m = qr.get_matrix()
    n = len(m)
    px = (card_w - 150) // n
    qr_px = px * n
    cap_h = 110
    card_h = 84 + qr_px + 26 + cap_h + 64
    card_y = (H - card_h) // 2 - 30
    overlay_draw(lambda od: od.rounded_rectangle((card_x, card_y, card_x + card_w, card_y + card_h),
                                                 radius=60, fill=(247, 250, 248, 255)))
    d = ImageDraw.Draw(img)
    qx = card_x + (card_w - qr_px) // 2
    qy = card_y + 84
    for r in range(n):
        for c in range(n):
            if m[r][c]:
                d.rectangle((qx + c * px, qy + r * px, qx + (c + 1) * px - 1, qy + (r + 1) * px - 1), fill=(8, 12, 10))
    d.text((card_x + card_w // 2, qy + qr_px + 26 + cap_h // 2 - 6), "扫码打开链接",
           font=font(f_bold, 64), fill=(10, 34, 24), anchor="mm")
    host = url.split("://", 1)[-1].rstrip("/")
    if len(host) > 46:
        host = host[:45] + "…"
    d.text((card_x + card_w // 2, card_y + card_h - 44), host, font=font(f_mono, 34), fill=(92, 112, 104), anchor="mm")

    rgb = img.convert("RGB")
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    rgb.save(args.out, optimize=True)
    print("wrote %s %s %d B  qr=%dx%d modules, %dpx/module" % (args.out, rgb.size, os.path.getsize(args.out), n, n, px))
    if args.preview:
        rgb.resize((1920, 1080), Image.LANCZOS).save(args.preview, quality=90)
        print("wrote", args.preview)

    # ---------- 二维码回读自检（4K / 1080p / 720p） ----------
    if not args.no_decode_check:
        try:
            import cv2
            full = cv2.imread(args.out)
            for name, im in [("4K", full),
                             ("1080p", cv2.resize(full, (1920, 1080), interpolation=cv2.INTER_AREA)),
                             ("720p", cv2.resize(full, (1280, 720), interpolation=cv2.INTER_AREA))]:
                data, _, _ = cv2.QRCodeDetector().detectAndDecode(im)
                ok = (data == url)
                print("QR decode %-5s -> %r  %s" % (name, data, "OK" if ok else "FAIL"))
                if not ok:
                    raise SystemExit("二维码回读失败（%s）：%r" % (name, data))
        except ImportError:
            print("WARN: 没装 cv2，跳过二维码回读自检（务必用手机实测扫码）")

    # ---------- 可选：静音卡段 ----------
    if args.clip:
        secs = args.seconds
        nframes = int(round(secs * 30))
        venc = (["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]
                if args.cpu else
                ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21", "-b:v", "0",
                 "-maxrate", "25M", "-bufsize", "50M"])
        cmd = ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "30", "-i", args.out,
               "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-frames:v", str(nframes),
               "-t", "%.6f" % (nframes / 30.0)] + venc + \
              ["-pix_fmt", "yuv420p", "-r", "30", "-bf", "0", "-colorspace", "bt709",
               "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
               "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-ar", "48000", "-movflags", "+faststart", args.clip]
        subprocess.run(cmd, check=True)
        print("wrote %s (%d frames = %.3fs, silent AAC 192k)" % (args.clip, nframes, nframes / 30.0))

    if args.clip:
        print("烧录提示：用 tpad=stop_mode=clone + overlay=enable='gte(t,<原时长>)' + apad=pad_dur=<秒> + -t <总时长>，"
              "详见本脚本顶部 docstring 与 SKILL.md §16")


if __name__ == "__main__":
    main()
