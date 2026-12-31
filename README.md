# AI Signal Studio (`@theaisignalstudio`)

An AI-powered automated content studio for discovering the latest AI updates, exploring open-source AI tools and skills, sharing AI career and upskilling insights, and producing engaging `1080×1920` short-form videos for YouTube Shorts, Instagram Reels, and Facebook Reels using **HyperFrames**, **Python/FFmpeg**, and **Google Antigravity**.

## Content Pillars

1. **AI Updates** — Latest releases, model shifts, and signal over noise.
2. **Open-Source Tools & Skills** — Practical open-source repos, agent workflows, and hands-on demos.
3. **AI Career & Upskilling Insights** — Data-backed shifts in roles, skills, hiring, and career strategy.

## Studio Structure

```text
ai-signal-studio/
├── brand/                 # Design tokens (brand-tokens.css), BRAND_GUIDE.md, signal-spark.svg
├── templates/             # Reusable HyperFrames notes & episode/ starter template
│   └── episode/           # Starter metadata, research brief, hooks, script, captions & render-spec
├── assets/sfx/            # Synthesized UI sound effects (pop, tick, whoosh, chime)
├── scripts/               # Automation utilities
│   ├── discover_topics.py     # Fetch trending AI GitHub repos & HN discussions
│   ├── generate_voiceover.py  # edge-tts MP3 + exact word-boundary JSON timings
│   ├── generate_sfx.py        # Synthesize royalty-free UI SFX
│   ├── build_captions.py      # Build timed captions HTML
│   ├── render_episode.py      # Reusable 9:16 renderer (Pillow + edge-tts + ASS + FFmpeg)
│   └── youtube_upload.py      # YouTube Data API v3 uploader
├── style-reference/       # Visual & motion references
├── raw-videos/            # Raw screen recordings / demos (git-ignored)
├── export/                # Final rendered 1080x1920 MP4s (git-ignored)
├── ep01/                  # HyperFrames composition project for Episode 01
└── episodes/
    └── ep-02-ai-skill-stack-2027/  # Episode 02 (Global & India cuts, research, hooks, captions, backdrops & storyboards)
```

## Quick Workflow (HyperFrames — `ep01/`)

1. **Discover topics:**
   `python scripts/discover_topics.py --days 14 --out topics-brief.md`
2. **Generate voiceover + word timings:**
   `python scripts/generate_voiceover.py --script-file ep01/script.txt --out ep01/assets/audio/ep01-voice.mp3`
3. **Check & preview composition:**
   Inside `ep01/`: `npx hyperframes check` and `npx hyperframes snapshot --at 1,8,16,24`
4. **Render MP4:**
   Inside `ep01/`: `npx hyperframes render --output ../export/ep01.mp4`
5. **Upload to YouTube Shorts:**
   `python scripts/youtube_upload.py --video export/ep01.mp4 --title "..." --privacy private`

## Automated 9:16 Pipeline (`scripts/render_episode.py` — `episodes/`)

Requires `ffmpeg`, `ffprobe`, Python `Pillow`, `edge-tts` (auto-fallback to `espeak-ng`), and `fonts-inter`.

```bash
# Render all variants (MP4 + word-highlighted captions + covers + storyboard contact sheet)
python3 scripts/render_episode.py --episode episodes/ep-02-ai-skill-stack-2027 --variant all

# Render only one variant
python3 scripts/render_episode.py --episode episodes/ep-02-ai-skill-stack-2027 --variant global
python3 scripts/render_episode.py --episode episodes/ep-02-ai-skill-stack-2027 --variant india

# Fast layout preview (storyboard PNGs, contact sheet & covers only)
python3 scripts/render_episode.py --episode episodes/ep-02-ai-skill-stack-2027 --storyboard-only
```
