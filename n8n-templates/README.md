# Free n8n Workflow Templates (Powered by Apify PPE Actors)

Three ready-to-import, zero-boilerplate **n8n** workflow templates that turn public web feeds, GitHub telemetry, and `llms.txt`/sitemap docs into clean, actionable payloads using **Apify 2026 Pay-Per-Event (PPE)** Actors.

## Included Templates

1. **`01-daily-ai-intel-digest.json` — Daily AI Industry Intel Digest**
   - Fetches public AI release notes, engineering blogs, and RSS/Atom feeds via **`huanxi12301/ai-feed-cleaner`**.
   - Deduplicates by SHA-256 `contentHash`, estimates token counts, and formats a clean Markdown digest for Slack/Discord/Webhook delivery—with optional direct handoff to any AI Agent / LLM node.
   - **Estimated Apify PPE Run Cost**: ~$0.040/day for 20 clean items (`$0.002` start + `20 * $0.0019`).

2. **`02-daily-github-competitor-radar.json` — Daily GitHub Competitor Velocity & Pain-Point Radar**
   - Queries official public GitHub APIs via **`huanxi12301/github-velocity-radar`** for tracked competitor or ecosystem repos.
   - Ranks repositories by velocity score, flags new releases, and surfaces top high-heat user pain points (`auth_oauth`, `rate_limit_network`, `webhooks_integrations`, etc.).
   - **Estimated Apify PPE Run Cost**: ~$0.014/day for 3 tracked repos (`$0.002` start + `3 * $0.0039`).

3. **`03-daily-llms-txt-rag-sync.json` — Daily `llms.txt` & Sitemap RAG Docs Sync**
   - Probes `/llms-full.txt`, `/llms.txt`, and `robots.txt` / `sitemap.xml` via **`huanxi12301/llms-txt-sitemap-bundler`** without headless browsers.
   - Outputs deduplicated, token-counted Markdown chunks ready for Supabase/Qdrant/Pinecone RAG ingestion or Slack notifications.
   - **Estimated Apify PPE Run Cost**: ~$0.074/run for 30 bundled docs (`$0.002` start + `30 * $0.0024`).

## Large-Batch Best Practice (Avoiding n8n's 300s Sync Timeout)

- **Default Daily Batches (<= 25 URLs / <= 15 repos)**: `ai-feed-cleaner` runs with `fastMode: true`, `maxCharsPerItem: 6000`, and `maxRunSecs: 240`, returning compact LLM-ready Markdown well under `@apify/n8n-nodes-apify`'s 300s synchronous timeout without overflowing AI Agent context windows.
- **Extra-Large Batches (> 50 URLs or > 20 repos)**:
  1. Set `waitForFinish: false` on the **Apify - Run Actor** node.
  2. Either configure an **Apify Run Succeeded Webhook** pointing to an n8n `Webhook` trigger node, **or** insert a `Wait` (e.g., 30s) + `Get Run` status loop before calling `Apify - Get Cleaned Items` (`Datasets -> Get items`).

## Quick Setup (3 Minutes)


1. **Install the Official Apify Node in n8n**:
   - In n8n UI: **Settings → Community Nodes → Install** `@apify/n8n-nodes-apify`
   - Or via Docker env: `N8N_COMMUNITY_PACKAGES=@apify/n8n-nodes-apify`
2. **Import Template JSON**:
   - Open your n8n workflow canvas → **⋯ Menu → Import from File** → select either `.json` file.
3. **Add Your Credentials & Webhook**:
   - Open the two **Apify** nodes and select/create your **Apify API** credential (`APIFY_TOKEN`).
   - Update `actorId` if you fork or clone the Actors under another Apify username (default: `huanxi12301/...`).
   - Set `AI_DIGEST_WEBHOOK_URL` / `RADAR_WEBHOOK_URL` env vars (or paste your Slack/Discord incoming webhook URL directly in the HTTP Request node).
4. **Test**:
   - Click **Test workflow** via the `Manual Test Trigger` node before activating the daily schedule.
