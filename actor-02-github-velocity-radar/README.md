# GitHub Velocity & Pain-Point Radar (`github-velocity-radar`)

Production-ready **Apify Pay-Per-Event (PPE)** Actor for tech ops, developer advocates, product managers, and **n8n automation** teams. Uses official public GitHub REST APIs to measure repository velocity, track new releases, and cluster high-frequency user pain points from public issues—without scraping HTML or touching personal data.

## Key Features

- **Dual Discovery**: Track an explicit list of `repositories` (`owner/repo` or GitHub URLs) and/or discover trending repos via `searchQuery`.
- **Velocity & Release Tracking**: Captures star count, fork ratio, open issues, recent push activity, latest release tag/date, and release cadence within `lookbackDays`.
- **Pain-Point Clustering**: Filters out pull requests, scores open public issues by comment + reaction heat, and classifies recurring themes (`auth_oauth`, `rate_limit_network`, `memory_performance`, `deployment_docker`, `webhooks_integrations`, `docs_onboarding`, `ui_ux`, `general_bug`).
- **2026 Pay-Per-Event (PPE) Billing**:
  - `actor-start`: `$0.002` per run
  - `repo-analyzed`: `$0.0039` per public repository successfully analyzed (`$3.90 / 1,000 repos`)
  - Safe budget fallback: Stops cleanly before exceeding `APIFY_MAX_TOTAL_CHARGE_USD` and never bills for 404/rate-limited/failed repositories.

## Input Example

```json
{
  "repositories": ["n8n-io/n8n", "apify/apify-sdk-python"],
  "lookbackDays": 14,
  "maxIssuesPerRepo": 30,
  "maxReleasesPerRepo": 5,
  "includePainPoints": true
}
```

## Output Dataset Item Example

```json
{
  "repository": "n8n-io/n8n",
  "url": "https://github.com/n8n-io/n8n",
  "status": "analyzed",
  "stars": 213616,
  "forks": 31000,
  "openIssuesCount": 620,
  "velocityScore": 94.5,
  "latestRelease": {
    "tagName": "n8n@1.88.0",
    "publishedAt": "2026-12-09T10:00:00Z",
    "url": "https://github.com/n8n-io/n8n/releases/tag/n8n@1.88.0"
  },
  "recentReleasesCount": 4,
  "painPointSummary": {
    "topCategory": "webhooks_integrations",
    "categoryCounts": { "webhooks_integrations": 8, "auth_oauth": 5 },
    "topIssues": [
      {
        "number": 12345,
        "title": "Webhook timeout under burst concurrency",
        "url": "https://github.com/n8n-io/n8n/issues/12345",
        "category": "webhooks_integrations",
        "heatScore": 42,
        "comments": 18,
        "reactions": 24
      }
    ]
  },
  "analyzedAt": "2026-12-10T07:20:00Z"
}
```

## Unit Economics (Apify 2026 PPE)

- **Developer Share**: `80%` of gross event revenue (`0.8 * revenue - platform_compute_cost > 0`).
- **Typical 10-repo run** (256 MB RAM, ~15s = `0.00104 CU`):
  - Gross revenue: `$0.01 + 10 * $0.015 = $0.160`
  - Developer 80% share: `$0.128`
  - Platform compute cost (~$0.20/CU Starter): `~$0.00021`
  - Estimated net profit: **`~$0.1278` per run**
