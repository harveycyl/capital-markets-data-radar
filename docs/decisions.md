# Decision log

| Date | Decision | Why |
|---|---|---|
| 2026-12-06 | Standard library only (urllib, json, unittest) | Zero setup for the snapshot stage; heavier tooling arrives with the Databricks/dbt pipeline |
| 2026-12-06 | Collect every page of every query and details for **every** ad, not just relevant ones | Live-only API: anything not stored is lost. Noisy PE-adjacent ads (finance, ops) still describe the market |
| 2026-12-06 | Rules in `rules/rules_v1.json`, not code | Every figure traces to a versioned rule; changes are reviewable |
| 2026-12-06 | Trust Reed `partTime` only when `fullTime` is false | Observed `partTime = true` with `fullTime = true` on full-time contracts |
| 2026-12-06 | Title "contract / interim / FTC / N months" overrides `contractType = Permanent` | Observed fixed-term and 6-month contracts labelled Permanent |
| 2026-12-06 | Fixed v1 false positives: valuation⊂evaluation, waterfall methodology, talent/customer acquisition | Found by reading the top-scored ads of the first run |
| 2026-12-06 | Public outputs carry no company names | Aggregates answer the market questions; naming employers adds little and sits awkwardly with the source's terms |
| 2026-12-06 | Reed rate limit: none published, no rate-limit headers; ~500 calls at 0.6 s spacing ran with no throttling | Recorded so later runs can be sized; to be confirmed with Reed |
