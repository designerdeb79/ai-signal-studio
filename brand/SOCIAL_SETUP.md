# Social Media Channel & Page Setup Kit — AI Signal Studio

Everything below is ready to copy-paste when creating your **YouTube Channel**, **Instagram Professional Account**, and **Facebook Page**.

---

## Live Channel & Page Registry
- **YouTube Channel:** `AI Signal Studio` (`@theaisignalstudio`) — [youtube.com/@theaisignalstudio](https://www.youtube.com/@theaisignalstudio) · Channel ID: `UCgAO2z9TZpn7twcNLjtHvoQ`
- **Instagram Account:** `theaisignalstudio` — [instagram.com/theaisignalstudio](https://www.instagram.com/theaisignalstudio/)
- **Facebook Page:** `AI Signal Studio` (`@theaisignalstudio`) — [facebook.com/theaisignalstudio](https://www.facebook.com/theaisignalstudio) (Page ID `61598492241675`)

---

## 1. Ready-to-Upload Brand Assets
- **Profile Picture (YouTube / Instagram / Facebook):** `brand/social-assets/profile-avatar-1024.png` (`1024×1024`)
- **YouTube Channel Banner:** `brand/social-assets/youtube-banner-2560x1440.png` (`2560×1440`, text centered inside the `1546×423` mobile/desktop safe zone)
- **Facebook Page Cover:** `brand/social-assets/facebook-cover-1640x624.png` (`1640×624`)

---

## 2. Shared Identity & Fallback Handles
- **Display Name:** `AI Signal Studio`
- **Primary Handle:** `@theaisignalstudio` (live on YouTube & Instagram)
- **Facebook Page Name:** `AI Signal Studio` (Page ID `61598492241675`)

---

## 3. YouTube Channel Setup
1. Open [youtube.com/account](https://www.youtube.com/account) → click **Create a new channel** (or **Add or manage your channels**).
2. **Channel Name:** `AI Signal Studio`
3. **Handle:** `@aisignalstudio`
4. Open **YouTube Studio → Customization → Profile**:
   - Upload `profile-avatar-1024.png`
   - Upload `youtube-banner-2560x1440.png`
   - **Description (copy-paste):**
     > Cutting through the AI noise for the 2027 era.
     >
     > Every week we break down:
     > • Latest AI updates & model releases
     > • Free, open-source AI tools, MCPs & agent skills
     > • Practical AI workflows for builders, engineers & career growth
     >
     > Built with automated motion graphics and open-source tools. Subscribe for sharp, 60-second signals.
5. **YouTube Studio → Settings → Channel → Basic info**:
   - **Country of residence:** Your country
   - **Keywords (copy-paste):**
     `AI updates 2027, open source AI tools, AI agents, MCP skills, AI career upskilling, AI automation, developer workflows, HyperFrames, Google Antigravity`
6. **YouTube Studio → Settings → Upload defaults → Advanced settings**:
   - **Category:** `Science & Technology` (ID `28` — matches `scripts/youtube_upload.py`)
7. **Connect to Automation (`scripts/youtube_upload.py`):**
   - Put your Google Cloud Desktop OAuth JSON at `.secrets/client_secret.json`
   - Run: `python scripts/youtube_upload.py --auth-only` and select the new **AI Signal Studio** channel.
   - Note the printed Channel ID (`UC...`) and set `$env:YOUTUBE_CHANNEL_ID="UC..."` (or pass `--expected-channel-id`) so uploads never go to `@ChaiwalaBilli` by mistake.

---

## 4. Instagram Professional Account Setup
1. Create a new Instagram account (or open **Add Account** in the Instagram app / [instagram.com](https://www.instagram.com)).
2. **Username:** `aisignalstudio`
3. **Name:** `AI Signal Studio · 2027 AI`
4. Upload `profile-avatar-1024.png`.
5. **Bio (150-char limit — copy-paste):**
   > 2027 AI updates, open-source tools & agent skills ⚡
   > Build automated workflows, not just prompts.
   > 👇 Comment SIGNAL on reels for links
6. **Switch to Professional Account:**
   - **Settings → Account type and tools → Switch to professional account → Creator** (or **Business** if you plan to connect Meta Business Suite / ManyChat DM automation)
   - **Category:** `Science & Tech` or `Digital Creator`

---

## 5. Facebook Page Setup & Meta Linking
1. Open [facebook.com/pages/create](https://www.facebook.com/pages/create).
2. **Page Name:** `AI Signal Studio`
3. **Category:** `Science & Technology` (or `Software` / `Digital Creator`)
4. **Bio (copy-paste):**
   > Short-form intelligence for the 2027 AI era — open-source AI tools, agent skills, and practical upskilling workflows.
5. Upload `profile-avatar-1024.png` as the Profile Picture and `facebook-cover-1640x624.png` as the Cover Photo.
6. **Link Instagram + Facebook in Meta Business Suite:**
   - Open [business.facebook.com](https://business.facebook.com) → **Settings → Business Assets / Linked Accounts** → connect your Instagram account to your **AI Signal Studio** Facebook Page so Reels can be cross-posted or scheduled from one place.

---

## 6. First Upload Copy for Episode 01 (`export/ep01.mp4`)
- **Title (YouTube Shorts):** `5 AI Shifts Redefining 2027 (What to Learn Now) #ai #2027 #opensource`
- **Caption (IG / FB / YT Description):**
  > 2027 starts tomorrow. Here are the 5 shifts changing how we build, work, and learn:
  >
  > 01. Agents replace chatboxes (Skills + MCP)
  > 02. Open-source & local stacks catch up
  > 03. Code-first media & motion graphics
  > 04. CLI-first control for creative apps
  > 05. System builders win over prompt-only users
  >
  > Comment SIGNAL and follow @theaisignalstudio for weekly AI tool & skill breakdowns.
  >
  > #ai2027 #opensourceai #aiagents #aitools #coding #upskilling #theaisignalstudio
