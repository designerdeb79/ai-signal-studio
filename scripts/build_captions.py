"""Generate HyperFrames word-synced captions.html from edge-tts word timings JSON.

Usage:
    python scripts/build_captions.py --timings ep01/assets/audio/ep01-voice.timings.json --out ep01/compositions/captions.html
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path


def group_words(words: list[dict], max_words: int = 5, max_gap: float = 0.45) -> list[list[dict]]:
    merged: list[dict] = []
    for w in words:
        if merged and merged[-1]["word"] == "@":
            merged[-1] = {
                "word": "@" + w["word"],
                "start": merged[-1]["start"],
                "duration": round(w["end"] - merged[-1]["start"], 3),
                "end": w["end"],
            }
        else:
            merged.append(dict(w))

    groups: list[list[dict]] = []
    current: list[dict] = []
    for w in merged:
        if current:
            gap = w["start"] - current[-1]["end"]
            if len(current) >= max_words or gap > max_gap:
                groups.append(current)
                current = []
        current.append(w)
    if current:
        groups.append(current)
    return groups


def render_captions_html(groups: list[list[dict]]) -> str:
    group_blocks: list[str] = []
    box_meta: list[str] = []
    word_meta: list[str] = []

    w_idx = 0
    for g_idx, grp in enumerate(groups, start=1):
        start = round(max(0.0, grp[0]["start"] - 0.04), 3)
        raw_end = round(grp[-1]["end"] + 0.14, 3)
        if g_idx < len(groups):
            next_start = round(max(0.0, groups[g_idx][0]["start"] - 0.04), 3)
            end = round(min(raw_end, next_start - 0.04), 3)
        else:
            end = raw_end
        end = max(start + 0.22, end)
        dur = round(end - start, 3)

        spans: list[str] = []
        for w in grp:
            safe_word = html.escape(w["word"])
            spans.append(f'        <span id="w{w_idx}" class="word">{safe_word}</span>')
            word_meta.append(
                f'      {{ sel: "#w{w_idx}", start: {w["start"]:.3f}, end: {w["end"]:.3f} }}'
            )
            w_idx += 1

        group_blocks.append(
            f'    <div id="cap-group-{g_idx}" class="clip cap-group" data-start="{start:.3f}" data-duration="{dur:.3f}" data-track-index="0">\n'
            f'      <div id="cap-box-{g_idx}" class="cap-box">\n'
            + "\n".join(spans)
            + "\n      </div>\n    </div>"
        )
        box_meta.append(f'      {{ id: "#cap-box-{g_idx}", start: {start:.3f}, end: {end:.3f} }}')

    return f"""<template>
  <style>
    #root {{
      position: absolute;
      inset: 0;
      overflow: visible;
      pointer-events: none;
    }}
    .cap-group {{
      position: absolute;
      left: 84px;
      width: 912px;
      top: 1320px;
      min-height: 110px;
      display: flex;
      align-items: center;
      justify-content: center;
      text-align: center;
      overflow: visible;
    }}
    .cap-box {{
      display: inline-flex;
      flex-wrap: wrap;
      justify-content: center;
      align-items: baseline;
      gap: 6px 14px;
      padding: 16px 30px;
      border-radius: 22px;
      background: rgba(20, 20, 19, 0.92);
      border: 1.5px solid rgba(255, 255, 255, 0.14);
      box-shadow: 0 16px 36px rgba(20, 20, 19, 0.24);
      overflow: visible;
      opacity: 0;
    }}
    .word {{
      display: inline-block;
      font-family: "Plus Jakarta Sans", "Segoe UI", sans-serif;
      font-size: 46px;
      font-weight: 800;
      line-height: 1.2;
      letter-spacing: -0.02em;
      color: rgba(250, 248, 244, 0.56);
    }}
  </style>

  <div id="root" data-composition-id="captions" data-width="1080" data-height="1920">
{chr(10).join(group_blocks)}
  </div>

  <script>
    window.__timelines = window.__timelines || {{}};
    const tl = gsap.timeline({{ paused: true }});

    const boxes = [
{chr(10).join([b + "," for b in box_meta])}
    ];

    boxes.forEach((b) => {{
      const fadeOutAt = Math.max(b.start + 0.12, b.end - 0.12);
      tl.fromTo(b.id, {{ opacity: 0, y: 10 }}, {{ opacity: 1, y: 0, duration: 0.10, ease: "power2.out" }}, b.start);
      tl.to(b.id, {{ opacity: 0, duration: 0.12, ease: "power2.in" }}, fadeOutAt);
    }});

    const words = [
{chr(10).join([w + "," for w in word_meta])}
    ];

    words.forEach((w) => {{
      const wordDur = Math.max(0.08, w.end - w.start);
      tl.to(w.sel, {{ color: "#ffffff", duration: 0.06, ease: "power2.out" }}, w.start);
      tl.to(w.sel, {{ color: "#e85d2a", duration: 0.08 }}, w.start + wordDur * 0.72);
    }});

    window.__timelines["captions"] = tl;
    tl.seek(0);
  </script>
</template>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Build HyperFrames captions.html from timings JSON")
    parser.add_argument("--timings", type=Path, required=True, help="Path to *.timings.json")
    parser.add_argument("--out", type=Path, required=True, help="Output captions.html path")
    parser.add_argument("--max-words", type=int, default=5, help="Max words per caption pill")
    args = parser.parse_args()

    payload = json.loads(args.timings.read_text(encoding="utf-8"))
    groups = group_words(payload["words"], max_words=args.max_words)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_captions_html(groups), encoding="utf-8")
    print(f"Generated {args.out} ({len(groups)} caption pills, {len(payload['words'])} words)")


if __name__ == "__main__":
    main()
