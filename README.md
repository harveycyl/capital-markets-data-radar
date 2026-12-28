# Capital Markets Data Radar

**How data and AI work is changing across capital-intensive businesses: private equity firms, their portfolio companies and joint ventures, real-asset operators, and venture-backed startups. Measured from public UK job ads, with company ownership records now being explored as a second source.**

Capital-intensive businesses run on numbers that investors, lenders and auditors check: occupancy, NAV, covenant headroom, the KPI pack for the next board meeting. Their data work therefore looks different from the generic "data engineer" market, and it moves at the speed of deals: an acquisition, an add-on to integrate, an exit to prepare, a funding round to close.

I built this radar to understand that market from evidence rather than anecdote, and to keep my own skills in step with it. Each run of the job-ad collector answers a few plain questions:

- **Who is asking?** PE firms, PE-backed portfolio companies, joint ventures, early- and growth-stage startups, and everyone else, side by side.
- **What is the work about?** Sectors (fintech, proptech, real assets, private-markets tech…), PE value-creation moments (acquisitions, integration, exits, portfolio and LP reporting), and product-engineering signals (greenfield builds, AI features, evaluation, streaming).
- **What does it take?** The tools *and* the domain knowledge asked for: fund and LP reporting, valuation, due diligence, data quality, governance, retrieval and evaluation for AI.
- **On what terms?** Contract vs permanent, day rates and salaries, IR35 status, and how often ads state them at all.
- **Through whom?** How much of the market runs through agencies, and how concentrated it is.

The full list is in [reed/docs/questions.md](reed/docs/questions.md).

## Two sources

| Folder | Source | What it adds | Status |
|---|---|---|---|
| [`reed/`](reed/) | Job ads from the Reed Jobseeker API | Who is hiring for data and AI work, for what, and on what terms | Collecting daily since December 2026 |
| [`ch/`](ch/) | Ownership records from Companies House, the UK company register | Which companies have recently changed hands, starting with private equity | Exploration only: no findings yet |

The question that joins them: **do companies start hiring for data work after they are acquired, and how long after?** That is a hypothesis to test, not a result.

## Latest findings

Aggregate snapshots live in [`reed/findings/`](reed/findings/). They hold counts, shares and medians only: no ad text, no links, no company names. Every share shows its sample size, and cells with fewer than 10 ads are flagged.

## Layout

Each source keeps everything it needs in its own top-level folder, and neither imports from the other. `pe/` is where the two meet.

```
reed/    source 1, job ads: collector, rules, src, tests, docs, findings, notebooks
ch/      source 2, Companies House: register, owners, events, tests, notebooks
pe/      what joins them: private equity firms, their companies and the ads (being built)
tools/   checks that run before anything is published
.env     API keys for every source (git-ignored)
```

Raw data, plans, named reports and the rules that recognise a fund sit in git-ignored `private/` folders, so they appear in the code's paths but not on GitHub. `pe/example/` shows the shape of a private file with simplified content.

**No real names are published.** [`tools/check_names.py`](tools/check_names.py) runs on every commit and push, and blocks firm names, notebook results, keys and private files. It reads the names from private lists, and blocks if a list is missing.

## How the job-ad radar works

Paths here are relative to `reed/`.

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

### Run it

```bash
cp .env.example .env                                  # then add a Reed Jobseeker API key
cd reed
python3 collector/collect.py fetch                    # all pages + details -> private/data/raw/
python3 collector/collect.py details                  # resume details if a run was interrupted
PYTHONPATH=src python3 -m radar.market_shape          # -> findings/<YYYY-MM>-snapshot.md
python3 -m unittest discover -s tests                 # rule fixtures
```

Daily runs: `reed/collector/daily.sh` (fetch, then refresh the review sheet). To run it in Docker on a NAS or server, start from [reed/collector/Dockerfile.example](reed/collector/Dockerfile.example).

## Companies House exploration

UK companies must declare who controls more than 25% of them. When a private equity firm buys a company, the new owner on record is often a newly created "Bidco" (bid company). The first notebook looks for that pattern: [ch/notebooks/01_explore_bidcos.ipynb](ch/notebooks/01_explore_bidcos.ipynb).

- **A clue, not proof.** Trade buyers and management teams use Bidcos too, so the next step is to check who owns them.
- **Input:** Companies House's free [ownership snapshot](https://download.companieshouse.gov.uk/en_pscdata.html), filtered to owners that are companies or other legal entities. Records of individual people are dropped.
- **Where it runs:** written in VS Code, run on Databricks serverless compute.
- **No results in the repo.** A git filter strips notebook output before each commit.

To set it up (Python 3.12, a Databricks workspace and the Databricks CLI), from the top of the repo:

```bash
databricks auth login --host https://<your-workspace>.cloud.databricks.com --profile radar
python3.12 -m venv ch/.venv
ch/.venv/bin/pip install -r ch/requirements-notebooks.txt
ch/.venv/bin/python -m ipykernel install --user --name radar-ch --display-name "Radar CH (Databricks)"
git config filter.stripnotebook.clean "python3 tools/strip_notebook.py"
git config filter.stripnotebook.required true
```

The scripts need only the Python standard library:

```bash
python3 ch/register.py owners ch/private/data/psc                       # who controls UK companies, corporate owners only
python3 ch/register.py tech ch/private/data/psc/<date> ch/private/data  # live technology companies
python3 ch/owners.py down ch/private/data/psc/<date> <company number>   # everything a company controls
python3 -m unittest discover -s ch/tests
```

The notebooks read these files from a Databricks volume, uploaded with the Databricks CLI.

## Roadmap

**Job ads**

1. **Now:** daily collection, rules v1, market-shape snapshots.
2. **Hand labels and evaluation:** 150 labelled ads, precision and recall per segment and tool, with a gate before any figure is treated as reliable.
3. **Weekly pipeline:** Databricks (bronze/silver Delta) + dbt gold marts + a dashboard, with trends over time.
4. **Pay and flexibility:** day rates by tool and segment, IR35 mix and working patterns, extracted retrospectively over the full history.

**Companies House**

1. **Now:** explore a sample and check by hand how often a Bidco really means private equity.
2. **Recent deals:** extend to the full register, and decide which fields are worth keeping.
3. **Join to job ads:** match acquired companies to employers, and report how many can be matched before drawing any conclusion.

## Data and terms

**Job ads** come from the [Reed Jobseeker API](https://www.reed.co.uk/developers/jobseeker). Raw responses are never committed, and published outputs are aggregates only. Details: [reed/docs/data-handling.md](reed/docs/data-handling.md).

**Ownership records** come from [Companies House](https://download.companieshouse.gov.uk/en_pscdata.html), which publishes them free of charge. The same rules apply: the data stays out of the repo, and anything published will be aggregates only, with no companies or individuals named.
