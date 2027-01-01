# Episode 04 — Research Brief

- **Working Title:** Want AI to Call 10,000 Leads? Connect ChatGPT via MCP in 3 Steps.
- **Pillar:** Open-Source Tools & Skills (`open-source-tools`)
- **Target Format:** 60-second vertical short (`9:16`) — YouTube Shorts, Instagram Reels, Facebook Reels
- **Audience:** Founders, agencies, sales/ops teams (real estate, coaching, clinics, gyms), and AI automation builders
- **Last Verified:** 2027-01-01

## 1. Core Thesis

> **You don't need a custom dialer dashboard anymore.** Connect ChatGPT to a voice AI agent via **MCP (Model Context Protocol)** in 3 steps: upload your opted-in lead list, let the AI agent qualify calls and trigger instant **WhatsApp follow-ups**, and log every outcome—as long as you respect **consent & DND rules**.

## 2. Myth vs. Reality

| Common Belief | Verified Signal (Late 2026 / 2027) |
| --- | --- |
| "You need Developer Mode or complex code to connect external tools to ChatGPT." | OpenAI removed the Developer Mode prerequisite: open **Plugins → `+` (Add) → `Add custom MCP server`** with a public HTTPS MCP endpoint (OpenAI Help Center, Dec 31, 2026). |
| "ChatGPT itself places the phone calls." | ChatGPT acts as the **orchestrator**, while a voice AI + telephony MCP server (e.g., **Vapi**, **Retell AI**, **Twilio MCP**) places the calls and returns call status/transcripts. |
| "You can blast 10,000 cold numbers with AI voice calls." | In India, TRAI's **Sep 18, 2026** TCCCPR Third Amendment classifies AI voice calls as **A2P calls**: you must declare automated calling on **DLT**, use registered **140 / 1600 / 1601** series, scrub **DND**, and call only **opted-in** leads. |

## 3. Verified Technical & Compliance Facts

### A. ChatGPT Custom MCP Server Setup (OpenAI Docs, Dec 2026)
- **Path in ChatGPT Web:** `Plugins` → click **`+`** (Add) → **`Add custom MCP server`** → enter name, public HTTPS server URL (or OpenAI Secure MCP Tunnel), and auth (OAuth or token).
- **Plan scope:** Full read + write actions on Business, Enterprise, and Edu; Pro supports read/fetch tools. Server must be reachable over public HTTPS (not local stdio without a tunnel).

### B. Voice AI + Telephony + WhatsApp Stack
- **Voice AI MCP layer:** Platforms like **Vapi** (registers ~13 tools across assistants, calls, phone numbers, and tool definitions), **Retell AI**, and **Twilio MCP** expose call-initiation and status tools over MCP.
- **Workflow loop:**
  1. Upload CSV / lead sheet (`Name`, `Phone`, `Inquiry`, `Consent`).
  2. Prompt ChatGPT to call `@YourVoiceMCP` in batches.
  3. Webhook / MCP tool sends **WhatsApp** details (brochure, booking link) only to **interested** leads and logs structured outcomes (`Interested`, `Callback`, `Not Interested`).

### C. India Telecom & Data Compliance (TRAI + DPDP)
- **TRAI TCCCPR Third Amendment (Sep 18, 2026):** Automated / AI voice calls are classified as **A2P calls** and must be declared to the telecom operator (DLT).
- **Number series & DND:** Promotional calls must use registered **140** series numbers (service/transactional: **1600** / **1601** for eligible sectors), scrub against **DND**, respect permitted calling hours, and rely on explicit opt-in or recent inquiry consent.
- **Transparency:** Disclosing at the start of the call that an AI assistant is speaking is recommended best practice (RBI FREE-AI framework).

## 4. Actionable Takeaway (3-Step Setup)

1. **Open Plugins → `+` → Add Custom MCP Server** in ChatGPT and paste your Voice AI MCP HTTPS URL.
2. **Upload Opted-In Leads** (CSV/Sheet) and tell ChatGPT the qualification script + WhatsApp trigger rule.
3. **Review Live Report:** Qualified leads get instant WhatsApp details; uninterested numbers are skipped or closed cleanly.

## 5. Source Index

| # | Report / Doc | Publisher | Published | URL |
| --- | --- | --- | --- | --- |
| 1 | *Connecting custom MCP servers in ChatGPT* | OpenAI Help Center | 2026-12-31 | https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt |
| 2 | *Add custom MCP server* | OpenAI Developers | 2026-12-01 | https://developers.openai.com/api/docs/guides/custom-mcp-server |
| 3 | *Building with AI? Why You Should Connect Twilio's MCP Server* | Twilio | 2026-06-08 | https://www.twilio.com/en-us/blog/developers/best-practices/why-connect-twilio-mcp-server |
| 4 | *TCCCPR Third Amendment Regulations, 2026* | TRAI | 2026-09-18 | https://www.trai.gov.in/sites/default/files/2026-09/Regulation_18092026.pdf |
