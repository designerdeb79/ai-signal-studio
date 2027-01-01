#!/usr/bin/env python3
"""Reusable 9:16 vertical short renderer for ai-signal-studio.

Generates per-scene neural voiceovers (edge-tts with espeak-ng fallback),
designer-grade 1080x1920 storyboard frames (Pillow + Inter OpenType),
4:5 & 9:16 covers, a 3x2 contact sheet, SRT & word-highlighted ASS captions,
subtle ambient audio bed + transition cues, and a final H.264/AAC MP4 via FFmpeg.

Usage:
    python3 scripts/render_episode.py \
        --episode episodes/ep-02-ai-skill-stack-2027 \
        --variant all
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import shutil
import struct
import subprocess
import sys
import time
import wave
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

WIDTH = 1080
HEIGHT = 1920
FPS = 30
SAMPLE_RATE = 48000
SCENE_PAD_SECONDS = 0.22
LEAD_IN_SECONDS = 0.10
TAIL_HOLD_SECONDS = 0.70

# Palette (matches 9:16 obsidian editorial backdrops)
COLORS = {
    "bg": (7, 12, 24),
    "surface": (13, 21, 38, 214),
    "surface_strong": (15, 25, 46, 232),
    "border": (148, 163, 184, 72),
    "border_strong": (148, 163, 184, 115),
    "text": (248, 250, 252),
    "muted": (148, 163, 184),
    "dim": (100, 116, 139),
    "cyan": (56, 189, 248),
    "emerald": (52, 211, 153),
    "amber": (245, 158, 11),
    "coral": (251, 113, 133),
    "violet": (167, 139, 250),
    "white": (255, 255, 255),
}

FONT_CANDIDATES = {
    "black": [
        "/usr/share/fonts/opentype/inter/InterDisplay-Black.otf",
        "/usr/share/fonts/opentype/inter/Inter-Black.otf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/seguibl.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ],
    "extrabold": [
        "/usr/share/fonts/opentype/inter/InterDisplay-ExtraBold.otf",
        "/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ],
    "bold": [
        "/usr/share/fonts/opentype/inter/Inter-Bold.otf",
        "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ],
    "semibold": [
        "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf",
        "/usr/share/fonts/opentype/inter/InterDisplay-SemiBold.otf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/seguisb.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
    ],
    "medium": [
        "/usr/share/fonts/opentype/inter/Inter-Medium.otf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ],
}

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def get_font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    key = (weight, size)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    for path in FONT_CANDIDATES.get(weight, FONT_CANDIDATES["bold"]):
        if Path(path).exists():
            font = ImageFont.truetype(path, size)
            _FONT_CACHE[key] = font
            return font
    return ImageFont.load_default()


def color_of(name: str | tuple[int, ...], default: str = "cyan") -> tuple[int, ...]:
    if isinstance(name, tuple):
        return name
    return COLORS.get(name, COLORS[default])


def wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for word in words[1:]:
        cand = f"{cur} {word}"
        if draw.textlength(cand, font=font) <= max_width:
            cur = cand
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return lines


def fit_font(
    draw: ImageDraw.ImageDraw,
    text: str,
    weight: str,
    max_width: int,
    start_size: int,
    min_size: int = 24,
    max_lines: int = 2,
) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    for size in range(start_size, min_size - 1, -2):
        font = get_font(weight, size)
        lines = wrap_text(draw, text, font, max_width)
        if len(lines) <= max_lines and all(
            draw.textlength(line, font=font) <= max_width for line in lines
        ):
            return font, lines
    font = get_font(weight, min_size)
    return font, wrap_text(draw, text, font, max_width)


def draw_centered_lines(
    draw: ImageDraw.ImageDraw,
    cx: float,
    y: float,
    lines: list[str],
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, ...],
    line_gap: float = 1.12,
) -> float:
    ascent, descent = font.getmetrics()
    step = (ascent + descent) * line_gap
    for i, line in enumerate(lines):
        w = draw.textlength(line, font=font)
        draw.text((cx - w / 2, y + i * step), line, font=font, fill=fill)
    return y + len(lines) * step


def draw_rounded_card(
    img: Image.Image,
    box: tuple[int, int, int, int],
    radius: int = 34,
    fill: tuple[int, ...] | None = None,
    outline: tuple[int, ...] | None = None,
    outline_width: int = 2,
    glow_color: tuple[int, ...] | None = None,
) -> None:
    x0, y0, x1, y1 = box
    if glow_color is not None:
        glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gd.rounded_rectangle(
            (x0 - 8, y0 - 8, x1 + 8, y1 + 8),
            radius=radius + 8,
            outline=glow_color[:3] + (68,),
            width=10,
        )
        glow = glow.filter(ImageFilter.GaussianBlur(14))
        img.alpha_composite(glow)

    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.rounded_rectangle(
        box,
        radius=radius,
        fill=fill or COLORS["surface"],
        outline=outline or COLORS["border"],
        width=outline_width,
    )
    img.alpha_composite(layer)


def draw_pill(
    img: Image.Image,
    cx: float,
    y: float,
    text: str,
    font: ImageFont.FreeTypeFont,
    fg: tuple[int, ...],
    bg: tuple[int, ...],
    outline: tuple[int, ...] | None = None,
    pad_x: int = 28,
    pad_y: int = 12,
) -> tuple[int, int, int, int]:
    tmp = ImageDraw.Draw(img)
    tw = tmp.textlength(text, font=font)
    bbox = font.getbbox(text)
    th = bbox[3] - bbox[1]
    x0 = int(cx - tw / 2 - pad_x)
    x1 = int(cx + tw / 2 + pad_x)
    y0 = int(y)
    y1 = int(y + th + pad_y * 2)
    radius = (y1 - y0) // 2

    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.rounded_rectangle((x0, y0, x1, y1), radius=radius, fill=bg, outline=outline, width=2 if outline else 0)
    ld.text((cx - tw / 2, y0 + pad_y - bbox[1]), text, font=font, fill=fg)
    img.alpha_composite(layer)
    return (x0, y0, x1, y1)


def prepare_backdrop(backdrop_path: Path | None, darken: float = 0.28) -> Image.Image:
    if backdrop_path and backdrop_path.exists():
        raw = Image.open(backdrop_path).convert("RGB")
        src_w, src_h = raw.size
        target_ratio = WIDTH / HEIGHT
        src_ratio = src_w / src_h
        if src_ratio > target_ratio:
            new_w = int(src_h * target_ratio)
            left = (src_w - new_w) // 2
            raw = raw.crop((left, 0, left + new_w, src_h))
        else:
            new_h = int(src_w / target_ratio)
            top = (src_h - new_h) // 2
            raw = raw.crop((0, top, src_w, top + new_h))
        base = raw.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS).convert("RGBA")
    else:
        base = Image.new("RGBA", (WIDTH, HEIGHT), COLORS["bg"] + (255,))

    # Subtle darkening veil + soft center readability wash
    veil = Image.new("RGBA", (WIDTH, HEIGHT), (5, 9, 18, int(255 * darken)))
    base.alpha_composite(veil)
    return base


def draw_chrome(
    img: Image.Image,
    brand: str,
    episode_label: str,
    region_badge: str,
    scene_index: int,
    total_scenes: int,
    accent: tuple[int, ...],
    source_note: str | None,
) -> None:
    # Subtle top studio header bar (safe below 120px chrome)
    header_y = 148
    tag_font = get_font("bold", 25)
    left_text = f"{brand}  ·  {episode_label}"
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    # Signal dot
    ld.ellipse((78, header_y + 11, 92, header_y + 25), fill=accent + (255,))
    ld.text((108, header_y + 2), left_text, font=tag_font, fill=(226, 232, 240, 235))
    img.alpha_composite(layer)

    badge_font = get_font("extrabold", 22)
    bw = ImageDraw.Draw(img).textlength(region_badge, font=badge_font)
    bx_cx = WIDTH - 78 - bw / 2 - 20
    draw_pill(
        img,
        bx_cx,
        header_y - 4,
        region_badge,
        badge_font,
        fg=accent + (255,),
        bg=accent[:3] + (34,),
        outline=accent[:3] + (140,),
        pad_x=20,
        pad_y=9,
    )

    # Top progress segments
    seg_y = 118
    gap = 10
    total_w = WIDTH - 156
    seg_w = (total_w - gap * (total_scenes - 1)) / total_scenes
    pl = Image.new("RGBA", img.size, (0, 0, 0, 0))
    pd = ImageDraw.Draw(pl)
    for i in range(total_scenes):
        x0 = 78 + i * (seg_w + gap)
        x1 = x0 + seg_w
        fill = accent + (235,) if i <= scene_index else (255, 255, 255, 48)
        pd.rounded_rectangle((x0, seg_y, x1, seg_y + 6), radius=3, fill=fill)
    img.alpha_composite(pl)

    # Source citation pill right above caption safe zone
    if source_note:
        src_font = get_font("semibold", 22)
        draw_pill(
            img,
            WIDTH / 2,
            1288,
            source_note,
            src_font,
            fg=(203, 213, 225, 230),
            bg=(10, 16, 30, 195),
            outline=(148, 163, 184, 64),
            pad_x=24,
            pad_y=10,
        )


def render_hero_strike(img: Image.Image, spec: dict[str, Any], accent: tuple[int, ...]) -> None:
    draw = ImageDraw.Draw(img)
    cx = WIDTH / 2

    kicker = spec.get("kicker")
    if kicker:
        draw_pill(
            img,
            cx,
            340,
            kicker.upper(),
            get_font("extrabold", 26),
            fg=COLORS["coral"] + (255,),
            bg=COLORS["coral"] + (38,),
            outline=COLORS["coral"] + (155,),
            pad_x=28,
            pad_y=12,
        )

    draw_rounded_card(
        img,
        (74, 442, WIDTH - 74, 1085),
        radius=42,
        fill=COLORS["surface_strong"],
        outline=COLORS["coral"] + (120,),
        outline_width=3,
        glow_color=COLORS["coral"],
    )

    draw = ImageDraw.Draw(img)
    eyebrow = spec.get("eyebrow", "")
    y = 510
    if eyebrow:
        f_eye, lines = fit_font(draw, eyebrow.upper(), "extrabold", 820, 34, 24, 1)
        y = draw_centered_lines(draw, cx, y, lines, f_eye, COLORS["muted"]) + 28

    strike_text = spec.get("strike_text", "")
    if strike_text:
        f_st, s_lines = fit_font(draw, strike_text, "black", 740, 82, 48, 2)
        sy0 = y
        y = draw_centered_lines(draw, cx, y, s_lines, f_st, (248, 250, 252), line_gap=1.08)
        sy1 = y
        # Crisp diagonal red strike-through ribbon bounded within card
        max_lw = max((draw.textlength(ln, font=f_st) for ln in s_lines), default=400)
        half_w = min(380, max_lw / 2 + 24)
        sl = Image.new("RGBA", img.size, (0, 0, 0, 0))
        sd = ImageDraw.Draw(sl)
        sd.line(
            [(cx - half_w, sy1 - 22), (cx + half_w, sy0 + 26)],
            fill=COLORS["coral"] + (235,),
            width=14,
        )
        img.alpha_composite(sl)
        y += 38

    draw = ImageDraw.Draw(img)
    sub_headline = spec.get("sub_headline", "")
    if sub_headline:
        f_sub, sub_lines = fit_font(draw, sub_headline, "bold", 820, 48, 30, 2)
        y = draw_centered_lines(draw, cx, y, sub_lines, f_sub, COLORS["cyan"], line_gap=1.18)

    footer_tag = spec.get("badge")
    if footer_tag:
        draw_pill(
            img,
            cx,
            1132,
            footer_tag,
            get_font("bold", 28),
            fg=COLORS["white"],
            bg=accent[:3] + (48,),
            outline=accent[:3] + (165,),
            pad_x=32,
            pad_y=14,
        )


def render_split_compare(img: Image.Image, spec: dict[str, Any], accent: tuple[int, ...]) -> None:
    draw = ImageDraw.Draw(img)
    cx = WIDTH / 2

    title = spec.get("title", "")
    if title:
        f_t, t_lines = fit_font(draw, title, "extrabold", 900, 56, 36, 2)
        draw_centered_lines(draw, cx, 290, t_lines, f_t, COLORS["text"], line_gap=1.12)

    cards = spec.get("items", [])
    y_top = 455
    card_h = 335
    gap = 42
    for idx, item in enumerate(cards[:2]):
        item_accent = color_of(item.get("color", "cyan"))
        y0 = y_top + idx * (card_h + gap)
        y1 = y0 + card_h
        draw_rounded_card(
            img,
            (74, y0, WIDTH - 74, y1),
            radius=36,
            fill=COLORS["surface_strong"],
            outline=item_accent + (135 if idx == 1 or item.get("highlight") else 75,),
            outline_width=3 if item.get("highlight") else 2,
            glow_color=item_accent if item.get("highlight") else None,
        )

        # Left accent bar
        bar_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        bd = ImageDraw.Draw(bar_layer)
        bd.rounded_rectangle((74, y0 + 28, 86, y1 - 28), radius=6, fill=item_accent + (255,))
        img.alpha_composite(bar_layer)

        d = ImageDraw.Draw(img)
        stat = item.get("stat", "")
        label = item.get("label", "")
        detail = item.get("detail", "")
        pct = float(item.get("pct", 0.5))

        f_stat, _ = fit_font(d, stat, "black", 390, 128, 68, 1)
        d.text((126, y0 + 42), stat, font=f_stat, fill=item_accent)

        f_lbl, lbl_lines = fit_font(d, label, "extrabold", 430, 42, 28, 2)
        ly = y0 + 62
        for line in lbl_lines:
            d.text((525, ly), line, font=f_lbl, fill=COLORS["text"])
            ly += f_lbl.getmetrics()[0] + f_lbl.getmetrics()[1] + 6

        if detail:
            f_det, det_lines = fit_font(d, detail, "medium", 430, 28, 22, 2)
            for line in det_lines:
                d.text((525, ly + 8), line, font=f_det, fill=COLORS["muted"])
                ly += f_det.getmetrics()[0] + f_det.getmetrics()[1] + 4

        # Proportional meter bar along bottom of card
        bx0, bx1 = 126, WIDTH - 126
        by0, by1 = y1 - 62, y1 - 36
        ml = Image.new("RGBA", img.size, (0, 0, 0, 0))
        md = ImageDraw.Draw(ml)
        md.rounded_rectangle((bx0, by0, bx1, by1), radius=13, fill=(255, 255, 255, 30))
        fill_w = max(24, int((bx1 - bx0) * max(0.015, min(1.0, pct))))
        md.rounded_rectangle((bx0, by0, bx0 + fill_w, by1), radius=13, fill=item_accent + (245,))
        img.alpha_composite(ml)

    if spec.get("callout"):
        draw_pill(
            img,
            cx,
            1196,
            spec["callout"],
            get_font("bold", 26),
            fg=COLORS["white"],
            bg=accent[:3] + (42,),
            outline=accent[:3] + (140,),
            pad_x=28,
            pad_y=12,
        )


def render_bar_compare(img: Image.Image, spec: dict[str, Any], accent: tuple[int, ...]) -> None:
    draw = ImageDraw.Draw(img)
    cx = WIDTH / 2

    title = spec.get("title", "")
    if title:
        f_t, t_lines = fit_font(draw, title, "extrabold", 900, 56, 36, 2)
        draw_centered_lines(draw, cx, 286, t_lines, f_t, COLORS["text"], line_gap=1.12)

    hero_stat = spec.get("hero_stat")
    y_card = 440
    if hero_stat:
        hero_color = color_of(hero_stat.get("color", "emerald"))
        draw_rounded_card(
            img,
            (74, y_card, WIDTH - 74, y_card + 220),
            radius=36,
            fill=COLORS["surface_strong"],
            outline=hero_color + (145,),
            outline_width=3,
            glow_color=hero_color,
        )
        d = ImageDraw.Draw(img)
        f_big, _ = fit_font(d, hero_stat["value"], "black", 420, 118, 64, 1)
        d.text((120, y_card + 44), hero_stat["value"], font=f_big, fill=hero_color)
        f_hl, hl_lines = fit_font(d, hero_stat["label"], "bold", 430, 38, 26, 2)
        ly = y_card + 62
        for line in hl_lines:
            d.text((515, ly), line, font=f_hl, fill=COLORS["text"])
            ly += f_hl.getmetrics()[0] + f_hl.getmetrics()[1] + 6
        if hero_stat.get("sub"):
            d.text((515, ly + 4), hero_stat["sub"], font=get_font("medium", 26), fill=COLORS["muted"])
        y_card += 256

    bars = spec.get("bars", [])
    box_h = 110 + len(bars) * 116
    box_h = min(box_h, 1235 - y_card)
    draw_rounded_card(img, (74, y_card, WIDTH - 74, y_card + box_h), radius=36)

    d = ImageDraw.Draw(img)
    sub_title = spec.get("chart_label", "")
    by = y_card + 36
    if sub_title:
        d.text((120, by), sub_title.upper(), font=get_font("extrabold", 24), fill=COLORS["muted"])
        by += 54

    avail_h = (y_card + box_h - 32) - by
    step = avail_h / max(1, len(bars))
    bar_x0, bar_x1 = 120, WIDTH - 120
    for bar in bars:
        bc = color_of(bar.get("color", "cyan"))
        label = bar.get("label", "")
        value_txt = bar.get("value_text", "")
        pct = max(0.03, min(1.0, float(bar.get("pct", 0.5))))
        f_l = get_font("bold", 30)
        f_v = get_font("black", 32)
        d.text((bar_x0, by), label, font=f_l, fill=COLORS["text"])
        vw = d.textlength(value_txt, font=f_v)
        d.text((bar_x1 - vw, by - 2), value_txt, font=f_v, fill=bc)

        track_y0 = by + 44
        track_y1 = track_y0 + 30
        ml = Image.new("RGBA", img.size, (0, 0, 0, 0))
        md = ImageDraw.Draw(ml)
        md.rounded_rectangle((bar_x0, track_y0, bar_x1, track_y1), radius=15, fill=(255, 255, 255, 28))
        fw = max(28, int((bar_x1 - bar_x0) * pct))
        md.rounded_rectangle((bar_x0, track_y0, bar_x0 + fw, track_y1), radius=15, fill=bc + (245,))
        img.alpha_composite(ml)
        by += step


def render_dual_panel(img: Image.Image, spec: dict[str, Any], accent: tuple[int, ...]) -> None:
    draw = ImageDraw.Draw(img)
    cx = WIDTH / 2

    title = spec.get("title", "")
    if title:
        f_t, t_lines = fit_font(draw, title, "extrabold", 900, 56, 36, 2)
        draw_centered_lines(draw, cx, 290, t_lines, f_t, COLORS["text"], line_gap=1.12)

    panels = spec.get("panels", [])
    y_top = 428
    panel_h = 398
    gap = 30
    for idx, panel in enumerate(panels[:2]):
        pc = color_of(panel.get("color", "amber" if idx == 0 else "coral"))
        y0 = y_top + idx * (panel_h + gap)
        y1 = y0 + panel_h
        draw_rounded_card(
            img,
            (74, y0, WIDTH - 74, y1),
            radius=38,
            fill=COLORS["surface_strong"],
            outline=pc + (135,),
            outline_width=3,
            glow_color=pc,
        )
        draw_pill(
            img,
            cx,
            y0 + 30,
            panel.get("tag", "").upper(),
            get_font("extrabold", 22),
            fg=pc + (255,),
            bg=pc + (32,),
            outline=pc + (135,),
            pad_x=24,
            pad_y=8,
        )
        d = ImageDraw.Draw(img)
        f_big, big_lines = fit_font(d, panel.get("headline", ""), "black", 790, 66, 42, 2)
        hy = draw_centered_lines(d, cx, y0 + 102, big_lines, f_big, pc, line_gap=1.08)
        sub = panel.get("sub", "")
        if sub:
            f_sub, sub_lines = fit_font(d, sub, "semibold", 780, 31, 22, 2)
            draw_centered_lines(d, cx, hy + 20, sub_lines, f_sub, COLORS["text"], line_gap=1.22)


def render_skill_stack(img: Image.Image, spec: dict[str, Any], accent: tuple[int, ...]) -> None:
    draw = ImageDraw.Draw(img)
    cx = WIDTH / 2

    kicker = spec.get("kicker")
    if kicker:
        draw_pill(
            img,
            cx,
            262,
            kicker.upper(),
            get_font("extrabold", 24),
            fg=accent + (255,),
            bg=accent[:3] + (36,),
            outline=accent[:3] + (145,),
            pad_x=26,
            pad_y=10,
        )

    title = spec.get("title", "")
    if title:
        f_t, t_lines = fit_font(draw, title, "black", 900, 58, 38, 2)
        draw_centered_lines(draw, cx, 336, t_lines, f_t, COLORS["text"], line_gap=1.08)

    items = spec.get("items", [])
    y0 = 456
    card_h = 228
    gap = 34
    for idx, item in enumerate(items[:3]):
        ic = color_of(item.get("color", ["cyan", "violet", "emerald"][idx % 3]))
        cy0 = y0 + idx * (card_h + gap)
        cy1 = cy0 + card_h
        draw_rounded_card(
            img,
            (74, cy0, WIDTH - 74, cy1),
            radius=34,
            fill=COLORS["surface_strong"],
            outline=ic + (130,),
            outline_width=3,
            glow_color=ic,
        )

        # Number badge
        badge_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        bd = ImageDraw.Draw(badge_layer)
        bd.rounded_rectangle((112, cy0 + 48, 232, cy0 + 180), radius=26, fill=ic + (42,), outline=ic + (170,), width=2)
        num_txt = f"0{idx + 1}"
        nf = get_font("black", 58)
        nw = bd.textlength(num_txt, font=nf)
        bd.text((172 - nw / 2, cy0 + 78), num_txt, font=nf, fill=ic)
        img.alpha_composite(badge_layer)

        d = ImageDraw.Draw(img)
        f_name, name_lines = fit_font(d, item.get("title", ""), "extrabold", 680, 44, 30, 1)
        d.text((266, cy0 + 46), name_lines[0], font=f_name, fill=COLORS["text"])

        f_sub, sub_lines = fit_font(d, item.get("desc", ""), "medium", 690, 29, 22, 2)
        sy = cy0 + 106
        for line in sub_lines:
            d.text((266, sy), line, font=f_sub, fill=COLORS["muted"])
            sy += 36

        if item.get("metric"):
            mf = get_font("extrabold", 24)
            mw = d.textlength(item["metric"], font=mf)
            ml = Image.new("RGBA", img.size, (0, 0, 0, 0))
            md = ImageDraw.Draw(ml)
            rx1 = WIDTH - 108
            rx0 = rx1 - mw - 30
            md.rounded_rectangle((rx0, cy0 + 44, rx1, cy0 + 88), radius=22, fill=ic + (38,), outline=ic + (130,), width=2)
            md.text((rx0 + 15, cy0 + 51), item["metric"], font=mf, fill=ic)
            img.alpha_composite(ml)


def render_cta_card(img: Image.Image, spec: dict[str, Any], accent: tuple[int, ...]) -> None:
    cx = WIDTH / 2
    draw_rounded_card(
        img,
        (74, 380, WIDTH - 74, 1110),
        radius=44,
        fill=COLORS["surface_strong"],
        outline=accent[:3] + (155,),
        outline_width=3,
        glow_color=accent,
    )
    d = ImageDraw.Draw(img)
    if spec.get("kicker"):
        draw_pill(
            img,
            cx,
            438,
            spec["kicker"].upper(),
            get_font("extrabold", 24),
            fg=accent + (255,),
            bg=accent[:3] + (36,),
            outline=accent[:3] + (150,),
            pad_x=26,
            pad_y=10,
        )

    f_h, h_lines = fit_font(d, spec.get("headline", ""), "black", 800, 74, 46, 2)
    hy = draw_centered_lines(d, cx, 535, h_lines, f_h, COLORS["text"], line_gap=1.10)

    if spec.get("checklist"):
        cy = hy + 42
        for item in spec["checklist"][:3]:
            f_c, c_lines = fit_font(d, item, "semibold", 730, 34, 24, 1)
            text_w = d.textlength(c_lines[0], font=f_c)
            start_x = cx - (text_w + 46) / 2
            cl = Image.new("RGBA", img.size, (0, 0, 0, 0))
            cd = ImageDraw.Draw(cl)
            cd.ellipse((start_x, cy + 5, start_x + 30, cy + 35), fill=COLORS["emerald"] + (235,))
            cd.text((start_x + 6, cy + 2), "✓", font=get_font("black", 24), fill=(5, 15, 20))
            cd.text((start_x + 46, cy), c_lines[0], font=f_c, fill=COLORS["text"])
            img.alpha_composite(cl)
            cy += 60

    draw_pill(
        img,
        cx,
        960,
        spec.get("primary_cta", "SAVE FOR 2027"),
        get_font("black", 36),
        fg=(6, 12, 24, 255),
        bg=accent + (255,),
        pad_x=48,
        pad_y=20,
    )

    if spec.get("secondary_cta"):
        d = ImageDraw.Draw(img)
        f_s = get_font("bold", 30)
        sw = d.textlength(spec["secondary_cta"], font=f_s)
        d.text((cx - sw / 2, 1148), spec["secondary_cta"], font=f_s, fill=COLORS["muted"])


LAYOUT_RENDERERS = {
    "hero_strike": render_hero_strike,
    "split_compare": render_split_compare,
    "bar_compare": render_bar_compare,
    "dual_panel": render_dual_panel,
    "skill_stack": render_skill_stack,
    "cta_card": render_cta_card,
}


def _ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


class AnimLayer:
    """Pre-rendered RGBA element with cropped bounding box for fast 30fps compositing."""

    def __init__(
        self,
        canvas: Image.Image,
        start: float = 0.0,
        dur: float = 0.34,
        dx: int = 0,
        dy: int = 0,
        wipe_x: bool = False,
        pulse: bool = False,
    ) -> None:
        bbox = canvas.getbbox()
        self.empty = bbox is None
        if bbox is not None:
            self.x0, self.y0, self.x1, self.y1 = bbox
            self.crop = canvas.crop(bbox)
            self.w = self.x1 - self.x0
            self.h = self.y1 - self.y0
        else:
            self.x0 = self.y0 = self.x1 = self.y1 = self.w = self.h = 0
            self.crop = canvas
        self.start = start
        self.dur = max(0.05, dur)
        self.dx = dx
        self.dy = dy
        self.wipe_x = wipe_x
        self.pulse = pulse

    def composite(self, dst: Image.Image, t: float) -> None:
        if self.empty or t < self.start:
            return
        raw_p = (t - self.start) / self.dur
        p = _ease_out_cubic(raw_p)
        if p <= 0.01:
            return

        src = self.crop
        ox = self.x0 + int(round(self.dx * (1.0 - p)))
        oy = self.y0 + int(round(self.dy * (1.0 - p)))

        if self.wipe_x and p < 0.999:
            cw = max(1, int(round(self.w * p)))
            src = src.crop((0, 0, cw, self.h))

        if self.pulse and raw_p > 1.0:
            scale = 1.0 + 0.025 * math.sin(2.0 * math.pi * 1.15 * (t - self.start - self.dur))
            nw = max(1, int(round(src.width * scale)))
            nh = max(1, int(round(src.height * scale)))
            ox -= (nw - src.width) // 2
            oy -= (nh - src.height) // 2
            src = src.resize((nw, nh), Image.Resampling.BILINEAR)

        if p < 0.999 and not self.wipe_x:
            r, g, b, a = src.split()
            a = a.point(lambda v, m=p: int(v * m))
            src = Image.merge("RGBA", (r, g, b, a))

        dst.alpha_composite(src, dest=(ox, oy))


def _blank_canvas() -> Image.Image:
    return Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))


def _build_hero_strike_layers(spec: dict[str, Any], accent: tuple[int, ...], dur: float) -> list[AnimLayer]:
    layers: list[AnimLayer] = []
    cx = WIDTH / 2

    if spec.get("kicker"):
        c = _blank_canvas()
        draw_pill(
            c, cx, 340, spec["kicker"].upper(), get_font("extrabold", 26),
            fg=COLORS["coral"] + (255,), bg=COLORS["coral"] + (38,),
            outline=COLORS["coral"] + (155,), pad_x=28, pad_y=12,
        )
        layers.append(AnimLayer(c, start=0.04, dur=0.30, dy=-26))

    # Card + eyebrow + headline
    c_card = _blank_canvas()
    draw_rounded_card(
        c_card, (74, 442, WIDTH - 74, 1085), radius=42,
        fill=COLORS["surface_strong"], outline=COLORS["coral"] + (120,),
        outline_width=3, glow_color=COLORS["coral"],
    )
    d = ImageDraw.Draw(c_card)
    y = 510
    if spec.get("eyebrow"):
        f_eye, lines = fit_font(d, spec["eyebrow"].upper(), "extrabold", 820, 34, 24, 1)
        y = draw_centered_lines(d, cx, y, lines, f_eye, COLORS["muted"]) + 28
    layers.append(AnimLayer(c_card, start=0.06, dur=0.32, dy=42))

    strike_text = spec.get("strike_text", "")
    sy0 = sy1 = y
    f_st = get_font("black", 82)
    s_lines: list[str] = []
    if strike_text:
        c_st = _blank_canvas()
        dst = ImageDraw.Draw(c_st)
        f_st, s_lines = fit_font(dst, strike_text, "black", 740, 82, 48, 2)
        sy0 = y
        y = draw_centered_lines(dst, cx, y, s_lines, f_st, (248, 250, 252), line_gap=1.08)
        sy1 = y
        layers.append(AnimLayer(c_st, start=0.16, dur=0.32, dy=34))

        # Sweeping red strike-through ribbon
        max_lw = max((dst.textlength(ln, font=f_st) for ln in s_lines), default=400)
        half_w = min(380, max_lw / 2 + 24)
        c_line = _blank_canvas()
        sd = ImageDraw.Draw(c_line)
        sd.line([(cx - half_w, sy1 - 22), (cx + half_w, sy0 + 26)], fill=COLORS["coral"] + (235,), width=14)
        layers.append(AnimLayer(c_line, start=0.44, dur=0.38, wipe_x=True))
        y += 38

    if spec.get("sub_headline"):
        c_sub = _blank_canvas()
        ds = ImageDraw.Draw(c_sub)
        f_sub, sub_lines = fit_font(ds, spec["sub_headline"], "bold", 820, 48, 30, 2)
        draw_centered_lines(ds, cx, y, sub_lines, f_sub, COLORS["cyan"], line_gap=1.18)
        layers.append(AnimLayer(c_sub, start=0.70, dur=0.34, dy=28))

    if spec.get("badge"):
        c_b = _blank_canvas()
        draw_pill(
            c_b, cx, 1132, spec["badge"], get_font("bold", 28),
            fg=COLORS["white"], bg=accent[:3] + (48,),
            outline=accent[:3] + (165,), pad_x=32, pad_y=14,
        )
        layers.append(AnimLayer(c_b, start=0.92, dur=0.32, dy=26))

    return layers


def _build_split_compare_layers(spec: dict[str, Any], accent: tuple[int, ...], dur: float) -> list[AnimLayer]:
    layers: list[AnimLayer] = []
    cx = WIDTH / 2

    if spec.get("title"):
        c_t = _blank_canvas()
        dt = ImageDraw.Draw(c_t)
        f_t, t_lines = fit_font(dt, spec["title"], "extrabold", 900, 56, 36, 2)
        draw_centered_lines(dt, cx, 290, t_lines, f_t, COLORS["text"], line_gap=1.12)
        layers.append(AnimLayer(c_t, start=0.04, dur=0.32, dy=36))

    cards = spec.get("items", [])
    y_top, card_h, gap = 455, 335, 42
    for idx, item in enumerate(cards[:2]):
        item_accent = color_of(item.get("color", "cyan"))
        y0 = y_top + idx * (card_h + gap)
        y1 = y0 + card_h
        c_card = _blank_canvas()
        draw_rounded_card(
            c_card, (74, y0, WIDTH - 74, y1), radius=36,
            fill=COLORS["surface_strong"],
            outline=item_accent + (135 if idx == 1 or item.get("highlight") else 75,),
            outline_width=3 if item.get("highlight") else 2,
            glow_color=item_accent if item.get("highlight") else None,
        )
        bd = ImageDraw.Draw(c_card)
        bd.rounded_rectangle((74, y0 + 28, 86, y1 - 28), radius=6, fill=item_accent + (255,))
        stat = item.get("stat", "")
        label = item.get("label", "")
        detail = item.get("detail", "")
        pct = float(item.get("pct", 0.5))

        f_stat, _ = fit_font(bd, stat, "black", 390, 128, 68, 1)
        bd.text((126, y0 + 42), stat, font=f_stat, fill=item_accent)
        f_lbl, lbl_lines = fit_font(bd, label, "extrabold", 430, 42, 28, 2)
        ly = y0 + 62
        for line in lbl_lines:
            bd.text((525, ly), line, font=f_lbl, fill=COLORS["text"])
            ly += f_lbl.getmetrics()[0] + f_lbl.getmetrics()[1] + 6
        if detail:
            f_det, det_lines = fit_font(bd, detail, "medium", 430, 28, 22, 2)
            for line in det_lines:
                bd.text((525, ly + 8), line, font=f_det, fill=COLORS["muted"])
                ly += f_det.getmetrics()[0] + f_det.getmetrics()[1] + 4
        bx0, bx1, by0, by1 = 126, WIDTH - 126, y1 - 62, y1 - 36
        bd.rounded_rectangle((bx0, by0, bx1, by1), radius=13, fill=(255, 255, 255, 30))

        t_card = 0.14 if idx == 0 else min(dur * 0.42, 0.90)
        layers.append(AnimLayer(c_card, start=t_card, dur=0.36, dx=-70 if idx == 0 else 70))

        c_bar = _blank_canvas()
        bbar = ImageDraw.Draw(c_bar)
        fill_w = max(24, int((bx1 - bx0) * max(0.015, min(1.0, pct))))
        bbar.rounded_rectangle((bx0, by0, bx0 + fill_w, by1), radius=13, fill=item_accent + (245,))
        layers.append(AnimLayer(c_bar, start=t_card + 0.24, dur=0.52, wipe_x=True))

    if spec.get("callout"):
        c_call = _blank_canvas()
        draw_pill(
            c_call, cx, 1196, spec["callout"], get_font("bold", 26),
            fg=COLORS["white"], bg=accent[:3] + (42,), outline=accent[:3] + (140,),
            pad_x=28, pad_y=12,
        )
        layers.append(AnimLayer(c_call, start=min(dur * 0.65, 1.45), dur=0.32, dy=28))

    return layers


def _build_bar_compare_layers(spec: dict[str, Any], accent: tuple[int, ...], dur: float) -> list[AnimLayer]:
    layers: list[AnimLayer] = []
    cx = WIDTH / 2

    if spec.get("title"):
        c_t = _blank_canvas()
        dt = ImageDraw.Draw(c_t)
        f_t, t_lines = fit_font(dt, spec["title"], "extrabold", 900, 56, 36, 2)
        draw_centered_lines(dt, cx, 286, t_lines, f_t, COLORS["text"], line_gap=1.12)
        layers.append(AnimLayer(c_t, start=0.04, dur=0.32, dy=36))

    y_card = 440
    hero_stat = spec.get("hero_stat")
    if hero_stat:
        hc = color_of(hero_stat.get("color", "emerald"))
        c_h = _blank_canvas()
        draw_rounded_card(
            c_h, (74, y_card, WIDTH - 74, y_card + 220), radius=36,
            fill=COLORS["surface_strong"], outline=hc + (145,), outline_width=3, glow_color=hc,
        )
        dh = ImageDraw.Draw(c_h)
        f_big, _ = fit_font(dh, hero_stat["value"], "black", 420, 118, 64, 1)
        dh.text((120, y_card + 44), hero_stat["value"], font=f_big, fill=hc)
        f_hl, hl_lines = fit_font(dh, hero_stat["label"], "bold", 430, 38, 26, 2)
        ly = y_card + 62
        for line in hl_lines:
            dh.text((515, ly), line, font=f_hl, fill=COLORS["text"])
            ly += f_hl.getmetrics()[0] + f_hl.getmetrics()[1] + 6
        if hero_stat.get("sub"):
            dh.text((515, ly + 4), hero_stat["sub"], font=get_font("medium", 26), fill=COLORS["muted"])
        layers.append(AnimLayer(c_h, start=0.14, dur=0.36, dy=40))
        y_card += 256

    bars = spec.get("bars", [])
    box_h = min(110 + len(bars) * 116, 1235 - y_card)
    c_box = _blank_canvas()
    draw_rounded_card(c_box, (74, y_card, WIDTH - 74, y_card + box_h), radius=36)
    db = ImageDraw.Draw(c_box)
    by = y_card + 36
    if spec.get("chart_label"):
        db.text((120, by), spec["chart_label"].upper(), font=get_font("extrabold", 24), fill=COLORS["muted"])
        by += 54
    layers.append(AnimLayer(c_box, start=0.22, dur=0.34, dy=40))

    avail_h = (y_card + box_h - 32) - by
    step = avail_h / max(1, len(bars))
    bar_x0, bar_x1 = 120, WIDTH - 120
    for i, bar in enumerate(bars):
        bc = color_of(bar.get("color", "cyan"))
        label, value_txt = bar.get("label", ""), bar.get("value_text", "")
        pct = max(0.03, min(1.0, float(bar.get("pct", 0.5))))
        t_row = 0.34 + i * min(0.24, (dur * 0.45) / max(1, len(bars)))

        c_row = _blank_canvas()
        dr = ImageDraw.Draw(c_row)
        f_l, f_v = get_font("bold", 30), get_font("black", 32)
        dr.text((bar_x0, by), label, font=f_l, fill=COLORS["text"])
        vw = dr.textlength(value_txt, font=f_v)
        dr.text((bar_x1 - vw, by - 2), value_txt, font=f_v, fill=bc)
        track_y0, track_y1 = by + 44, by + 74
        dr.rounded_rectangle((bar_x0, track_y0, bar_x1, track_y1), radius=15, fill=(255, 255, 255, 28))
        layers.append(AnimLayer(c_row, start=t_row, dur=0.28, dy=20))

        c_fill = _blank_canvas()
        df = ImageDraw.Draw(c_fill)
        fw = max(28, int((bar_x1 - bar_x0) * pct))
        df.rounded_rectangle((bar_x0, track_y0, bar_x0 + fw, track_y1), radius=15, fill=bc + (245,))
        layers.append(AnimLayer(c_fill, start=t_row + 0.12, dur=0.46, wipe_x=True))
        by += step

    return layers


def _build_dual_panel_layers(spec: dict[str, Any], accent: tuple[int, ...], dur: float) -> list[AnimLayer]:
    layers: list[AnimLayer] = []
    cx = WIDTH / 2

    if spec.get("title"):
        c_t = _blank_canvas()
        dt = ImageDraw.Draw(c_t)
        f_t, t_lines = fit_font(dt, spec["title"], "extrabold", 900, 56, 36, 2)
        draw_centered_lines(dt, cx, 290, t_lines, f_t, COLORS["text"], line_gap=1.12)
        layers.append(AnimLayer(c_t, start=0.04, dur=0.32, dy=36))

    panels = spec.get("panels", [])
    y_top, panel_h, gap = 428, 398, 30
    for idx, panel in enumerate(panels[:2]):
        pc = color_of(panel.get("color", "amber" if idx == 0 else "coral"))
        y0 = y_top + idx * (panel_h + gap)
        y1 = y0 + panel_h
        c_p = _blank_canvas()
        draw_rounded_card(
            c_p, (74, y0, WIDTH - 74, y1), radius=38,
            fill=COLORS["surface_strong"], outline=pc + (135,), outline_width=3, glow_color=pc,
        )
        draw_pill(
            c_p, cx, y0 + 30, panel.get("tag", "").upper(), get_font("extrabold", 22),
            fg=pc + (255,), bg=pc + (32,), outline=pc + (135,), pad_x=24, pad_y=8,
        )
        dp = ImageDraw.Draw(c_p)
        f_big, big_lines = fit_font(dp, panel.get("headline", ""), "black", 790, 66, 42, 2)
        hy = draw_centered_lines(dp, cx, y0 + 102, big_lines, f_big, pc, line_gap=1.08)
        if panel.get("sub"):
            f_sub, sub_lines = fit_font(dp, panel["sub"], "semibold", 780, 31, 22, 2)
            draw_centered_lines(dp, cx, hy + 20, sub_lines, f_sub, COLORS["text"], line_gap=1.22)

        t_start = 0.14 if idx == 0 else max(0.65, dur * 0.42)
        layers.append(AnimLayer(c_p, start=t_start, dur=0.38, dy=56))

    return layers


def _build_skill_stack_layers(spec: dict[str, Any], accent: tuple[int, ...], dur: float) -> list[AnimLayer]:
    layers: list[AnimLayer] = []
    cx = WIDTH / 2

    if spec.get("kicker"):
        c_k = _blank_canvas()
        draw_pill(
            c_k, cx, 262, spec["kicker"].upper(), get_font("extrabold", 24),
            fg=accent + (255,), bg=accent[:3] + (36,), outline=accent[:3] + (145,), pad_x=26, pad_y=10,
        )
        layers.append(AnimLayer(c_k, start=0.04, dur=0.28, dy=-22))

    if spec.get("title"):
        c_t = _blank_canvas()
        dt = ImageDraw.Draw(c_t)
        f_t, t_lines = fit_font(dt, spec["title"], "black", 900, 58, 38, 2)
        draw_centered_lines(dt, cx, 336, t_lines, f_t, COLORS["text"], line_gap=1.08)
        layers.append(AnimLayer(c_t, start=0.08, dur=0.32, dy=34))

    items = spec.get("items", [])
    y0, card_h, gap = 456, 228, 34
    stagger_times = [0.22, max(0.85, dur * 0.30), max(1.60, dur * 0.56)]
    for idx, item in enumerate(items[:3]):
        ic = color_of(item.get("color", ["cyan", "violet", "emerald"][idx % 3]))
        cy0 = y0 + idx * (card_h + gap)
        cy1 = cy0 + card_h
        c_c = _blank_canvas()
        draw_rounded_card(
            c_c, (74, cy0, WIDTH - 74, cy1), radius=34,
            fill=COLORS["surface_strong"], outline=ic + (130,), outline_width=3, glow_color=ic,
        )
        dc = ImageDraw.Draw(c_c)
        dc.rounded_rectangle((112, cy0 + 48, 232, cy0 + 180), radius=26, fill=ic + (42,), outline=ic + (170,), width=2)
        num_txt = f"0{idx + 1}"
        nf = get_font("black", 58)
        nw = dc.textlength(num_txt, font=nf)
        dc.text((172 - nw / 2, cy0 + 78), num_txt, font=nf, fill=ic)

        f_name, name_lines = fit_font(dc, item.get("title", ""), "extrabold", 680, 44, 30, 1)
        dc.text((266, cy0 + 46), name_lines[0], font=f_name, fill=COLORS["text"])
        f_sub, sub_lines = fit_font(dc, item.get("desc", ""), "medium", 690, 29, 22, 2)
        sy = cy0 + 106
        for line in sub_lines:
            dc.text((266, sy), line, font=f_sub, fill=COLORS["muted"])
            sy += 36
        if item.get("metric"):
            mf = get_font("extrabold", 24)
            mw = dc.textlength(item["metric"], font=mf)
            rx1 = WIDTH - 108
            rx0 = rx1 - mw - 30
            dc.rounded_rectangle((rx0, cy0 + 44, rx1, cy0 + 88), radius=22, fill=ic + (38,), outline=ic + (130,), width=2)
            dc.text((rx0 + 15, cy0 + 51), item["metric"], font=mf, fill=ic)

        layers.append(AnimLayer(c_c, start=stagger_times[idx], dur=0.38, dx=-84))

    return layers


def _build_cta_card_layers(spec: dict[str, Any], accent: tuple[int, ...], dur: float) -> list[AnimLayer]:
    layers: list[AnimLayer] = []
    cx = WIDTH / 2

    c_card = _blank_canvas()
    draw_rounded_card(
        c_card, (74, 380, WIDTH - 74, 1110), radius=44,
        fill=COLORS["surface_strong"], outline=accent[:3] + (155,), outline_width=3, glow_color=accent,
    )
    if spec.get("kicker"):
        draw_pill(
            c_card, cx, 438, spec["kicker"].upper(), get_font("extrabold", 24),
            fg=accent + (255,), bg=accent[:3] + (36,), outline=accent[:3] + (150,), pad_x=26, pad_y=10,
        )
    dc = ImageDraw.Draw(c_card)
    f_h, h_lines = fit_font(dc, spec.get("headline", ""), "black", 800, 74, 46, 2)
    hy = draw_centered_lines(dc, cx, 535, h_lines, f_h, COLORS["text"], line_gap=1.10)
    layers.append(AnimLayer(c_card, start=0.06, dur=0.36, dy=46))

    if spec.get("checklist"):
        cy = hy + 42
        for idx, item in enumerate(spec["checklist"][:3]):
            c_item = _blank_canvas()
            cd = ImageDraw.Draw(c_item)
            f_c, c_lines = fit_font(cd, item, "semibold", 730, 34, 24, 1)
            text_w = cd.textlength(c_lines[0], font=f_c)
            start_x = cx - (text_w + 46) / 2
            cd.ellipse((start_x, cy + 5, start_x + 30, cy + 35), fill=COLORS["emerald"] + (235,))
            cd.text((start_x + 6, cy + 2), "✓", font=get_font("black", 24), fill=(5, 15, 20))
            cd.text((start_x + 46, cy), c_lines[0], font=f_c, fill=COLORS["text"])
            layers.append(AnimLayer(c_item, start=0.38 + idx * 0.24, dur=0.30, dx=-44))
            cy += 60

    c_btn = _blank_canvas()
    draw_pill(
        c_btn, cx, 960, spec.get("primary_cta", "SAVE FOR 2027"), get_font("black", 36),
        fg=(6, 12, 24, 255), bg=accent + (255,), pad_x=48, pad_y=20,
    )
    layers.append(AnimLayer(c_btn, start=1.02, dur=0.34, dy=26, pulse=True))

    if spec.get("secondary_cta"):
        c_sec = _blank_canvas()
        ds = ImageDraw.Draw(c_sec)
        f_s = get_font("bold", 30)
        sw = ds.textlength(spec["secondary_cta"], font=f_s)
        ds.text((cx - sw / 2, 1148), spec["secondary_cta"], font=f_s, fill=COLORS["muted"])
        layers.append(AnimLayer(c_sec, start=1.24, dur=0.32, dy=20))

    return layers


ANIM_BUILDERS = {
    "hero_strike": _build_hero_strike_layers,
    "split_compare": _build_split_compare_layers,
    "bar_compare": _build_bar_compare_layers,
    "dual_panel": _build_dual_panel_layers,
    "skill_stack": _build_skill_stack_layers,
    "cta_card": _build_cta_card_layers,
}


def render_animated_scene_clip(
    episode_dir: Path,
    spec_root: dict[str, Any],
    variant: dict[str, Any],
    scene: dict[str, Any],
    scene_index: int,
    total_scenes: int,
    dur: float,
    out_mp4: Path,
) -> None:
    """Render a true 30fps animated MP4 clip for a scene and pipe directly to FFmpeg."""
    backdrop_rel = scene.get("backdrop")
    backdrop_path = (episode_dir / backdrop_rel) if backdrop_rel else None
    base_bg = prepare_backdrop(backdrop_path, darken=float(scene.get("darken", 0.24)))
    accent = color_of(variant.get("accent", "cyan"))

    # Pre-render static chrome (header + completed previous segments + source pill)
    chrome_canvas = _blank_canvas()
    draw_chrome(
        img=chrome_canvas,
        brand=spec_root.get("brand", "AI SIGNAL STUDIO"),
        episode_label=f"EP {spec_root.get('episode_number', '00')}",
        region_badge=variant.get("badge", variant["id"].upper()),
        scene_index=max(-1, scene_index - 1),
        total_scenes=total_scenes,
        accent=accent,
        source_note=scene.get("source"),
    )
    chrome_layer = AnimLayer(chrome_canvas, start=0.0, dur=0.05)

    layout = scene.get("layout", "hero_strike")
    builder = ANIM_BUILDERS.get(layout, _build_hero_strike_layers)
    layers = builder(scene, accent, dur)

    # Progress bar geometry matching draw_chrome
    seg_y = 118
    gap = 10
    total_w = WIDTH - 156
    seg_w = (total_w - gap * (total_scenes - 1)) / total_scenes
    seg_x0 = 78 + scene_index * (seg_w + gap)

    frames_n = max(1, int(round(dur * FPS)))
    # Pre-scale backdrop slightly larger (1.036x) for smooth crop-based Ken Burns without per-frame resize
    big_w = int(round(WIDTH * 1.036))
    big_h = int(round(HEIGHT * 1.036))
    big_bg = base_bg.resize((big_w, big_h), Image.Resampling.LANCZOS)

    proc = subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{WIDTH}x{HEIGHT}",
            "-r",
            str(FPS),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(out_mp4),
        ],
        stdin=subprocess.PIPE,
    )
    assert proc.stdin is not None

    try:
        for fi in range(frames_n):
            t = fi / FPS
            prog = fi / max(1, frames_n - 1)
            # Smooth Ken Burns crop pan across pre-upscaled backdrop
            zoom_frac = 1.0 - prog * 0.92
            cur_w = int(round(WIDTH + (big_w - WIDTH) * zoom_frac))
            cur_h = int(round(HEIGHT + (big_h - HEIGHT) * zoom_frac))
            cx0 = (big_w - cur_w) // 2
            cy0 = (big_h - cur_h) // 2
            frame = big_bg.crop((cx0, cy0, cx0 + cur_w, cy0 + cur_h)).resize(
                (WIDTH, HEIGHT), Image.Resampling.BILINEAR
            )

            chrome_layer.composite(frame, t)

            # Smoothly filling active progress segment
            pd = ImageDraw.Draw(frame)
            fill_w = max(6, int(round(seg_w * min(1.0, prog))))
            pd.rounded_rectangle((seg_x0, seg_y, seg_x0 + fill_w, seg_y + 6), radius=3, fill=accent + (245,))

            for layer in layers:
                layer.composite(frame, t)

            # Subtle scene fade in/out (0.12s)
            if t < 0.12:
                alpha_m = max(0.0, t / 0.12)
                frame = Image.blend(Image.new("RGBA", (WIDTH, HEIGHT), (4, 8, 16, 255)), frame, alpha_m)
            elif dur - t < 0.12:
                alpha_m = max(0.0, (dur - t) / 0.12)
                frame = Image.blend(Image.new("RGBA", (WIDTH, HEIGHT), (4, 8, 16, 255)), frame, alpha_m)

            proc.stdin.write(frame.convert("RGB").tobytes())
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"ffmpeg exited with code {ret} for {out_mp4}")


def render_scene_frame(
    episode_dir: Path,
    spec_root: dict[str, Any],
    variant: dict[str, Any],
    scene: dict[str, Any],
    scene_index: int,
    total_scenes: int,
) -> Image.Image:
    backdrop_rel = scene.get("backdrop")
    backdrop_path = (episode_dir / backdrop_rel) if backdrop_rel else None
    img = prepare_backdrop(backdrop_path, darken=float(scene.get("darken", 0.24)))
    accent = color_of(variant.get("accent", "cyan"))

    draw_chrome(
        img=img,
        brand=spec_root.get("brand", "AI SIGNAL STUDIO"),
        episode_label=f"EP {spec_root.get('episode_number', '00')}",
        region_badge=variant.get("badge", variant["id"].upper()),
        scene_index=scene_index,
        total_scenes=total_scenes,
        accent=accent,
        source_note=scene.get("source"),
    )

    layout = scene.get("layout", "hero_strike")
    renderer = LAYOUT_RENDERERS.get(layout, render_hero_strike)
    renderer(img, scene, accent)
    return img


def render_cover(
    episode_dir: Path,
    spec_root: dict[str, Any],
    variant: dict[str, Any],
    out_dir: Path,
) -> None:
    cover = variant.get("cover", {})
    backdrop_path = episode_dir / cover.get("backdrop", variant["scenes"][0]["backdrop"])
    img = prepare_backdrop(backdrop_path, darken=0.22)
    accent = color_of(variant.get("accent", "cyan"))
    cx = WIDTH / 2

    # Grid-safe 4:5 region inside 9:16 spans y=285..1635 (1080x1350)
    draw_pill(
        img,
        cx,
        420,
        f"{spec_root.get('brand', 'AI SIGNAL STUDIO')}  ·  EP {spec_root.get('episode_number', '00')}",
        get_font("extrabold", 26),
        fg=accent + (255,),
        bg=accent[:3] + (36,),
        outline=accent[:3] + (160,),
        pad_x=30,
        pad_y=12,
    )

    draw_rounded_card(
        img,
        (72, 540, WIDTH - 72, 1340),
        radius=44,
        fill=COLORS["surface_strong"],
        outline=accent[:3] + (145,),
        outline_width=3,
        glow_color=accent,
    )
    d = ImageDraw.Draw(img)
    f_stat, s_lines = fit_font(d, cover.get("hero_metric", "93%"), "black", 820, 176, 92, 1)
    y = draw_centered_lines(d, cx, 625, s_lines, f_stat, accent, line_gap=1.0)
    f_title, t_lines = fit_font(d, cover.get("title", ""), "black", 800, 74, 46, 3)
    y = draw_centered_lines(d, cx, y + 26, t_lines, f_title, COLORS["text"], line_gap=1.12)
    if cover.get("subtitle"):
        f_sub, sub_lines = fit_font(d, cover["subtitle"], "semibold", 780, 36, 24, 2)
        draw_centered_lines(d, cx, y + 36, sub_lines, f_sub, COLORS["muted"], line_gap=1.2)

    draw_pill(
        img,
        cx,
        1420,
        cover.get("pill", variant.get("badge", "2027 PLAYBOOK")),
        get_font("extrabold", 30),
        fg=(6, 12, 24, 255),
        bg=accent + (255,),
        pad_x=44,
        pad_y=16,
    )

    rgb = img.convert("RGB")
    rgb.save(out_dir / "cover_9x16.png", quality=95)
    # 4:5 Instagram profile grid crop (1080x1350 centered)
    top = (HEIGHT - 1350) // 2
    rgb.crop((0, top, WIDTH, top + 1350)).save(out_dir / "cover_4x5.png", quality=95)


def make_contact_sheet(frames: list[Path], out_path: Path) -> None:
    cols = 3
    rows = math.ceil(len(frames) / cols)
    tw, th = 360, 640
    pad = 24
    sheet = Image.new("RGB", (cols * tw + (cols + 1) * pad, rows * th + (rows + 1) * pad), (4, 8, 16))
    for i, path in enumerate(frames):
        im = Image.open(path).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
        r, c = divmod(i, cols)
        sheet.paste(im, (pad + c * (tw + pad), pad + r * (th + pad)))
    sheet.save(out_path, quality=92)


async def _edge_tts_scene(
    text: str,
    voice: str,
    rate: str,
    mp3_path: Path,
) -> list[dict[str, Any]]:
    import edge_tts

    comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, boundary="WordBoundary")
    words: list[dict[str, Any]] = []
    with open(mp3_path, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 10_000_000.0
                dur = chunk["duration"] / 10_000_000.0
                words.append({"text": chunk["text"], "start": start, "end": start + dur})
    return words


def _ffprobe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def synthesize_scene_audio(
    text: str,
    voice: str,
    rate: str,
    wav_path: Path,
    engine: str,
) -> tuple[float, list[dict[str, Any]], str]:
    tmp_audio = wav_path.with_suffix(".tts_raw.mp3")
    words: list[dict[str, Any]] = []
    used = "edge"

    if engine in ("auto", "edge"):
        last_exc: Exception | None = None
        for attempt in range(1, 6):
            try:
                words = asyncio.run(_edge_tts_scene(text, voice, rate, tmp_audio))
                if tmp_audio.exists() and tmp_audio.stat().st_size > 1000:
                    subprocess.run(
                        [
                            "ffmpeg",
                            "-y",
                            "-loglevel",
                            "error",
                            "-i",
                            str(tmp_audio),
                            "-ar",
                            str(SAMPLE_RATE),
                            "-ac",
                            "2",
                            "-c:a",
                            "pcm_s16le",
                            str(wav_path),
                        ],
                        check=True,
                    )
                    tmp_audio.unlink(missing_ok=True)
                    last_exc = None
                    time.sleep(1.0)
                    break
                raise RuntimeError("empty edge-tts output")
            except Exception as exc:
                last_exc = exc
                if attempt < 5:
                    time.sleep(2.5 * attempt)
        if last_exc is not None:
            if engine == "edge":
                raise last_exc
            print(f"  [warn] edge-tts failed ({last_exc}); falling back to espeak-ng")
            used = "espeak"

    if used == "espeak" or engine == "espeak":
        used = "espeak"
        raw_wav = wav_path.with_suffix(".espeak.wav")
        subprocess.run(
            ["espeak-ng", "-s", "162", "-w", str(raw_wav), text],
            check=True,
        )
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(raw_wav),
                "-ar",
                str(SAMPLE_RATE),
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(wav_path),
            ],
            check=True,
        )
        raw_wav.unlink(missing_ok=True)

    dur = _ffprobe_duration(wav_path)
    if not words:
        tokens = text.split()
        step = dur / max(1, len(tokens))
        words = [
            {"text": t, "start": i * step, "end": (i + 1) * step}
            for i, t in enumerate(tokens)
        ]
    return dur, words, used


def generate_bed_wav(out_path: Path, total_duration: float, transitions: list[float]) -> None:
    """Generate a subtle, warm dark-tech pulse bed + crisp soft transition thumps."""
    n_samples = int(total_duration * SAMPLE_RATE)
    # Precompute short soft bass hits on scene transitions
    thump_len = int(0.28 * SAMPLE_RATE)
    thump = [
        math.sin(2 * math.pi * (92 - 42 * (i / thump_len)) * (i / SAMPLE_RATE))
        * math.exp(-i / (0.065 * SAMPLE_RATE))
        * 0.12
        for i in range(thump_len)
    ]

    chime_len = int(0.32 * SAMPLE_RATE)
    chime = [
        (
            0.6 * math.sin(2 * math.pi * 523.25 * (i / SAMPLE_RATE))
            + 0.4 * math.sin(2 * math.pi * 783.99 * (i / SAMPLE_RATE))
        )
        * math.exp(-i / (0.11 * SAMPLE_RATE))
        * 0.032
        for i in range(chime_len)
    ]

    hits: dict[int, list[float]] = {}
    for idx, t in enumerate(transitions):
        start_idx = max(0, int(t * SAMPLE_RATE))
        hits[start_idx] = thump if idx > 0 else chime

    # Sparse frame write for speed
    chunk_size = 4096
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        buf = bytearray()
        for s0 in range(0, n_samples, chunk_size):
            s1 = min(n_samples, s0 + chunk_size)
            vals = [0.0] * (s1 - s0)
            for i in range(s0, s1):
                t = i / SAMPLE_RATE
                # Very soft ambient pad drone (D2 / A2 fifth)
                env = min(1.0, t / 0.8) * min(1.0, (total_duration - t) / 1.2)
                pulse = 0.72 + 0.28 * math.sin(2 * math.pi * 1.0 * t)
                pad = (
                    math.sin(2 * math.pi * 73.42 * t) * 0.015
                    + math.sin(2 * math.pi * 110.0 * t) * 0.010
                    + math.sin(2 * math.pi * 146.83 * t) * 0.005
                ) * env * pulse
                vals[i - s0] = pad

            for hs, wave_arr in hits.items():
                he = hs + len(wave_arr)
                if he > s0 and hs < s1:
                    a = max(hs, s0)
                    b = min(he, s1)
                    for i in range(a, b):
                        vals[i - s0] += wave_arr[i - hs]

            for v in vals:
                sample = max(-32767, min(32767, int(v * 32767)))
                buf.extend(struct.pack("<hh", sample, sample))
            if len(buf) >= 65536:
                wf.writeframesraw(buf)
                buf.clear()
        if buf:
            wf.writeframesraw(buf)


def fmt_srt_time(seconds: float) -> str:
    ms = int(round(max(0.0, seconds) * 1000))
    hh, rem = divmod(ms, 3_600_000)
    mm, rem = divmod(rem, 60_000)
    ss, ms = divmod(rem, 1000)
    return f"{hh:02d}:{mm:02d}:{ss:02d},{ms:03d}"


def fmt_ass_time(seconds: float) -> str:
    cs = int(round(max(0.0, seconds) * 100))
    hh, rem = divmod(cs, 360_000)
    mm, rem = divmod(rem, 6_000)
    ss, cs = divmod(rem, 100)
    return f"{hh:d}:{mm:02d}:{ss:02d}.{cs:02d}"


def chunk_words(words: list[dict[str, Any]], max_words: int = 4, max_chars: int = 24) -> list[list[dict[str, Any]]]:
    chunks: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    cur_len = 0
    for w in words:
        wtxt = w["text"].strip()
        if not wtxt:
            continue
        add_len = len(wtxt) + (1 if cur else 0)
        if cur and (len(cur) >= max_words or cur_len + add_len > max_chars):
            chunks.append(cur)
            cur = [w]
            cur_len = len(wtxt)
        else:
            cur.append(w)
            cur_len += add_len
        if re.search(r"[.!?—]$", wtxt) and len(cur) >= 2:
            chunks.append(cur)
            cur = []
            cur_len = 0
    if cur:
        chunks.append(cur)
    return chunks


def ass_color_rgb(rgb: tuple[int, ...]) -> str:
    r, g, b = rgb[:3]
    return f"&H00{b:02X}{g:02X}{r:02X}"


def write_captions(
    all_words: list[dict[str, Any]],
    srt_path: Path,
    ass_path: Path,
    accent: tuple[int, ...],
) -> None:
    chunks = chunk_words(all_words, max_words=4, max_chars=24)

    # SRT sidecar
    srt_lines: list[str] = []
    for idx, ch in enumerate(chunks, 1):
        start = ch[0]["start"]
        end = max(ch[-1]["end"], start + 0.35)
        text = " ".join(w["text"] for w in ch)
        srt_lines.append(f"{idx}\n{fmt_srt_time(start)} --> {fmt_srt_time(end)}\n{text}\n")
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    # Styled ASS with active-word electric highlight inside safe zone
    hi = ass_color_rgb(accent)
    base = "&H00F8FAFC"
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {WIDTH}
PlayResY: {HEIGHT}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Inter Display,58,{base},{base},&H00070C18,&HB4070C18,-1,0,0,0,100,100,0,0,1,5,2,2,88,88,360,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    for ch in chunks:
        for i, active in enumerate(ch):
            ev_start = active["start"]
            ev_end = ch[i + 1]["start"] if i + 1 < len(ch) else max(active["end"], ev_start + 0.18)
            parts: list[str] = []
            for j, w in enumerate(ch):
                clean = w["text"].replace("{", "").replace("}", "")
                if j == i:
                    parts.append(f"{{\\c{hi}\\fscx106\\fscy106}}{clean}{{\\c{base}\\fscx100\\fscy100}}")
                else:
                    parts.append(clean)
            events.append(
                f"Dialogue: 0,{fmt_ass_time(ev_start)},{fmt_ass_time(ev_end)},Cap,,0,0,0,,{' '.join(parts)}"
            )
    ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def render_variant(
    episode_dir: Path,
    spec_root: dict[str, Any],
    variant: dict[str, Any],
    storyboard_only: bool,
    tts_engine: str,
) -> None:
    vid = variant["id"]
    ep_num = spec_root.get("episode_number", "00")
    out_dir = episode_dir / "output" / vid
    sb_dir = out_dir / "storyboard"
    work_dir = out_dir / "_build"
    sb_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    accent = color_of(variant.get("accent", "cyan"))
    scenes = variant["scenes"]
    print(f"\n=== Rendering EP {ep_num} [{vid}] ({len(scenes)} scenes) ===")

    # 1. Storyboard PNG frames + contact sheet + covers
    frame_paths: list[Path] = []
    for idx, scene in enumerate(scenes):
        frame = render_scene_frame(episode_dir, spec_root, variant, scene, idx, len(scenes))
        fp = sb_dir / f"scene_{idx + 1:02d}_{scene['id']}.png"
        frame.convert("RGB").save(fp, quality=95)
        frame_paths.append(fp)
    make_contact_sheet(frame_paths, sb_dir / "contact_sheet.png")
    render_cover(episode_dir, spec_root, variant, out_dir)
    print(f"  [ok] Storyboard ({len(frame_paths)} frames), contact sheet, cover_9x16.png, cover_4x5.png")

    if storyboard_only:
        shutil.rmtree(work_dir, ignore_errors=True)
        return

    # 2. Per-scene TTS synthesis
    voice = variant.get("tts_voice", "en-IN-PrabhatNeural")
    rate = variant.get("tts_rate", "+14%")
    scene_durs: list[float] = []
    scene_wavs: list[Path] = []
    all_words: list[dict[str, Any]] = []
    transitions: list[float] = []
    cursor = 0.0

    for idx, scene in enumerate(scenes):
        raw_wav = work_dir / f"vo_{idx + 1:02d}.wav"
        vo_dur, words, used_engine = synthesize_scene_audio(
            scene["vo"], voice, rate, raw_wav, tts_engine
        )
        lead = LEAD_IN_SECONDS if idx == 0 else 0.08
        pad = TAIL_HOLD_SECONDS if idx == len(scenes) - 1 else SCENE_PAD_SECONDS
        total_scene_dur = round(lead + vo_dur + pad, 3)

        # Pad scene WAV cleanly so audio matches visual clip length exactly
        padded_wav = work_dir / f"vo_{idx + 1:02d}_pad.wav"
        lead_ms = int(round(lead * 1000))
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(raw_wav),
                "-af",
                f"adelay={lead_ms}|{lead_ms},apad",
                "-t",
                f"{total_scene_dur:.3f}",
                "-ar",
                str(SAMPLE_RATE),
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(padded_wav),
            ],
            check=True,
        )
        scene_wavs.append(padded_wav)
        scene_durs.append(total_scene_dur)
        transitions.append(cursor)

        for w in words:
            all_words.append(
                {
                    "text": w["text"],
                    "start": cursor + lead + w["start"],
                    "end": cursor + lead + w["end"],
                }
            )
        print(f"  [tts] scene {idx + 1:02d} ({scene['id']}): {total_scene_dur:.2f}s via {used_engine}")
        cursor += total_scene_dur

    total_duration = cursor
    print(f"  [ok] Total synced runtime: {total_duration:.2f}s")

    # 3. Concatenate VO + mix subtle ambient bed & transition cues
    vo_list = work_dir / "vo_concat.txt"
    vo_list.write_text("\n".join(f"file '{w.resolve()}'" for w in scene_wavs) + "\n", encoding="utf-8")
    vo_full = work_dir / "vo_full.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(vo_list), "-c", "copy", str(vo_full)],
        check=True,
    )
    bed_wav = work_dir / "bed.wav"
    generate_bed_wav(bed_wav, total_duration, transitions)
    mixed_wav = work_dir / "audio_mix.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(vo_full),
            "-i",
            str(bed_wav),
            "-filter_complex",
            "[0:a]dynaudnorm=f=150:g=15:p=0.90:m=6.0[v];[1:a]volume=0.85[b];[v][b]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95,apad[out]",
            "-map",
            "[out]",
            "-t",
            f"{total_duration:.3f}",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(mixed_wav),
        ],
        check=True,
    )

    # 4. Captions (SRT + styled ASS)
    srt_path = out_dir / "captions.srt"
    ass_path = out_dir / "captions.ass"
    write_captions(all_words, srt_path, ass_path, accent)
    print("  [ok] Generated captions.srt & captions.ass")

    # 5. Per-scene 30fps animated motion-graphics clips
    clip_paths: list[Path] = []
    for idx, (scene, dur) in enumerate(zip(scenes, scene_durs)):
        clip = work_dir / f"clip_{idx + 1:02d}.mp4"
        print(f"  [anim] rendering scene {idx + 1:02d} ({scene['id']}, {dur:.2f}s @ {FPS}fps)...")
        render_animated_scene_clip(
            episode_dir=episode_dir,
            spec_root=spec_root,
            variant=variant,
            scene=scene,
            scene_index=idx,
            total_scenes=len(scenes),
            dur=dur,
            out_mp4=clip,
        )
        clip_paths.append(clip)

    # 6. Concatenate clips + burn-in ASS captions + mux mixed audio
    vid_list = work_dir / "vid_concat.txt"
    vid_list.write_text("\n".join(f"file '{c.resolve()}'" for c in clip_paths) + "\n", encoding="utf-8")
    raw_mp4 = work_dir / "video_raw.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(vid_list), "-c", "copy", str(raw_mp4)],
        check=True,
    )

    final_mp4 = out_dir / f"episode_{ep_num}_{vid}.mp4"
    ass_escaped = str(ass_path.resolve()).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(raw_mp4),
            "-i",
            str(mixed_wav),
            "-vf",
            f"subtitles='{ass_escaped}'",
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            str(final_mp4),
        ],
        check=True,
    )

    shutil.rmtree(work_dir, ignore_errors=True)
    size_mb = final_mp4.stat().st_size / (1024 * 1024)
    print(f"  [DONE] {final_mp4} ({size_mb:.2f} MB, {total_duration:.2f}s)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Render ai-signal-studio 9:16 episodes.")
    parser.add_argument("--episode", required=True, help="Path to episode directory containing render-spec.json")
    parser.add_argument("--variant", default="all", help="Variant id or 'all'")
    parser.add_argument("--storyboard-only", action="store_true", help="Only render storyboard frames, contact sheet, and covers")
    parser.add_argument("--tts-engine", choices=["auto", "edge", "espeak"], default="auto", help="TTS engine selection")
    args = parser.parse_args()

    episode_dir = Path(args.episode).resolve()
    spec_path = episode_dir / "render-spec.json"
    if not spec_path.exists():
        print(f"Error: {spec_path} not found", file=sys.stderr)
        return 1

    spec_root = json.loads(spec_path.read_text(encoding="utf-8"))
    variants = spec_root.get("variants", [])
    if args.variant != "all":
        variants = [v for v in variants if v["id"] == args.variant]
        if not variants:
            print(f"Error: variant '{args.variant}' not found in {spec_path}", file=sys.stderr)
            return 1

    for variant in variants:
        render_variant(episode_dir, spec_root, variant, args.storyboard_only, args.tts_engine)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
