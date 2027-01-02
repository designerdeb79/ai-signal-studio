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
│   ├── meta_publish.py        # Meta Graph API v27.0 publisher (FB Reels & IG Reels)
│   ├── meta_comment_dm.py     # Zero-cost FB & IG Comment-to-DM webhook server (stdlib)
│   └── youtube_upload.py      # YouTube Data API v3 uploader
├── .github/workflows/
│   ├── render-episode.yml     # Render HyperFrames episodes from any device
│   └── publish-meta.yml       # Render & publish (or dry-run) Meta Reels via secrets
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

## Publishing to Facebook & Instagram Reels (`scripts/meta_publish.py`)

Uses Meta Graph API **`v27.0`** with resumable binary uploads to `rupload.facebook.com` (or hosted HTTPS `--video-url`).

### Required Secrets (GitHub Actions or local env / `.secrets/meta.json`)

- **`META_PAGE_ACCESS_TOKEN`** *(required)* — Long-lived Page access token with `pages_show_list`, `pages_read_engagement`, `pages_manage_posts` (plus `instagram_basic` & `instagram_content_publish` for Instagram Reels).
- **`FB_PAGE_ID`** *(optional)* — Defaults to `61598492241675` (`AI Signal Studio`).
- **`IG_USER_ID`** *(optional)* — Auto-discovered from the linked Facebook Page if omitted.
- **`IG_ACCESS_TOKEN`** *(optional)* — Separate Instagram token if not using the Page token.
- **`META_GRAPH_API_VERSION`** *(optional repo variable)* — Defaults to `v27.0`.

### Local Commands

```bash
# Verify Page token & auto-discover linked Instagram Business ID
python3 scripts/meta_publish.py --check-auth

# Dry-run validate MP4 specs & captions (no API calls)
python3 scripts/meta_publish.py \
  --video episodes/ep-02-ai-skill-stack-2027/output/india/episode_02_india.mp4 \
  --caption "India is adopting AI faster than the global average (WEF 2027)." \
  --platforms both --dry-run

# Save Facebook Reel as DRAFT (or pass --fb-state PUBLISHED)
python3 scripts/meta_publish.py \
  --video episodes/ep-02-ai-skill-stack-2027/output/india/episode_02_india.mp4 \
  --title "India's 28% AI Jobs Headline Explained" \
  --caption-file path/to/caption.txt \
  --platforms fb --fb-state DRAFT
```

Or trigger **Actions → Publish Meta Reels** (`.github/workflows/publish-meta.yml`) from any device (`dry_run` defaults to `true`, `fb_state` defaults to `DRAFT`).

## Zero-Cost Comment-to-DM Webhook (`scripts/meta_comment_dm.py`)

Automatically sends a Private Reply DM with your episode's setup link (and rotates a public comment reply) whenever a viewer comments a keyword on Facebook or Instagram—with **zero third-party SaaS fees**.

1. Configure keywords, rotated replies, and `dm_text` in `episodes/<slug>/dm-automation.json` (template at `templates/episode/dm-automation.json`).
2. Run locally (`PORT=8080 python3 scripts/meta_comment_dm.py`) or deploy to any free HTTPS host (e.g., Google Cloud Run free tier).
3. In **Meta for Developers → Your App → Webhooks**:
   - **Callback URL:** `https://<your-host>/webhook`
   - **Verify Token:** matches `META_VERIFY_TOKEN`
   - Subscribe to **Instagram → `comments`** and **Page → `feed`**.
4. Required env vars: `META_PAGE_ACCESS_TOKEN`, `META_VERIFY_TOKEN`, and `META_APP_SECRET` (optional `FB_PAGE_ID`, `IG_USER_ID`).

