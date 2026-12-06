# Market questions

Each question maps to a metric the radar computes. "PE-linked" = PE firm, PE-backed portfolio company or PE joint venture; "VC-linked" = early-stage or growth-stage venture-backed company. See [method.md](method.md) for how ads are classified.

## Private equity side

| ID | Question | Metric |
|---|---|---|
| A1 | How much PE-linked data & AI work is advertised? | Unique PE-linked roles per month, by job type |
| A2 | How flexible is it? | Share of PE-linked contract roles that are outside IR35 and ≤ 4 working days a week |
| A3 | Does the PE context pay differently? | Median PE-linked day rate vs the all-roles median |
| A4 | How often is the work tied to value-creation moments? | Share of PE-linked roles mentioning acquisitions, integration, exits, data rooms, portfolio or LP reporting |
| A5 | Which platforms do PE-linked roles use? | Tool shares (Databricks, Snowflake, Fabric…) in PE-linked roles vs the whole market |
| A6 | How concentrated is the channel? | Share of PE-linked agency ads posted by the top 5 agencies |

## Venture side

| ID | Question | Metric |
|---|---|---|
| B1 | How much data & AI hiring comes from venture-backed companies? | Unique VC-linked roles per month, early vs growth stage |
| B2 | How much of it is part-time or fractional? | Share of VC-linked roles that are part-time, fractional or ≤ 2 days a week |
| B3 | How does startup pay compare? | Median VC-linked day rate vs PE-linked; share mentioning equity / options / EMI |
| B4 | Is "AI over financial data" a real category? | Share of VC-linked roles in fintech / proptech / private-markets tech that also mention AI or LLMs |
| B5 | Which skills set startup roles apart? | Shares naming streaming, ML, LLM / retrieval / evaluation, VC-linked vs PE-linked |
| B6 | How often do startups want a first data stack built? | Share of VC-linked roles with greenfield / founding-hire signals |

## Both sides

| ID | Question | Metric |
|---|---|---|
| K1 | Do PE and VC roles ask for different *knowledge*, not just different tools? | Knowledge-area shares (fund/LP reporting, valuation, due diligence, governance, data quality, AI evaluation…) by family |
| K2 | How much finance and audit literacy is asked for? | Share of PE/VC roles naming fund accounting, reconciliation, audit or regulatory reporting |

Questions A2, A3, B2 and B3 depend on pay and working-pattern fields, which are reported but not yet validated (roadmap step 4).
