# Apify AI Actors (Pay-Per-Event for n8n & AI Agents)

Three lightweight, compliance-first Apify Actors priced under Apify's 2026 Pay-Per-Event (PPE) model (`actor-01-ai-feed-cleaner`, `actor-02-github-velocity-radar`, and `actor-03-llms-txt-sitemap-bundler`), built to eliminate n8n 300s sync timeouts and LLM context window bloat.

- Developer Profile: https://apify.com/huanxi12301
- Free Companion n8n Templates: [`n8n-templates/`](./n8n-templates/)
- Live Daily AI Radar: https://ZhangPerry.github.io/ai-automation-radar/

## Actors
1. **`actor-01-ai-feed-cleaner/`** — Public web & RSS/Atom extractor returning clean LLM-ready Markdown + SHA-256 `contentHash`, with `fastMode` (`maxRunSecs: 240`, `maxCharsPerItem: 6000`), strict `robots.txt` check, SSRF guard, and paywall refusal.
2. **`actor-02-github-velocity-radar/`** — Official GitHub REST API v3 tracker scoring release velocity and clustering open-issue pain points with zero PII extraction.
3. **`actor-03-llms-txt-sitemap-bundler/`** — Browserless `/llms-full.txt`, `/llms.txt`, and `sitemap.xml` crawler emitting token-budgeted Markdown chunks for AI Agents and RAG.
