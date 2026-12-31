# AI Signal Studio (`@theaisignalstudio`)

An AI-powered automated content studio for discovering the latest AI updates, exploring open-source AI tools and skills, sharing AI career and upskilling insights, and producing engaging `1080×1920` short-form videos for YouTube Shorts, Instagram Reels, and Facebook Reels using **HyperFrames** and **Google Antigravity**.

## Studio Structure

```text
ai-signal-studio/
├── brand/                 # Design tokens (brand-tokens.css), BRAND_GUIDE.md, signal-spark.svg
├── templates/             # Reusable HyperFrames archetype notes & patterns
├── assets/sfx/            # Synthesized UI sound effects (pop, tick, whoosh, chime)
├── scripts/               # Automation utilities
│   ├── discover_topics.py     # Fetch trending AI GitHub repos & HN discussions
│   ├── generate_voiceover.py  # edge-tts MP3 + exact word-boundary JSON timings
│   ├── generate_sfx.py        # Synthesize royalty-free UI SFX
│   └── youtube_upload.py      # YouTube Data API v3 uploader
├── style-reference/       # Visual & motion references
├── raw-videos/            # Raw screen recordings / demos (git-ignored)
├── export/                # Final rendered 1080x1920 MP4s (git-ignored)
└── ep01/                  # HyperFrames composition project for Episode 01
```

## Quick Workflow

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
