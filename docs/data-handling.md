# Data handling

- **Raw data stays local.** `data/` is git-ignored. Raw API responses are never committed or published.
- **Published outputs are aggregates only:** counts, shares and medians with sample sizes. No ad text, titles, links, or employer or agency names.
- **Personal data:** ad descriptions can contain recruiters' names, emails and phone numbers. Emails and phone numbers are stripped (`radar.normalise.strip_pii`) wherever text is shown, and no personal names appear in any output.
- **Fixtures are synthetic.** `tests/fixtures/` contains invented ads only.
- **API use:** requests carry a polite delay (~0.6 s) and exponential backoff, and a run stops after 5 consecutive failures. Reed's developer pages state no rate limit; check Reed's current terms before reusing this collector.
- **Secrets:** the API key is read from the environment or a git-ignored `.env`, and is never logged or stored.
