# Robots.txt & Data Compliance Policy (`ai-feed-cleaner`)

This Actor is strictly designed for lawful, publicly accessible web content and syndication feeds.

## Mandatory Guardrails

1. **`robots.txt` Compliance**:
   - Enabled by default (`respectRobotsTxt: true`).
   - Fetches and evaluates `/robots.txt` for every origin before requesting target paths.
   - Disallowed paths are logged and emitted with `status: "skipped_robots"` and **are never charged** the `page-extracted` event.
2. **No Paywall, Auth, or Anti-Bot Bypass**:
   - Does not store cookies, bypass logins, solve CAPTCHAs, or evade Cloudflare/Turnstile/bot challenges.
   - Pages returning HTTP 401/403/429 or challenge markers (`cf-challenge`, `g-recaptcha`, `h-captcha`, `turnstile`, paywall gates) immediately abort extraction for that URL and emit `status: "skipped_blocked"` with **zero `page-extracted` charge**.
3. **No Personal Data (PII) Harvesting**:
   - Intended for public documentation, blogs, changelogs, and RSS/Atom feeds.
   - Does not extract or target personal emails, phone numbers, or private user profiles.
4. **Network & SSRF Safety**:
   - Blocks non-HTTP(S) schemes, localhost, loopback, link-local (`169.254.0.0/16`), and RFC1918 private network ranges.
5. **Polite Identification**:
   - Uses a transparent User-Agent (`Apify-AI-Feed-Cleaner/1.0 (+https://apify.com)`) and strict per-request timeouts.
