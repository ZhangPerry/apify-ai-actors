# AI Feed Cleaner (`ai-feed-cleaner`)

Production-ready **Apify Pay-Per-Event (PPE)** Actor built to solve the two biggest `@apify/n8n-nodes-apify` pain points: **300s synchronous node timeouts** and **oversized raw HTML/JSON payloads blowing up AI Agent context windows**. It fetches public web pages and RSS/Atom feeds, enforces `robots.txt` and anti-bypass policies, strips boilerplate, and outputs compact **LLM-ready Markdown + structured JSON**.

## Key Features

- **n8n 300s Timeout & Token-Explosion Guard (`fastMode: true` by default)**:
  - Caps each item via `maxCharsPerItem` (default `6000` chars ≈ 1,500 tokens), trims links/headings, never emits raw HTML, and enforces `maxRunSecs` (default `240s`, max `290s` in fastMode) so synchronous n8n runs always return cleanly under 300s.
  - For extra-large batches (>50 URLs), set `waitForFinish: false` in n8n and trigger downstream processing via Apify Webhook or a `Wait` + `Get Dataset Items` polling loop.
- **Dual Input Mode**: Accepts both public webpage URLs (`urls`) and RSS/Atom feed URLs (`feedUrls`).
- **LLM-Ready Output**: Converts HTML and feed entries into token-efficient Markdown with preserved headings, code blocks, links, canonical URLs, and word/token counts.
- **Compliance First**:
  - Respects `robots.txt` directives (`respectRobotsTxt: true` by default).
  - Never bypasses paywalls, login gates, or CAPTCHAs/anti-bot challenges—detects and skips safely without charging `page-extracted`.
  - SSRF protection blocks private/loopback/metadata IP ranges.
- **2026 Pay-Per-Event (PPE) Billing**:
  - `actor-start`: `$0.002` per run
  - `page-extracted`: `$0.0019` per successfully extracted page or feed item (`$1.90 / 1,000 pages`)
  - Safe budget guard: Checks `ChargingManager` remaining budget (`APIFY_MAX_TOTAL_CHARGE_USD`) before extracting each item so runs stop gracefully at the user's spending cap.

## Input Example

```json
{
  "urls": [
    { "url": "https://docs.n8n.io/release-notes/" }
  ],
  "feedUrls": [
    "https://openai.com/news/rss.xml"
  ],
  "outputFormat": "markdown_and_json",
  "fastMode": true,
  "maxPages": 25,
  "maxCharsPerItem": 6000,
  "maxRunSecs": 240,
  "respectRobotsTxt": true,
  "includeLinks": true,
  "includeMetadata": true,
  "timeoutSecs": 12
}
```

## Output Dataset Item Example

```json
{
  "url": "https://example.com/post",
  "canonicalUrl": "https://example.com/post",
  "sourceType": "html",
  "status": "extracted",
  "title": "Example AI Release Notes",
  "description": "Summary of recent releases.",
  "publishedAt": "2026-12-09",
  "wordCount": 420,
  "estimatedTokens": 560,
  "contentHash": "9f86d081884c7d65...",
  "headings": ["Example AI Release Notes", "Key Changes"],
  "markdown": "# Example AI Release Notes\n\n...",
  "links": [{ "text": "Docs", "url": "https://example.com/docs" }],
  "extractedAt": "2026-12-10T07:15:00Z"
}
```

## Unit Economics (Apify 2026 PPE)

- **Developer Share**: `80%` of gross event revenue (`0.8 * revenue - platform_compute_cost > 0`).
- **Typical 100-page run** (256 MB RAM, ~25s = `0.00174 CU`):
  - Gross revenue: `$0.005 + 100 * $0.002 = $0.205`
  - Developer 80% share: `$0.164`
  - Platform compute cost (~$0.20/CU Starter): `~$0.00035`
  - Estimated net profit: **`~$0.1636` per run**

## Use with n8n & MCP

Pair with the free n8n workflow template in `../n8n-templates/01-daily-ai-intel-digest.json` via `@apify/n8n-nodes-apify` (`resource: "actor"`, `operation: "run"`).
