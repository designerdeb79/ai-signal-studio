# Reusable Reel Templates & Component Patterns

Each archetype in [BRAND_GUIDE.md](../brand/BRAND_GUIDE.md) maps to a HyperFrames HTML/GSAP pattern:

1. **Top-Stepper Roundup (`reference-04` style)** — `ep01` implements this as the studio's primary reusable pattern:
   - Horizontal progress track + node dots across the top safe zone (`top: 90px`)
   - Step header badge + large watermark number (`01`–`05`)
   - `"REAL SIGNAL"` / `"GITHUB"` / `"TERMINAL"` proof cards
   - Dark-mode radial-glow climax slide before CTA
   - Word-synced caption pills + comment-keyword CTA card
2. **Listicle + Mascot (`reference-01` style)** — Dot-grid paper, floating status-dot pills, animated counter, bottom-left SVG mascot.
3. **Split-Stage Demo (`reference-02` style)** — Persistent top hook, central `16:9` product recording stage with edge progress bar, bottom pill captions.
4. **Vertical Timeline Rail (`reference-03` style)** — Left-side vertical glowing spine, step pills, hub-and-spoke diagram, zoomed-out checklist recap.

All templates pull design tokens from `../brand/brand-tokens.css` (or inline equivalents for standalone portable episodes) and render at `1080×1920`, `30 fps`.
