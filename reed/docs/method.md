# Method

## Collection
- **Source:** Reed Jobseeker API, UK-wide, no salary or location filter.
- **Queries:** [`collector/queries.json`](../collector/queries.json): broad data & AI roles plus PE-, investor-reporting- and startup-flavoured searches, each run per job type (contract, part-time, permanent).
- **Coverage:** every page of every query (100 results per page), then the details endpoint for every unique ad. Data/AI-relevant ads are fetched first, so an interrupted run still covers the core.
- **Storage:** raw responses are stored untouched with the request URL, HTTP status, timestamp and collector version (never the key).

## Counting definitions
- **Ad** = one Reed job id. Snapshot tables count unique ads per run.
- **Data/AI role** = title matches a data/AI pattern, or the text names at least two data tools/practices, and the title is not a known noise pattern (data entry, administrator…).
- **PE-linked** = segment `pe_firm`, `pe_portco` or `pe_jv`. **VC-linked** = `vc_early` or `vc_growth`. Everything else is `other`.
- **Job type** comes from Reed's `contractType`, overridden to *contract* when the title says contract / interim / FTC / N months, and to *part-time* only when Reed marks it part-time **and not** full-time, or the text says part-time / fractional. Reed's `partTime` flag alone is unreliable: it is often true alongside `fullTime = true`.
- **Day rate** = from the text (`£600–£700 per day`), else Reed's salary when it is marked per day or falls within £150–£2,500. Medians use the midpoint of the range.
- **Working days vs onsite days:** "3 days a week in the office" is an *onsite* pattern, not part-time; numbers near office/hybrid words are counted as onsite days.
- **Channel** = agency if the employer name matches a recruiter pattern or a known agency, else direct.

## Segment rules (first match wins)
| Rule | Segment | Signal |
|---|---|---|
| S01 | pe_jv | joint venture / JV **and** a PE term |
| S02 | pe_firm | "private equity firm/house/fund/manager", "PE firm" |
| S03 | pe_portco | PE-backed, backed by private equity, portfolio company, buy-and-build, recently acquired by |
| S10 | vc_growth | Series B–F, scale-up, unicorn, growth-stage, pre-IPO |
| S11 | vc_early | pre-seed, seed-funded, Series A, early-stage, founding engineer, first data hire |
| S12 | vc_early | VC-backed, venture-backed, "raised £Xm", start-up (stage unknown → early by default) |
| S90 | pe_firm | bare "private equity" (lowest priority catch-all) |

All patterns: [`rules/reed_rules_v1.json`](../rules/reed_rules_v1.json).

## Known limits and false positives (rules v1)
- **Not yet validated against hand labels.** Treat every share as indicative until the evaluation step reports precision and recall.
- **S90** fires on wealth and investment managers that mention private equity as one line of business, and on ads listing "PE-backed" companies as *preferred experience*.
- **S12** "start-up" fires when startups are listed as preferred experience rather than the employer.
- **Agency detection** is a name pattern list; some agencies slip through as "direct".
- **Duplicates:** the same role posted by several agencies counts once per ad. Cross-agency de-duplication is on the roadmap.
- **Reed coverage:** many startups hire through their own careers pages, so VC-linked figures are a lower bound.

Fixed in v1 after review of the first run: "valuation" matching inside "evaluation"; "waterfall" (delivery methodology) counted as a fund waterfall; "talent / customer acquisition" counted as M&A.
