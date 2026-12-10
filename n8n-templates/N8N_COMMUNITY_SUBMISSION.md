# n8n Community Workflows Submission Copy

Use these ready-to-publish descriptions when submitting the templates to the **n8n Creators / Community Workflow Library** (https://n8n.io/workflows/).

---

## Template 1: Fix `@apify/n8n-nodes-apify` 300s Timeout & Token Explosion — Daily AI Intel Digest

- **Suggested Title**: `Fix Apify 300s Sync Timeout & LLM Token Bloat: Daily AI Web/RSS Digest`
- **Categories**: `AI`, `Content & Marketing`, `Engineering & IT`
- **Short Summary (<= 160 chars)**:
  `Eliminate @apify/n8n-nodes-apify 300s timeouts & LLM context bloat: clean web/RSS feeds with fastMode + maxCharsPerItem into a daily Slack/Discord digest.`

### Workflow Description
**Tired of `@apify/n8n-nodes-apify` hitting n8n's 300-second synchronous timeout or dumping megabytes of raw HTML/JSON that blow up your AI Agent's context window?**

This workflow solves both bottlenecks out of the box. It calls the **`ai-feed-cleaner`** Apify Actor with **`fastMode: true`**, **`maxCharsPerItem: 6000`**, and **`maxRunSecs: 240`**—stripping scripts, navbars, and boilerplate before data ever reaches n8n, deduplicating by SHA-256 `contentHash`, and delivering a crisp daily digest (or ready-to-reason chunks for your AI Agent node).

> **Scaling Best Practice for Extra-Large Batches (>50 URLs)**: Switch `waitForFinish` to `false` on the Apify Run node and use an **Apify Webhook** trigger or a **Wait + Get Dataset polling** loop so massive crawls never contend with n8n's 300s HTTP timeout.

### How It Works
1. **Schedule / Manual Trigger**: Fires daily at 08:00 or on manual test.
2. **Apify - Run AI Feed Cleaner**: Cleans configured URLs and RSS/Atom feeds into structured Markdown + metadata.
3. **Apify - Get Cleaned Items**: Retrieves the run dataset items.
4. **Format AI Intel Digest (Code Node)**: Deduplicates by `contentHash`, sorts, and formats a readable Markdown summary with token counts.
5. **IF + HTTP Request**: Sends the digest to your webhook only when new items exist.

### Setup Instructions
1. Install the `@apify/n8n-nodes-apify` community node.
2. Connect your Apify API credential.
3. Customize `urls` and `feedUrls` in the Apify node JSON input and set your Slack/Discord webhook URL.

---

## Template 2: Daily GitHub Competitor Velocity & Pain-Point Radar

- **Suggested Title**: `Daily GitHub Competitor Release & Issue Pain-Point Radar (Apify)`
- **Categories**: `Engineering & IT`, `Product`, `DevOps`
- **Short Summary (<= 160 chars)**:
  `Track competitor GitHub repos daily via official APIs: score release velocity, cluster top user pain points from open issues, and alert Slack/Discord.`

### Workflow Description
Monitor open-source competitors, upstream dependencies, or ecosystem tools automatically without hitting unauthenticated script fragility or manually reading hundreds of GitHub issues.

This template calls the **`github-velocity-radar`** Apify Actor (using official GitHub REST APIs with zero PII extraction), ranks repositories by velocity score, highlights the latest releases, clusters high-heat user pain points (`auth_oauth`, `webhooks_integrations`, `rate_limit_network`, etc.), and delivers a concise daily scorecard to your team channel.

### Setup Instructions
1. Install `@apify/n8n-nodes-apify` and connect your Apify credential.
2. Edit the `repositories` array (`owner/repo`) in the Apify Run node.
3. Optionally pass a read-only `githubToken` for higher API limits and configure your webhook URL.

---

## Template 3: Zero-Browser `llms.txt` & Sitemap Docs Sync for RAG & AI Agents

- **Suggested Title**: `Sync llms.txt & Sitemap Docs into Clean RAG Chunks (Zero Headless Browser, Apify)`
- **Categories**: `AI`, `Engineering & IT`, `Knowledge Management`
- **Short Summary (<= 160 chars)**:
  `Auto-discover /llms-full.txt, /llms.txt & sitemap.xml without slow headless browsers—deduplicate by SHA-256 and emit 300s-safe Markdown chunks for RAG.`

### Workflow Description
Keep your AI Agent or RAG vector database synchronized with upstream framework documentation without paying for heavy Chromium crawls or hitting `@apify/n8n-nodes-apify`'s 300s sync timeout.

This template calls **`huanxi12301/llms-txt-sitemap-bundler`** (`fastMode: true`, `maxCharsPerChunk: 6000`, `maxRunSecs: 240`), checking `/llms-full.txt` and `/llms.txt` before falling back to `robots.txt` / `sitemap.xml`, deduplicating chunks by `contentHash`, and forwarding clean Markdown payloads to your vector store webhook or team channel.

### Setup Instructions
1. Install `@apify/n8n-nodes-apify` and connect your Apify API credential.
2. Set `startUrl` (and optional `includePaths`) in the Apify Run node.
3. Point `Push Clean Docs to RAG / Webhook` to your Supabase/Qdrant/Pinecone ingestion endpoint or Slack webhook (use `waitForFinish: false` + Webhook/Wait polling for >60 docs).
