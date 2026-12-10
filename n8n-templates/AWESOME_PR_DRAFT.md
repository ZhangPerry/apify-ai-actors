# Niche Awesome List PR Drafts

Target high-signal, niche Awesome repositories (avoiding spammy mass submissions; open 1 clean PR per repo after the Actor Store URLs and GitHub template repo are live).

---

## Draft 1: n8n Community Template Lists (e.g., `enescingoz/awesome-n8n-templates`, `wassupjay/n8n-free-templates`)

- **PR Title**: `Add 2 free n8n templates for LLM-ready web/RSS cleaning & GitHub velocity radar`
- **PR Body**:
  ```markdown
  ## Summary
  Adds two free, import-ready n8n workflow templates built with the official `@apify/n8n-nodes-apify` integration:

  1. **Daily AI Industry Intel Digest** (`01-daily-ai-intel-digest.json`): Extracts public web pages & RSS/Atom feeds into clean, deduplicated LLM-ready Markdown + JSON (with `robots.txt` compliance) and pushes a daily digest via webhook.
  2. **Daily GitHub Competitor Velocity & Pain-Point Radar** (`02-daily-github-competitor-radar.json`): Queries official public GitHub APIs to track release cadence, velocity scores, and clustered open-issue pain points.

  ## Verification
  - Validated against n8n workflow JSON schema (`executionOrder: v1`).
  - Zero paid LLM keys required out of the box (deterministic Code node formatter included; easy to wire into any AI Agent node).
  ```
- **Suggested Markdown Entry**:
  ```markdown
  - [Daily AI Industry Intel Digest (Web + RSS to Clean Markdown)](https://github.com/ZhangPerry/apify-ai-actors/blob/main/n8n-templates/01-daily-ai-intel-digest.json) - Clean public web/RSS feeds into token-counted Markdown via Apify and push daily Slack/Discord digests.
  - [Daily GitHub Competitor Velocity & Pain-Point Radar](https://github.com/ZhangPerry/apify-ai-actors/blob/main/n8n-templates/02-daily-github-competitor-radar.json) - Track competitor GitHub releases, velocity scores, and top user pain points automatically.
  ```

---

## Draft 2: MCP / AI Agent & Web Data Tool Lists (e.g., `awesome-mcp-servers` / `awesome-ai-agents` / Apify Store Ecosystem)

- **PR Title**: `Add AI Feed Cleaner (LLM-ready web & RSS Markdown extractor for MCP/n8n)`
- **PR Body**:
  ```markdown
  ## Summary
  Adds **AI Feed Cleaner**, an open-source, `robots.txt`-compliant Apify Actor designed for MCP pipelines, RAG ingestion, and n8n AI Agents.

  - Strips navbars, scripts, ads, and cookie banners into clean Markdown + SHA-256 deduplicated JSON metadata.
  - Includes an accompanying free n8n workflow template and strict compliance guardrails (no paywall/CAPTCHA bypass, no PII harvesting).
  ```
- **Suggested Markdown Entry**:
  ```markdown
  - [AI Feed Cleaner](https://apify.com/huanxi12301/ai-feed-cleaner) - `robots.txt`-compliant web & RSS/Atom cleaner producing token-efficient Markdown + JSON for n8n and MCP agents.
  ```
