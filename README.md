# Capital Markets Data Radar

**Which UK companies do private equity firms buy, and what happens to data and AI hiring around those deals? This project answers that from public records: the UK company register and job ads.**

Businesses backed by private equity, venture capital or real-asset investors run on numbers that lenders, investors and auditors check. I expect their data work to move with deals: a purchase, a second company to integrate, an exit to prepare. I'm building this to test that idea with evidence.

The repo shows the method, the code and the reasoning. **It names no firms or companies it has found**, and the lists behind the results stay private.

## What works today

| Part | What it does | Status |
|---|---|---|
| [`reed/`](reed/) | Collects UK job ads every day and measures who hires for data and AI work, for what, and on what terms | Running daily. [First snapshot](reed/findings/2026-12-snapshot.md): 4,038 ads, 1,132 of them data or AI roles |
| [`ch/`](ch/) | Reads the Companies House register of who controls UK companies | Working: 1.1 million ownership records |
| [`pe/`](pe/) | Builds a profile of each private equity firm: what it owns, what it bought in the past 12 months, and who is hiring. Writes one page per firm and a ranked index | Working, run by hand |
| Weekly update | Reports only what is new | Planned |

**The main question is still open.** I can't yet say whether companies hire for data work after being bought.

## How a purchase is found

UK companies must declare who controls more than 25% of them, and the register keeps past owners with dates. A private equity firm rarely buys a company in its own name. It sets up a chain of new companies, and the lowest one, often called a "Bidco", makes the purchase.

An invented example:

```
Larkmoor Capital LLP            the private equity firm
└─ Oak Topco Limited            created 1 September
   └─ Oak Bidco Limited         created 1 September
      └─ Riverton Software      existed since 2010, joined on 1 October  →  a purchase
         └─ Riverton IP         already belonged to Riverton             →  part of the same deal
```

1. **Find the firm's own entities**, starting from a pattern for its name.
2. **Follow ownership down** to every company below them, with the first day each one came under the firm.
3. **Decide what was bought.** A company that already existed was bought. One created around that date was set up for the deal.
4. **Name the kind of deal:** a new investment, an add-on to a group the firm already owns, or a new Bidco that hasn't bought anything yet.
5. **Check it against the live register:** did someone else give up control within 40 days?

For firms I don't know, the search runs the other way: start from companies that were just bought, follow the owners up, and list the fund-like names at the top. A person decides whether each one is really private equity.

The logic is in [`pe/deals.py`](pe/deals.py), and [`pe/tests/`](pe/tests/) runs it on an invented register.

## What I've measured so far

Totals only, from the register as of 28 December 2026.

| Question | Answer | Based on |
|---|---|---|
| How often does someone else give up control when a purchase is found? | 83% | 371 purchases in 12 months by the firms I follow |
| How long before the purchase is the Bidco created? | 71 days (median) | 46 purchases |
| How soon is the new owner filed? | 8 days (median) | 122 purchases |

The 83% is supporting evidence, not an accuracy score. A sample checked by hand is still to come.

## Decisions, and mistakes that shaped them

- **Collect job ads daily, but not the register.** An ad disappears when it closes, so a missed day is lost. The register keeps its own history, so it can be downloaded when needed.
- **Collect widely, filter later.** Every ad is stored in full. Rules can then change and be rerun over the whole history.
- **Rules before machine learning.** Each result traces back to a rule I can read and test.
- **Don't trust a single field.** One firm appeared to own 470 companies because someone had typed its registration number as zeros. An owner's number now counts only if it mostly appears with that owner's name.
- **Test against deals I can trace by hand.** Following one real group showed a missing purchase. Firms often swap one of their own entities for another on the day a deal completes, and the code lost track of anything bought afterwards. The fix raised the count from 239 to 321, and the case is now a test.
- **Make the privacy rule automatic.** [`tools/check_names.py`](tools/check_names.py) checks every commit and push for real names, notebook results and keys. It takes its names from the private database, and blocks if that list is missing.

## What it can't see

- Stakes of 25% or less, which includes many minority investments.
- The price or terms of a deal.
- Owners above an offshore holding company.
- Firms that appear only as advisers. These have to be found through the companies they own.
- The employer behind an ad placed by a recruitment agency, in most cases.

A match between an advertiser and a registered company is by exact name, so it can be the wrong company. The job-ad rules haven't been checked against hand labels yet; [method.md](reed/docs/method.md) lists their known errors.

## Layout

```
reed/    job ads: collector, rules, tests, method, findings, notebooks
ch/      Companies House: download, owners up and down, tests, notebooks
pe/      firms and their deals, joined to the ads: profiles, tests, notebooks, invented examples
tools/   checks that run before anything is published
```

Each part has a git-ignored `private/` folder for data, plans and real names. [`pe/example/`](pe/example/) shows what the private input files look like.

The scripts use only the Python standard library (3.9 or later). The notebooks run on Databricks from VS Code, and their results are removed before each commit.

## Run it

**Tests, with no keys or data needed:**

```bash
for part in reed ch pe tools; do python3 -m unittest discover -s $part/tests; done
```

**Job ads**, with a free [Reed Jobseeker API](https://www.reed.co.uk/developers/jobseeker) key:

```bash
cp .env.example .env                              # then add the key
cd reed
python3 collector/collect.py fetch                # every page and every ad's details
PYTHONPATH=src python3 -m radar.market_shape      # writes a snapshot to findings/
```

To collect every day, schedule [`reed/collector/daily.sh`](reed/collector/daily.sh), or run it in Docker from [this example](reed/collector/Dockerfile.example). It also refreshes a review spreadsheet, which needs `openpyxl`.

**Firms and deals**, with a free Companies House API key in `.env`:

```bash
python3 ch/register.py owners ch/private/data/psc                             # who controls UK companies
python3 ch/register.py companies ch/private/data/psc/<date> ch/private/data   # names, dates and industries

mkdir -p pe/private/inputs pe/private/rules
cp pe/example/firms.csv pe/example/funds.csv pe/private/inputs/               # replace with real firms
cp pe/example/fund_rules.json pe/private/rules/                               # deliberately simplified

python3 pe/profiles.py build ch/private/data/psc/<date> ch/private/data/all_companies_<date>.jsonl.gz
python3 pe/profiles.py show "Firm name"
```

The build also writes a page for each firm to `pe/private/profiles/funds/`. Its facts are replaced every time; notes added at the bottom are kept. An index groups the firms by fund size, then by what they invest in, and a second list shows their companies and joint ventures.

<details>
<summary><b>Notebooks</b> (Python 3.12, a Databricks workspace and the Databricks CLI)</summary>

```bash
databricks auth login --host https://<your-workspace>.cloud.databricks.com --profile radar
python3.12 -m venv ch/.venv
ch/.venv/bin/pip install -r ch/requirements-notebooks.txt
ch/.venv/bin/python -m ipykernel install --user --name radar-ch --display-name "Radar CH (Databricks)"
git config filter.stripnotebook.clean "python3 tools/strip_notebook.py"       # removes results on commit
git config filter.stripnotebook.smudge cat                                   # leaves notebooks as they are on checkout
git config filter.stripnotebook.required true
```

They read their tables from a Databricks volume. `python3 pe/profiles.py export <folder>` writes the ones for [firms and deals](pe/notebooks/02_firms_and_deals.ipynb).

</details>

## Next

1. Check a sample of purchases by hand.
2. Run the register update weekly and report only what is new.
3. Label 150 job ads by hand to measure how reliable the rules are.
4. Measure the time between a purchase and the company's first data or AI job ad.

## Data and privacy

- Job ads come from the Reed Jobseeker API. Raw ads are never committed ([details](reed/docs/data-handling.md)).
- Ownership records are [published free by Companies House](https://download.companieshouse.gov.uk/en_pscdata.html). Records of individual people are dropped when the register is filtered, and no individual's name is stored from it.
- Only code, invented examples and totals are published here.
