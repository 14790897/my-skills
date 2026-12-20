#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Resize verified raw covers to platform sizes and name them for package_delivery.py.

  python scripts/resize_covers.py --out-dir covers --thumb-dir covers/thumb `
      --in 169=covers/raw/cover_169_v1_raw.png --in 43=covers/raw/cover_43_v1_raw.png `
      --in 916=covers/raw/cover_916_v1b_raw.png --in 34=covers/raw/cover_34_v1_raw.png

Writes covers/cover_169.png (1920x1080), cover_43.png (1440x1080), cover_916.png (1080x1920),
cover_34.png (1080x1440) with Lanczos (ImageOps.fit, centered) and 320px thumbnails when
--thumb-dir is given. 3:4 (34) is optional (169 / 43 / 916 are required); when 34 is
not given, a cover_34.png (and its thumbnail) left by an earlier run is removed.
"""
import argparse
import os

from PIL import Image, ImageOps

SIZES = {"169": (1920, 1080), "43": (1440, 1080), "916": (1080, 1920), "34": (1080, 1440)}
REQUIRED = ("169", "43", "916")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--in", dest="inputs", action="append", default=[], metavar="TAG=PATH",
                    help="raw cover per tag, repeatable: 169 / 43 / 916 / 34")
    ap.add_argument("--out-dir", default="covers", help="output dir for cover_<tag>.png (default covers)")
    ap.add_argument("--thumb-dir", default="", help="optional dir for 320px thumbnails")
    args = ap.parse_args()
    ins = {}
    for item in args.inputs:
        if "=" not in item:
            raise SystemExit("--in expects TAG=PATH, got %r" % item)
        tag, p = item.split("=", 1)
        if tag not in SIZES:
            raise SystemExit("unknown tag %r (use 169 / 43 / 916 / 34)" % tag)
        if not os.path.isfile(p):
            raise SystemExit("missing raw cover: " + p)
        ins[tag] = p
    for tag in REQUIRED:
        if tag not in ins:
            raise SystemExit("missing required --in %s=..." % tag)
    os.makedirs(args.out_dir, exist_ok=True)
    if args.thumb_dir:
        os.makedirs(args.thumb_dir, exist_ok=True)
    for tag in ("169", "43", "916", "34"):
        if tag not in ins:
            stale = [os.path.join(d, "cover_%s.png" % tag) for d in (args.out_dir, args.thumb_dir) if d]
            removed = [p for p in stale if os.path.isfile(p)]
            for p in removed:
                os.remove(p)
            print("skip optional cover:", tag, ("(removed stale %s)" % ", ".join(removed)) if removed else "")
            continue
        w, h = SIZES[tag]
        im = Image.open(ins[tag]).convert("RGB")
        out = ImageOps.fit(im, (w, h), Image.LANCZOS, centering=(0.5, 0.5))
        dst = os.path.join(args.out_dir, "cover_%s.png" % tag)
        out.save(dst)
        msg = "%s %dx%d from %dx%d" % (dst, w, h, im.size[0], im.size[1])
        if args.thumb_dir:
            th = out.copy()
            th.thumbnail((320, 320), Image.LANCZOS)
            th.save(os.path.join(args.thumb_dir, "cover_%s.png" % tag))
            msg += " thumb %dx%d" % th.size
        print(msg)


if __name__ == "__main__":
    main()
