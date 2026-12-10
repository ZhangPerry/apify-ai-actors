# Compliance & Data Scope Policy (`llms-txt-sitemap-bundler`)

1. **Public Documentation Only**: Designed strictly for public technical documentation (`llms.txt`, `llms-full.txt`, `sitemap.xml`, public HTML/Markdown docs).
2. **`robots.txt` & Same-Origin Lock**: Checks `/robots.txt` before fetching any URL (`respectRobotsTxt: true` by default) and restricts crawling to the target origin (`sameOriginOnly: true` by default).
3. **No Auth, Paywall, or CAPTCHA Bypass**: Immediately skips HTTP 401/403/429 and challenge markers (`cf-challenge`, `g-recaptcha`, `h-captcha`, `cf-turnstile`, paywall gates) with **zero `doc-bundled` charge**.
4. **SSRF Protection**: Blocks non-HTTP(S) schemes, localhost, loopback, link-local (`169.254.0.0/16`), and RFC1918 private networks.
5. **No Personal Data Harvesting**: Targets documentation pages only; does not collect personal profiles or credentials.
