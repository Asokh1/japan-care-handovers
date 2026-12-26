# Japan Care Sector Takeover Engine

![Python](https://img.shields.io/badge/Python-3.12+-blue)
![DuckDB](https://img.shields.io/badge/DuckDB-SQL_Engine-FFF000)
![LightGBM](https://img.shields.io/badge/LightGBM-Benchmark-9ACD32)
![NumPy](https://img.shields.io/badge/NumPy-Logistic_Model-013243)

Rebuilds the ownership history of every licensed care site in Japan from government open data, detects when a site passes from one operator to another, and ranks small operators by how likely they are to hand over a site in the next 12 months. Covers 2.7 million site records, 71,000 operators and 189,000 sites, and runs locally on DuckDB.

## Why this market

Elderly care in Japan is a textbook buy-and-build market: small operators, steady insurance-funded demand, and very little concentration. The numbers below are computed from the June 2026 list.

| | |
|---|---:|
| Operators | 71,009 |
| Registered sites | 188,904 |
| Operators with a single site | 56% |
| Operators with 5 to 49 sites | 8,056 |
| Share of sites held by the ten largest | 3.4% |
| HHI, by registered sites | 2.7 |

Concentration is the usual Herfindahl index over each operator's share of sites, on the 10,000-point scale:

$$HHI = \sum_i \left(100 \cdot \frac{n_i}{N}\right)^2$$

At 2.7 the market is about as fragmented as a market gets. In December 2020 it was 2.4, and the top ten held 3.0%, so consolidation has started but barely.

Deal flow is where it gets interesting for a consolidator. Since 2021 there have been 2,331 takeovers of individual sites by 1,473 buyers, and buyers repeat: the 26% who took more than one site account for 52% of all sites taken. The average transaction is 1.3 sites, so most of this activity is small enough to go unreported.

Turnover also differs a lot by service. Annualised share of sites changing operator:

| Service | Rate |
|---|---:|
| Community day care | 0.42% |
| Dementia group homes | 0.37% |
| Paid nursing homes | 0.35% |
| Day care | 0.31% |
| Home nursing | 0.25% |
| Home-visit care | 0.20% |
| Care planning offices | 0.16% |

## Stack

- **Data:** twelve half-yearly care lists from the health ministry (December 2020 to June 2026), the National Tax Agency's register of 5.9 million corporate bodies, and about 41,000 annual reports from EDINET.
- **Storage and joins:** DuckDB. The lists, the register and every feature live in one local file, and features are built in SQL.
- **Models:** ridge-penalised logistic regression written in NumPy, with LightGBM as the non-linear benchmark.

## Building the ownership history

The lists say who runs a site on a given day. They don't say when that changes, and the raw text is messy enough that a naive join gives wrong answers.

- **Entity resolution:** names aren't identities here. 31 separate companies are called 株式会社絆. Each operator resolves to its 13-digit corporate number, using the row's own number first, then the number the same site reports at another date, then a name that only one company uses, and otherwise the name within its prefecture.
- **Following a site:** a takeover often comes with a new licence number, so a site that disappears is matched to a new one by phone number, or by address plus name similarity, within a year.
- **What counts as a takeover:** renames, legal-form changes, old and new kanji, kana and Roman spellings of the same name, mergers and shared registered addresses are all filtered out.
- **Corporate groups:** annual reports list each filer's subsidiaries. Moves between a parent and its subsidiary, or between two subsidiaries of the same parent, are tagged as internal, along with public bodies and changes of contractor at city-owned sites.

## Handover model

The target is whether an operator with at most 10 sites hands at least one of them to an unrelated operator within 12 months. The population is private companies (株式会社, 有限会社 and 合同会社). Handovers are rare, roughly 1 in 200 to 1 in 280 a year, so the model is judged on ranking rather than accuracy.

- **Features:** size and service mix, capacity, sites gained and lost in the last half-year, how early the site licences were issued, legal form, local density of sites and operators, recent closures nearby, and how many active buyers operate in the same municipality.
- **Transform:** counts are heavily skewed, so each feature is compressed and then standardised:

  $$z_j = \frac{g(x_j) - \mu_j}{\sigma_j}, \qquad g(x) = \mathrm{sign}(x)\,\ln(1 + |x|)$$

- **Fit:** logistic regression with an L2 penalty, solved by Newton's method with step halving so a full step can't overshoot when positives are this scarce:

  $$\min_\beta \; \sum_i \left[\ln(1 + e^{z_i^\top \beta}) - y_i z_i^\top \beta\right] + \frac{\lambda}{2}\lVert\beta\rVert^2$$

- **Point in time:** features for a date use only lists published by that date, and each model trains only on dates whose 12-month outcome had already closed.
- **Metric:** lift at the top 5%, the handover rate among the highest-ranked 5% over the rate for everyone, with bootstrap intervals over handovers:

  $$Lift_k = \frac{P(\text{handover} \mid \text{top } k)}{P(\text{handover})}$$

## Results

| Test | Operators | Handovers | Model | Baseline |
|---|---:|---:|---:|---:|
| Up to 10 sites, June 2022 | 47,008 | 190 | 2.95 | 2.00 |
| Up to 10 sites, June 2023 | 47,750 | 241 | 2.99 | 1.74 |
| Up to 10 sites, June 2024 | 48,101 | 218 | 3.58 | 1.83 |
| **Up to 10 sites, June 2025 (held out)** | 48,675 | 176 | **2.50** | 2.16 |
| Single-site operators, June 2025 | 30,946 | 90 | 4.00 | 3.8 |

Lift at the top 5%. The baseline is the number of sites for the first four rows and the past handover rate of the operator's services for the last one. June 2022 to June 2024 were used while building the model, so June 2025 is the row to quote: 2.50, with a 95% interval of 1.59 to 3.52. Single-site operators are the more useful segment commercially, because when they hand over their site the whole business usually goes with it.

### What the lift is worth

For someone sourcing acquisitions, a ranking is a way to spend fewer calls per deal. With base rate $p$ and lift $L$, the expected number of approaches per handover is $1/(pL)$. For single-site operators in the June 2025 test that takes it from about 340 to 86. If a completed add-on is worth $V$ to the buyer and the chance of winning a site that does change hands is $q$, the most an approach can cost before the screen loses money is:

$$c^* = p \cdot L \cdot q \cdot V$$

A handover isn't the same as a company being for sale, so this is a screen for where to look first.

## Forward test

`care-rank` scores every single-site operator on the June 2026 list and refuses to overwrite its own output. That ranking, 31,618 operators, was fixed in December 2026 before the next list was published. Its SHA-256 and the grading rules are in [`docs/one_site_protocol.md`](docs/one_site_protocol.md). It gets graded against the December 2026 and June 2027 lists.

## How it fits together

1. Load the corporate register.
2. Download the care lists and resolve every operator to a corporate number.
3. Compare consecutive lists to find sites that changed operator, and classify each change.
4. Read subsidiaries out of annual reports to separate internal moves from real takeovers.
5. Build point-in-time features and fit the handover model.
6. Rank operators, and write the takeover and buyer tables.

## Setup

**1. Clone the repo**
```bash
git clone https://github.com/Asokh1/japan-care-handovers.git
cd japan-care-handovers
```

**2. Set up a virtual environment**
```bash
python -m venv .venv
```
Windows:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
```
macOS/Linux:
```bash
source .venv/bin/activate
```

**3. Install dependencies**
```bash
pip install -e ".[dev]"
```

**4. Add the company register**

Download the full Unicode CSV from the [National Tax Agency](https://www.houjin-bangou.nta.go.jp/download/zenken/) and put the zip in `data/raw/nta/YYYY-MM-DD/`.

**5. Add your API key**

Only needed for the takeover tables. Create a `.env` file in the repo root with a free EDINET key:
```env
EDINET_API_KEY=your_api_key_here
```

On Windows, run `$env:PYTHONUTF8 = 1` first so Japanese text prints correctly.

## Usage

### Load and link the data
```bash
python -m jpsucc load
python -m jpsucc care
```
Loads the register, downloads the care lists and builds the ownership history. The lists come to about 1 GB.

### Train and evaluate
```bash
python -m jpsucc care-model
```
Walks forward through the development years and prints lift with 95% intervals:

```
| Test year | Companies | Handovers | logistic regression | LightGBM | number of sites |
|---|---:|---:|---:|---:|---:|
| June 2022 | 47,008 | 190 | 2.95 | 2.74 | 2.00 |
| June 2023 | 47,750 | 241 | 2.99 | 1.99 | 1.74 |
| June 2024 | 48,101 | 218 | 3.58 | 2.94 | 1.83 |
| All | | 649 | 3.17 (2.62 to 3.73) | 2.53 (2.03 to 3.05) | 1.85 (1.42 to 2.31) |
```

### Rank operators
```bash
python -m jpsucc care-rank 2026-06-30
```
Writes a ranked list of single-site operators to `data/predictions/`.

### Takeover and buyer tables
```bash
python -m jpsucc deals
python -m jpsucc care-buyers
```
`deals` reads the annual reports, which takes several hours the first time because EDINET is rate limited. It caches every report, so it can be stopped and restarted. `care-buyers` then writes `takeovers.csv` and `buyers.csv` to `data/buyers/`.

### Tests
```bash
pytest
```

## Notes on the data

Share sales don't change the name on a care licence, so they don't appear here; the history covers transfers of sites. Dates are as fine as the lists, which come out every six months. Internal moves can only be identified for groups that file annual reports, so some transfers inside private groups will still be counted. The checks behind the takeover tables are in [`docs/takeover_tables.md`](docs/takeover_tables.md).

Sources are the 介護サービス情報公表システム open data (Ministry of Health, Labour and Welfare, CC BY 4.0), 国税庁法人番号公表サイト (National Tax Agency) and EDINET (Financial Services Agency), processed for this project. Licence terms are in [`docs/data_sources.md`](docs/data_sources.md). The data itself isn't in the repo.
