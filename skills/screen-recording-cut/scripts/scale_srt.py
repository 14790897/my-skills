# -*- coding: utf-8 -*-
"""Scale every cue in an SRT by a constant factor."""
import io, re, sys

src, out, factor = sys.argv[1], sys.argv[2], float(sys.argv[3])


def fmt(v):
    ms = max(0, int(round(v * 1000)))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


txt = io.open(src, encoding="utf-8-sig").read().replace("\r\n", "\n")
blocks = [b for b in re.split(r"\n\s*\n", txt.strip()) if b.strip()]
outb = []
n = 0
for b in blocks:
    lines = b.split("\n")
    idx = next((i for i, l in enumerate(lines) if "-->" in l), None)
    if idx is None:
        continue
    m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", lines[idx])
    g = [int(x) for x in m.groups()]
    a = (g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0) * factor
    e = (g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0) * factor
    lines[idx] = "%s --> %s" % (fmt(a), fmt(e))
    outb.append("\n".join(lines))
    n += 1

with io.open(out, "w", encoding="utf-8") as f:
    for i, b in enumerate(outb, 1):
        body = b.split("\n")
        body[0] = str(i) if body[0].strip().isdigit() else body[0]
        f.write("\n".join(body) + "\n\n")
print("wrote", out, n, "cues, factor %.7f" % factor)
