# Data handling

- **Raw data stays local.** `private/data/` is git-ignored. Raw API responses are never committed or published.
- **Published outputs are aggregates only:** counts, shares and medians with sample sizes. No ad text, titles, links, or employer or agency names.
- **Personal data:** ad descriptions can contain recruiters' names, emails and phone numbers. Emails and phone numbers are stripped (`radar.normalise.strip_pii`) wherever text is shown, and no personal names appear in any output.
- **Fixtures are synthetic.** `tests/fixtures/` contains invented ads only.
- **API use:** Reed enforces a per-key hourly request limit (observed: ~2,000 requests per hour; HTTP 403 "You have exceeded your per-hour request limit"), although its developer pages don't publish one. The collector paces requests at ~2.1 s (~1,700 per hour), waits out the limit when hit, retries other errors with exponential backoff, and stops after 5 consecutive failures. Check Reed's current terms before reusing this collector.
- **Secrets:** the API key is read from the environment or a git-ignored `.env`, and is never logged or stored.
