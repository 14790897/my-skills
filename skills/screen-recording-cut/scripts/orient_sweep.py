# -*- coding: utf-8 -*-
"""Orientation sweep of raw A (stored frames, -noautorotate): one frame per kept A piece
plus one frame every 30 s of the whole recording; writes labelled contact sheets.

  python orient_sweep.py --raw <rawA> --plan plan/segments.round3.json --outdir frames/orient_sweep --mode both
"""
import argparse
import json
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

FPS = 30.0


def grab(raw, t, out, tw=320, th=180):
    r = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-noautorotate', '-ss', '%.3f' % max(0.0, t),
                        '-i', raw, '-frames:v', '1', '-vf', 'scale=%d:%d' % (tw, th), '-q:v', '4', out],
                       capture_output=True, text=True)
    return r.returncode == 0 and os.path.exists(out)


def sheet(files, labels, out, cols=6, tw=320, th=180):
    rows = (len(files) + cols - 1) // cols
    im = Image.new('RGB', (cols * tw, rows * th), (20, 20, 20))
    dr = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype('C:/Windows/Fonts/arial.ttf', 16)
    except Exception:
        font = None
    for k, (f, lab) in enumerate(zip(files, labels)):
        x, y = (k % cols) * tw, (k // cols) * th
        try:
            tile = Image.open(f).convert('RGB').resize((tw, th))
            im.paste(tile, (x, y))
        except Exception:
            pass
        dr.rectangle([x, y, x + 118, y + 20], fill=(0, 0, 0))
        dr.text((x + 3, y + 1), lab, fill=(255, 255, 0), font=font)
    im.save(out, quality=85)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--raw', required=True)
    ap.add_argument('--plan', required=True)
    ap.add_argument('--outdir', required=True)
    ap.add_argument('--mode', choices=['pieces', 'timeline', 'both'], default='both')
    ap.add_argument('--total', type=float, default=5605.7)
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    jobs = []
    if a.mode in ('pieces', 'both'):
        plan = json.load(open(a.plan, encoding='utf-8'))
        for i, p in enumerate(plan['pieces']):
            if p['src'] != 'A':
                continue
            t = (p['f0'] + p['N'] // 2) / FPS
            jobs.append(('pieces', 'pc%03d' % i, t))
    if a.mode in ('timeline', 'both'):
        t = 0.0
        while t < a.total:
            jobs.append(('timeline', 'tl%04d' % int(t), t))
            t += 30.0
    print('jobs', len(jobs), flush=True)
    sheets = {}
    for kind, name, t in jobs:
        out = os.path.join(a.outdir, '%s_%s.jpg' % (kind, name))
        ok = grab(a.raw, t, out)
        if not ok:
            print('FAIL', name, t, flush=True)
        sheets.setdefault(kind, []).append((out, '%s %.1fs' % (name, t)))
    for kind, items in sheets.items():
        per = 30
        for s in range(0, len(items), per):
            chunk = items[s:s + per]
            so = os.path.join(a.outdir, 'sheet_%s_%02d.jpg' % (kind, s // per + 1))
            sheet([c[0] for c in chunk], [c[1] for c in chunk], so)
            print('wrote', so, len(chunk), flush=True)


if __name__ == '__main__':
    main()
