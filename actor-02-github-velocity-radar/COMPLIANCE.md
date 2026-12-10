# GitHub API & Data Compliance Policy (`github-velocity-radar`)

This Actor exclusively queries official public GitHub REST API v3 endpoints (`https://api.github.com`) for public repository telemetry.

## Mandatory Guardrails

1. **Official Public API Only**:
   - No HTML scraping of GitHub profiles, login walls, or private endpoints.
   - Identifies politely via `User-Agent: Apify-GitHub-Velocity-Radar/1.0` and `Accept: application/vnd.github+json`.
2. **Rate-Limit Respect**:
   - Inspects `X-RateLimit-Remaining` and `Retry-After` headers.
   - Immediately stops querying when unauthenticated/authenticated quota is exhausted and emits structured `status: "skipped_rate_limited"` without charging `repo-analyzed`.
3. **Zero Personal Data (PII) Extraction**:
   - Never queries `/users/{user}` email endpoints, commit author emails, or private profiles.
   - Output contains only public repository metrics, release tags, and public issue titles/counts/categories.
4. **Optional Secret Token Handling**:
   - Users may optionally supply their own GitHub Personal Access Token (`githubToken`, marked `isSecret: true` in `input_schema.json`) to raise rate limits to 5,000 req/hour; tokens are never logged or stored in datasets.
