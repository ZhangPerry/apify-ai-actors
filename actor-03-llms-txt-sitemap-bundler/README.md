# `llms.txt` & Sitemap AI Docs Bundler (`llms-txt-sitemap-bundler`)

Zero-browser, ultra-fast **Apify Pay-Per-Event (PPE)** Actor built for **MCP servers, RAG pipelines, and n8n vector-store syncs**. Automatically discovers `/llms-full.txt`, `/llms.txt`, and `robots.txt` / `sitemap.xml` documentation URLs, strips HTML boilerplate into clean Markdown chunks, and emits deduplicated LLM-ready payloads—without hitting `@apify/n8n-nodes-apify` 300s sync timeouts.

## Key Features

- **`llms.txt`-First Discovery**: Checks `/llms-full.txt` and `/llms.txt` before falling back to `robots.txt` `Sitemap:` directives and `/sitemap.xml` (including `<sitemapindex>`).
- **Zero Headless Browser Cost**: Pure Python standard library HTTP/XML/HTML pipeline running in 256 MB RAM.
- **n8n 300s Timeout & Token Guard (`fastMode: true` by default)**:
  - Caps per-chunk Markdown via `maxCharsPerChunk` (default `6000`, max `16000` in fastMode).
  - Enforces `maxRunSecs` (default `240s`) so synchronous n8n workflows return cleanly before 300s.
- **Strict Compliance**:
  - Honors `robots.txt` (`respectRobotsTxt: true`), locks scope via `sameOriginOnly: true`, blocks private/SSRF IPs, and refuses to bypass auth/paywall/CAPTCHA gates (zero charge on skipped/blocked pages).
- **2026 Pay-Per-Event (PPE) Billing**:
  - `actor-start`: `$0.002` per run
  - `doc-bundled`: `$0.0024` per documentation page or `llms-full.txt` section bundled (`$2.40 / 1,000 docs`)

## Input Example

```json
{
  "startUrl": "https://docs.n8n.io",
  "includePaths": ["/integrations/", "/workflows/"],
  "preferLlmsTxt": true,
  "outputMode": "per_doc_items",
  "maxDocs": 30,
  "fastMode": true,
  "maxCharsPerChunk": 6000,
  "maxRunSecs": 240,
  "respectRobotsTxt": true,
  "sameOriginOnly": true
}
```
