#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Package the delivery folder in one command (SKILL 「交付目录」).

Builds  <base>\\上传\\  and  <base>\\原始录屏\\ :
  - 上传\\<stem>_4K_<tag>.mp4     copy of the final mp4 (tag auto from ffprobe if omitted)
  - 上传\\<stem>.srt              copy of the final SRT
  - 上传\\<stem>_封面_16x9/4x3/9x16/3x4.png   from covers/cover_169|43|916|34.png (3:4 optional)
  - 上传\\上传信息.txt            optional copy (--upload-info)
  - 原始录屏\\<raw name>          NTFS hard link to the source recording (no extra space)
and writes <project>\\delivery_manifest.txt with md5 + bytes of every delivered file.

All inputs (including --stem / --tag file-name safety) are validated, and stale entries
(anything in <base> besides 上传\\ / 原始录屏\\, or inside them but not part of this run —
e.g. an old <oldtag> mp4 after a re-cut) are rejected before anything is written, unless
--allow-extra is given.

  python scripts/package_delivery.py --base "$env:USERPROFILE/Videos/<片名>" `
      --stem "凤姐心机算尽巧凑份子，宝玉不安羞愧暗祭金钏／红楼梦42-43回" --mp4 final_subs_v2c.mp4 --srt plan/edited_v5.srt `
      --raw "$env:USERPROFILE/Videos/2026-12-20 10-11-49.mp4" --upload-info 上传信息.txt
# (PowerShell; forward slashes are fine for Python and ffmpeg on Windows)

The full-width ／ (U+FF0F) inside --stem is part of the file name, not a path separator.
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys

COVERS = [("cover_169.png", "_封面_16x9.png", True),
          ("cover_43.png", "_封面_4x3.png", True),
          ("cover_916.png", "_封面_9x16.png", True),
          ("cover_34.png", "_封面_3x4.png", False)]
BAD_NAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def md5(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _ffprobe(args):
    try:
        return subprocess.run(["ffprobe", "-v", "error"] + args, capture_output=True,
                              text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None


def _first_float(text):
    for tok in (text or "").split():
        try:
            return float(tok)
        except ValueError:
            continue
    return None


def probe_duration(path):
    """Video-stream duration in seconds (falls back to container duration); None if unknown."""
    out = _ffprobe(["-select_streams", "v:0", "-show_entries", "stream=duration",
                    "-of", "default=nw=1:nk=1", path])
    if out is not None and out.returncode == 0:
        v = _first_float(out.stdout)
        if v is not None:
            return v
    out = _ffprobe(["-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path])
    if out is not None and out.returncode == 0:
        return _first_float(out.stdout)
    return None


def dur_tag(sec):
    n = int(sec + 0.5)
    m, s = divmod(n, 60)
    h, m = divmod(m, 60)
    return ("%dh%02dm%02ds" % (h, m, s)) if h else ("%dm%02ds" % (m, s))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--project", default=".", help="project dir (manifest goes here; covers default here)")
    ap.add_argument("--base", required=True, help="delivery folder, e.g. ...\\Videos\\<片名>")
    ap.add_argument("--stem", required=True, help="title stem, e.g. 主题，副题／红楼梦42-43回")
    ap.add_argument("--mp4", required=True, help="final video (project-relative or absolute)")
    ap.add_argument("--srt", required=True, help="final SRT (project-relative or absolute)")
    ap.add_argument("--tag", default="", help="duration tag like 7m58s (default: from ffprobe, rounded to s)")
    ap.add_argument("--res-tag", default="4K", help="resolution tag in the mp4 name (default: 4K, e.g. 1080p)")
    ap.add_argument("--covers-dir", default="", help="dir with cover_169/43/916/34.png (default <project>/covers)")
    ap.add_argument("--raw", default="", help="source recording to hard-link into 原始录屏\\")
    ap.add_argument("--upload-info", default="", help="上传信息.txt to copy into 上传\\")
    ap.add_argument("--manifest", default="", help="default <project>/delivery_manifest.txt")
    ap.add_argument("--no-verify-md5", action="store_true", help="skip md5 re-read check after copy")
    ap.add_argument("--allow-extra", action="store_true",
                    help="tolerate files in 上传\\/原始录屏\\ that are not part of this run")
    args = ap.parse_args()

    proj = os.path.abspath(args.project)
    base = os.path.abspath(args.base)
    up = os.path.join(base, "上传")
    rawdir = os.path.join(base, "原始录屏")

    def ab(p):
        return p if os.path.isabs(p) else os.path.join(proj, p)

    def check_name_part(label, v):
        if (not v or BAD_NAME_RE.search(v) or v in (".", "..") or v != v.strip() or v.endswith(".")):
            sys.exit("invalid %s %r: must be a plain file-name part (no path separators or < > : \" | ? *, "
                     "no leading/trailing spaces or trailing dot); use the full-width ／ instead of /." % (label, v))

    # ---- validate every input before creating or copying anything ----
    check_name_part("--stem", args.stem)
    mp4 = ab(args.mp4)
    srt = ab(args.srt)
    if not os.path.isfile(mp4):
        sys.exit("missing mp4: " + mp4)
    if not os.path.isfile(srt):
        sys.exit("missing srt: " + srt)
    tag = args.tag
    if not tag:
        d = probe_duration(mp4)
        if d is None:
            sys.exit("ffprobe failed: pass --tag explicitly")
        tag = dur_tag(d)
    check_name_part("--tag", tag)
    check_name_part("--res-tag", args.res_tag)
    covers_dir = ab(args.covers_dir) if args.covers_dir else os.path.join(proj, "covers")

    jobs = [(mp4, os.path.join(up, "%s_%s_%s.mp4" % (args.stem, args.res_tag, tag))),
            (srt, os.path.join(up, "%s.srt" % args.stem))]
    for src_name, dst_suffix, required in COVERS:
        src = os.path.join(covers_dir, src_name)
        if os.path.isfile(src):
            jobs.append((src, os.path.join(up, args.stem + dst_suffix)))
        elif required:
            sys.exit("missing cover: " + src)
        else:
            print("skip optional cover:", src)
    if args.upload_info:
        ui = ab(args.upload_info)
        if not os.path.isfile(ui):
            sys.exit("missing upload info: " + ui)
        jobs.append((ui, os.path.join(up, "上传信息.txt")))
    raw = ab(args.raw) if args.raw else ""
    if raw and not os.path.isfile(raw):
        sys.exit("missing raw recording: " + raw)

    # ---- stale / extra entries from earlier runs: reject before anything is written ----
    raw_dst = os.path.join(rawdir, os.path.basename(raw)) if raw else ""
    expected = {os.path.abspath(dst) for _, dst in jobs}
    if raw_dst:
        expected.add(os.path.abspath(raw_dst))
    extras = []
    if os.path.isdir(base):
        for name in sorted(os.listdir(base)):
            if name not in ("上传", "原始录屏"):
                extras.append(os.path.join(base, name))
    for root in (up, rawdir):
        if os.path.isdir(root):
            for name in sorted(os.listdir(root)):
                p = os.path.join(root, name)
                if os.path.abspath(p) not in expected or not os.path.isfile(p):
                    extras.append(p)
    for p in extras:
        print("EXTRA (not from this run): %s" % p)
    if extras and not args.allow_extra:
        sys.exit("delivery folder contains entries that are not part of this run (交付目录只留 上传\\ 与 原始录屏\\，"
                 "上传夹不放多版本); remove them or pass --allow-extra")

    # ---- raw hard link first (fails cleanly before 上传 is populated) ----
    if raw:
        os.makedirs(rawdir, exist_ok=True)
        if os.path.exists(raw_dst):
            if not os.path.samefile(raw, raw_dst):
                sys.exit("原始录屏 already has a different file with the same name: " + raw_dst)
        else:
            try:
                os.link(raw, raw_dst)
            except OSError as e:
                sys.exit("hard link failed (%s). Move the raw recording into 原始录屏 yourself." % e)
        print("raw link %s -> %s" % (raw, raw_dst))

    # ---- copies ----
    os.makedirs(up, exist_ok=True)
    for src, dst in jobs:
        if os.path.exists(dst) and os.path.samefile(src, dst):
            print("already in place %s" % dst)
            continue
        shutil.copyfile(src, dst)
        if not args.no_verify_md5 and md5(src) != md5(dst):
            sys.exit("md5 mismatch after copy: " + dst)
        print("copied %10d  %s" % (os.path.getsize(dst), dst))

    # ---- manifest (this run's files only) ----
    rows = []
    for p in [dst for _, dst in jobs] + ([raw_dst] if raw_dst else []):
        rows.append("%s  %12d  %s" % (md5(p), os.path.getsize(p), os.path.relpath(p, base)))
    manifest = ab(args.manifest) if args.manifest else os.path.join(proj, "delivery_manifest.txt")
    with open(manifest, "w", encoding="utf-8") as f:
        f.write("md5                             bytes  file\n")
        f.write("\n".join(rows) + "\n")
    print("\n".join(rows))
    print("wrote", manifest)


if __name__ == "__main__":
    main()
