# -*- coding: utf-8 -*-
"""raw ASR SRT vs corrected SRT character-level deletion gate（字幕校对稿门禁，SKILL §3.2）.

usage: python raw_patched_diff_gate.py lecture.srt lecture.patched.srt \
           [--delete 12,391,478,479] [--min 2] [--no-whitelist]

对齐：按 cue 起止时间（±0.02s）一一配对；raw 有而校对稿没有对应 cue 的记为 RAW-ONLY（失败）。
正文：非标点字符 difflib 字符 diff；raw 有而校对稿没有的连续片段（delete/replace 的 raw 侧）
≥ --min 字全部列出，逐条人工确认是「同音改字/缩写」还是「内容被删」。
白名单只豁免纯语气词（嗯/啊/呃/哦/哎/诶/就是/那个/这个）；--no-whitelist 关闭，--allow 追加豁免词。
退出码 0=没有未解释的差异；1=有（不得继续进入剪辑/烧录）。
"""
import argparse
import difflib
import io
import re
import sys

DEFAULT_WHITELIST = ['嗯', '啊', '呃', '哦', '哎', '诶', '就是', '那个', '这个']


def parse_srt(path):
    txt = io.open(path, encoding='utf-8-sig', errors='replace').read().replace('\r\n', '\n')
    cues = []
    for b in re.split(r'\n\s*\n', txt.strip()):
        L = [x for x in b.split('\n') if x.strip()]
        if len(L) < 3:
            continue
        m = re.match(r'(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)', L[1])
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        st = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        en = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        cues.append((st, en, ' '.join(L[2:])))
    return cues


def nz(s):
    return re.sub(r'[^一-鿿A-Za-z0-9]', '', s)


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='raw ASR SRT → 校对稿 SRT 字符级删除审计')
    ap.add_argument('raw', help='raw Fun-ASR SRT（如 lecture.srt）')
    ap.add_argument('patched', help='校对稿 SRT（如 lecture.patched.srt）')
    ap.add_argument('--delete', default='', help='有意整条删除的 raw cue 序号（1 起，逗号分隔）')
    ap.add_argument('--min', type=int, default=2, help='报告的最短 raw 侧片段字数（默认 2）')
    ap.add_argument('--no-whitelist', action='store_true', help='关闭语气词白名单（所有差异都报）')
    ap.add_argument('--allow', default='', help='额外豁免的纯语气词/短语（逗号分隔）')
    args = ap.parse_args()

    white = set()
    if not args.no_whitelist:
        white = set(DEFAULT_WHITELIST) | {x for x in args.allow.split(',') if x}
    drop = set(int(x) for x in args.delete.split(',') if x.strip())

    raw = parse_srt(args.raw)
    pat = parse_srt(args.patched)
    used = set()
    bad = 0
    for i, (st, en, rtxt) in enumerate(raw, 1):
        if i in drop:
            continue
        hit = None
        for j, (s2, e2, t2) in enumerate(pat):
            if j not in used and abs(s2 - st) < 0.02 and abs(e2 - en) < 0.02:
                hit = j
                break
        if hit is None:
            print('RAW-ONLY cue %d %7.2f-%7.2f %s' % (i, st, en, rtxt))
            bad += 1
            continue
        used.add(hit)
        ptxt = pat[hit][2]
        a, b = nz(rtxt), nz(ptxt)
        sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
        spans = []
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag in ('delete', 'replace') and (i2 - i1) >= args.min:
                s = a[i1:i2]
                if s in white:
                    continue
                spans.append(s)
        if spans:
            bad += 1
            print('cue %3d %7.2f | 删: %s' % (i, st, ' / '.join(spans)))
            print('    raw : %s' % rtxt)
            print('    corr: %s' % ptxt)
    print('flagged %d cue(s)' % bad)
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
