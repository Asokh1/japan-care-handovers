# Who has been buying care sites: how far to trust the tables

`python -m jpsucc care-buyers` writes `data/buyers/takeovers.csv` and `buyers.csv` from the
half-yearly care lists. Checked 2026-12-26.

2,466 moves of a site to another operator, 2021 to June 2026:

| Kind | Moves | In the buyer table |
|---|---:|---|
| independent | 2,331 | yes, 1,473 buyers |
| same group (a filer and its subsidiary, or two subsidiaries) | 57 | no |
| public body (a city or joint office on either side) | 45 | no |
| public site (a new manager, not a sale) | 23 | no |
| possibly related (same name in Roman letters, buyer's brand already there) | 10 | no |

**Outside checks** by web search, by the developer's AI assistant:

- Largest deals. Confirmed by company or city documents or trade press: Fureasu to Libercare
  (stock exchange disclosure, completed 1 September 2025, 650 million yen), Niko Sangyo to
  Joetsu Atago Fukushikai (1 July 2025), and one Nihon Amenity Life Kyokai takeover (Suginami
  ward, 1 February 2025). Found to be inside one group and now set aside: Internet Infinity to
  Kankeisha, four ALSOK group companies, and Carerex to StarQ Care (from annual reports).
- Random deals, 12 looked up. None was contradicted. For seven, a care directory or list shows the
  new operator at the same address, or both operators there. These sites copy the same government
  lists, so this is **not independent proof**. For five, nothing was found.

**Limits**

- Private groups that file no annual report cannot be spotted, so some "independent" moves are
  still inside one family of companies.
- Dates are the first list showing the new operator, up to a year after the change.
- Sales of a company's shares do not appear. Prices are not known.
- "Took over" is accurate; "bought" is not certain for any single row.
- Known slip: one facility whose name ends in 町 is counted as a public body.

The rules that find handovers for the January forecast test (`care.py`) are locked and do not use
these exclusions.
