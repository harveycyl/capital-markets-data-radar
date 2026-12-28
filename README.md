# Capital Markets Data Radar

**How data and AI work is changing across capital-intensive businesses: private equity firms, their portfolio companies and joint ventures, real-asset operators, and venture-backed startups. Measured from public UK job ads.**

Capital-intensive businesses run on numbers that investors, lenders and auditors check: occupancy, NAV, covenant headroom, the KPI pack for the next board meeting. Their data work therefore looks different from the generic "data engineer" market, and it moves at the speed of deals: an acquisition, an add-on to integrate, an exit to prepare, a funding round to close.

I built this radar to understand that market from evidence rather than anecdote, and to keep my own skills in step with it. Each run answers a few plain questions:

- **Who is asking?** PE firms, PE-backed portfolio companies, joint ventures, early- and growth-stage startups, and everyone else, side by side.
- **What is the work about?** Sectors (fintech, proptech, real assets, private-markets tech…), PE value-creation moments (acquisitions, integration, exits, portfolio and LP reporting), and product-engineering signals (greenfield builds, AI features, evaluation, streaming).
- **What does it take?** The tools *and* the domain knowledge asked for: fund and LP reporting, valuation, due diligence, data quality, governance, retrieval and evaluation for AI.
- **On what terms?** Contract vs permanent, day rates and salaries, IR35 status, and how often ads state them at all.
- **Through whom?** How much of the market runs through agencies, and how concentrated it is.

The full list is in [reed/docs/questions.md](reed/docs/questions.md).

## Latest findings

Aggregate snapshots live in [`reed/findings/`](reed/findings/). They hold counts, shares and medians only: no ad text, no links, no company names. Every share shows its sample size, and cells with fewer than 10 ads are flagged.

## Layout

Each data source has its own top-level folder with its collector, rules, code, tests, docs and findings. `reed/` (job ads) is the first; paths below are relative to it. Secrets sit in one `.env` at the top.

## How it works

```
Reed Jobseeker API ──► collector/  (every page of every query, full details for every ad)
                          │  raw JSON, untouched, git-ignored (private/data/raw/)
                          ▼
                       src/radar/extract.py   deterministic rules from rules/reed_rules_v1.json
                          │  one feature row per ad: segment, sector, tools, knowledge, IR35, rate…
                          ▼
                       src/radar/market_shape.py ──► findings/<YYYY-MM>-snapshot.md
```

Design choices:

- **Collect wide, decide later.** The API only shows live ads, so collection is the one step that can't be redone. Every page and every ad's full details are stored; all filtering happens afterwards and can be rerun over history.
- **No LLMs, no ML, yet.** Every number traces back to a regex in a versioned rules file, with fixtures in `tests/`. That keeps the numbers explainable while the rules are being validated against hand labels.
- **Standard library only.** Python 3.9+, nothing to install for collection; the optional review sheet uses `openpyxl`.

Method, counting definitions and known false positives: [reed/docs/method.md](reed/docs/method.md).

## Run it

```bash
cp .env.example .env; cd reed                             # add a Reed Jobseeker API key
python3 collector/collect.py fetch                    # all pages + details -> private/data/raw/
python3 collector/collect.py details                  # resume details if a run was interrupted
PYTHONPATH=src python3 -m radar.market_shape          # -> findings/<YYYY-MM>-snapshot.md
python3 -m unittest discover -s tests                 # rule fixtures
```

Daily runs: `reed/collector/daily.sh` (fetch, then refresh the review sheet). To run it in Docker on a NAS or server, start from [reed/collector/Dockerfile.example](reed/collector/Dockerfile.example).

## Roadmap

1. **Now:** snapshot collector, rules v1, market-shape snapshots.
2. **Hand labels and evaluation:** 150 labelled ads, precision and recall per segment and tool, with a gate before any figure is treated as reliable.
3. **Weekly pipeline:** Databricks (bronze/silver Delta) + dbt gold marts + a dashboard, with trends over time.
4. **Pay and flexibility:** day rates by tool and segment, IR35 mix and working patterns, extracted retrospectively over the full history.

## Data and terms

Job ads come from the [Reed Jobseeker API](https://www.reed.co.uk/developers/jobseeker). Raw responses are never committed, and published outputs are aggregates only. Details: [reed/docs/data-handling.md](reed/docs/data-handling.md).
