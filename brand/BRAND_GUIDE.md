# AI Signal Studio — Brand & Motion Guide

## Channel Identity
- **Studio Name:** AI Signal Studio
- **Handle:** `@theaisignalstudio` (YouTube & Instagram) · Facebook Page: `AI Signal Studio`
- **Mission:** Short-form intelligence for the 2027 AI era — discovering breaking AI updates, open-source AI tools & skills, and practical career/upskilling workflows.
- **Target Platforms:** YouTube Shorts, Instagram Reels, Facebook Reels (`1080×1920`, `30 fps`, H.264 MP4).

## Visual System (Locked)
- **Visual Signature:** Clean Editorial + **Signal Spark** emblem (`brand/signal-spark.svg`) — faceless, high-contrast motion graphics inspired by `reference-04` and `reference-02`.
- **Primary Canvas:** Warm editorial paper (`#F7F5F0`) with a subtle `48px` technical grid (`.bg-grid-paper`) or `32px` dot matrix (`.bg-dot-paper`).
- **Dark Climax Mode:** `#111110` background with subtle `rgba(232, 93, 42, 0.28)` radial spotlight for high-stakes takeaways and final rankings.
- **Accent Color:** Signal Orange (`#E85D2A`) for active progress rails, highlight words, status pills, and CTAs.
- **Typography:**
  - Headlines & UI: `Plus Jakarta Sans` (700/800)
  - Editorial Emphasis: `Instrument Serif` Italic in Signal Orange (e.g., *"2027"*, *"open-source"*, *"workflows"*)
  - Code / Badges / Repos: `JetBrains Mono`

## 4 Reusable Reel Archetypes
1. **Top-Stepper Roundup (`reference-04` style):** Horizontal progress stepper at top, bold step numbers, `"REAL SIGNAL"` repo/stat cards, dark-mode climax. *Primary template (`ep01`).*
2. **Listicle (`reference-01` style):** Dot-grid paper, floating dot-status pills, animated star counters.
3. **Split-Stage Demo (`reference-02` style):** Persistent top hook, center `16:9` demo frame with edge progress bar, bottom pill captions.
4. **Vertical Timeline Rail (`reference-03` style):** Left-side glowing progress spine, step pills, hub-and-spoke diagrams, zoomed-out checklist recap.

## Audio & Caption Standard
- **Voiceover:** Automated neural TTS via `scripts/generate_voiceover.py` (`edge-tts`, default `en-IN-PrabhatNeural` at `+14%` rate) outputting MP3 + word-boundary JSON timings.
- **UI SFX:** Synthesized crisp WAVs in `assets/sfx/` (`pop.wav`, `tick.wav`, `whoosh.wav`, `chime.wav`).
- **Safe Zones (`1080×1920`):** Keep primary text and cards within `top: 150px .. 1480px`, `left/right >= 72px` so YouTube/IG/FB UI overlays never cover content.
