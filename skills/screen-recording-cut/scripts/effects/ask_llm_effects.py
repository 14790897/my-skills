#!/usr/bin/env python3
"""Ask a multimodal LLM (Kimi / any OpenAI-compatible endpoint) to design the
motion-effects plan for a finished, subtitle-burned screen recording.

Inputs: numbered SRT cues + a contact sheet + a few key frames.
Output: the model's JSON plan, saved verbatim (parse/validate afterwards).

Moonshot quirks this script handles:
- kimi-k3.1-pro(-highspeed) defaults to max reasoning: with a small max_tokens
  it burns everything on reasoning_content and returns finish=length with empty
  content. Pass --no-thinking (recommended) or raise --max-tokens a lot.
- temperature: 1 is required with thinking on, 0.6 with thinking off.
- Streaming (SSE) is used so a long generation never hits a read timeout.

Usage:
  set KIMI_KEY=sk-...            (PowerShell: $env:KIMI_KEY="sk-...")
  python ask_llm_effects.py --srt dialogue_final.srt \
      --frames-dir kimi/effects/frames --template prompt_template.md \
      --out kimi/effects/kimi_plan_raw.txt --no-thinking
"""
import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.request


def parse_srt(path):
    with open(path, encoding="utf-8-sig") as f:
        text = f.read().replace("\r\n", "\n")
    cues = []
    for b in re.split(r"\n\s*\n", text.strip()):
        lines = [l for l in b.split("\n") if l.strip()]
        if len(lines) < 3:
            continue

        def sec(s):
            s = s.strip().replace(",", ".")
            h, m, sec = s.split(":")
            return int(h) * 3600 + int(m) * 60 + float(sec)

        t0, t1 = lines[1].split("-->")
        cues.append((int(lines[0].strip()), sec(t0), sec(t1),
                     " ".join(l.strip() for l in lines[2:])))
    return cues


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--srt", required=True, help="成片时间轴字幕（编号即 cue）")
    ap.add_argument("--frames-dir", required=True,
                    help="参考帧目录；按文件名排序附加。建议 contact.jpg + k*.jpg")
    ap.add_argument("--template", required=True,
                    help="提示词模板；模板里的字幕占位符会被替换为带编号的字幕表")
    ap.add_argument("--out", required=True, help="模型输出原文保存路径")
    ap.add_argument("--base-url", default="https://api.moonshot.cn/v1/chat/completions")
    ap.add_argument("--model", default="kimi-k3.1-pro-highspeed")
    ap.add_argument("--key-env", default="KIMI_KEY")
    ap.add_argument("--max-tokens", type=int, default=16384)
    ap.add_argument("--no-thinking", action="store_true",
                    help="关闭思考（k3.1-pro 输出正文必需；temperature 自动 0.6）")
    ap.add_argument("--temperature", type=float, default=None,
                    help="默认：thinking 开 1 / 关 0.6")
    ap.add_argument("--extra", default="", help="附加到用户消息末尾的补充说明")
    args = ap.parse_args()

    key = os.environ.get(args.key_env)
    if not key:
        print(f"missing env {args.key_env}", file=sys.stderr)
        sys.exit(2)

    cues = parse_srt(args.srt)
    cue_text = "\n".join(f"[cue {i}] {a:07.2f}–{b:07.2f}  {t}"
                         for i, a, b, t in cues)
    template = open(args.template, encoding="utf-8").read()
    prompt = template.replace("%CUES%", cue_text)
    if args.extra:
        prompt += "\n\n" + args.extra

    images = []
    for name in sorted(os.listdir(args.frames_dir)):
        if name.lower().endswith((".jpg", ".jpeg", ".png")):
            images.append(os.path.join(args.frames_dir, name))
    if not images:
        print("no images in --frames-dir", file=sys.stderr)
        sys.exit(2)

    content = [{"type": "text", "text": prompt}]
    for p in images:
        mime = "image/png" if p.lower().endswith(".png") else "image/jpeg"
        b64 = base64.b64encode(open(p, "rb").read()).decode()
        content.append({"type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"}})

    temperature = args.temperature if args.temperature is not None else (
        0.6 if args.no_thinking else 1)
    payload = {
        "model": args.model,
        "messages": [{"role": "user", "content": content}],
        "temperature": temperature,
        "max_tokens": args.max_tokens,
        "stream": True,
    }
    if args.no_thinking:
        payload["thinking"] = {"type": "disabled"}

    req = urllib.request.Request(
        args.base_url,
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {key}",
                 "Content-Type": "application/json"},
    )

    text_parts, reason_parts = [], []
    finish, usage = None, {}
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                chunk = line[5:].strip()
                if chunk == "[DONE]":
                    break
                obj = json.loads(chunk)
                choice = obj.get("choices", [{}])[0]
                delta = choice.get("delta", {}) or {}
                if delta.get("reasoning_content"):
                    reason_parts.append(delta["reasoning_content"])
                if delta.get("content"):
                    text_parts.append(delta["content"])
                if choice.get("finish_reason"):
                    finish = choice["finish_reason"]
                if obj.get("usage"):
                    usage = obj["usage"]
                if len(text_parts) and len(text_parts) % 200 == 0:
                    print(".", end="", flush=True)
    except urllib.error.HTTPError as e:
        print("HTTP", e.code)
        print(e.read().decode("utf-8", "replace")[:4000])
        sys.exit(1)

    text = "".join(text_parts)
    reasoning = "".join(reason_parts)
    open(args.out, "w", encoding="utf-8").write(text)
    open(args.out + ".reasoning.txt", "w", encoding="utf-8").write(reasoning)
    print()
    print("finish:", finish, "| content chars:", len(text),
          "| reasoning chars:", len(reasoning))
    if usage:
        print("usage:", json.dumps(usage, ensure_ascii=False))
    if not text.strip():
        print("EMPTY CONTENT — thinking likely burned max_tokens; "
              "rerun with --no-thinking or raise --max-tokens", file=sys.stderr)
        sys.exit(3)
    print(text[:1500])


if __name__ == "__main__":
    main()
