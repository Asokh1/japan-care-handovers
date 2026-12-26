# One-site companies: protocol

Written 2026-12-26, before any model was trained for this group alone.

- **Question:** which care companies with exactly one site in Japan will hand it over to an
  unrelated operator?
- **Past data is for building only.** June 2025 has been used in a final test, so it can no
  longer prove anything. The proof must come from lists not yet published.
- **Two versions, no more:** the general model as it is, scoring one-site companies; and the same
  model trained on one-site companies only. The one with the lower pooled log loss over test
  dates June 2022 to June 2025 (seven, half overlapping) is chosen. Each date is trained only on
  snapshots whose 12-month outcomes had ended.
- **Simple rules to beat:** capacity, age of the site number, share of local sites lost, and
  number of local operators, each in whichever direction worked on the training dates. The best
  on the training dates is the baseline.

## Results on past dates, 2026-12-26

Seven test dates, June 2022 to June 2025, 679 handovers in 12-month windows that half overlap.

| Version | Log loss | Top 5% | Top 10% |
|---|---:|---:|---:|
| General model (**chosen**) | 2149.6 | 3.51 (2.92 to 4.09) | 2.81 (2.49 to 3.15) |
| Trained on one-site companies only | 2169.6 | 3.36 (2.80 to 3.95) | 2.95 (2.62 to 3.30) |
| Best simple rule on training dates | | 1.12 (0.80 to 1.47) | 0.96 (0.75 to 1.18) |

The chosen version scored 4.00, 2.83, 2.58, 3.48, 3.92, 4.00 and 4.00 at the top 5%. These dates
have been used many times while building, so this is a reason to test, not a claim.

## Locked predictions

All 31,618 one-site companies on the June 2026 list were ranked on 2026-12-26, before the December
2026 list was published, by the general model trained on nine lists, June 2021 to June 2025.
File: `data/predictions/2026-06-30_one_site.csv` (kept private), SHA-256
`35e187c51d47e92bc1e47b7b37d0a078bba631202f94880eb45ac8f96101459f`. Handovers will be found by
care.py as it is now (SHA-256 397773d8f961...); its rules may not change before the test.

## Test 1: the December 2026 list (six months)

Past June-to-December windows had 40, 56, 24 and 36 handovers. Passes only if all hold:

- at least 20 of the ranked companies handed over their site;
- the top tenth of the ranking holds at least 2.0 times its share, and more than chance would give
  (one-sided exact binomial test, 5%), for example 8 of 40;
- it holds more of them than ranking by smallest capacity.

If the model is as good as on past dates, it passes about 9 times in 10. A model at chance passes
about 3 times in 100. A pass supports "better than chance and at least twice as likely", no more.

## Test 2: the June 2027 list (twelve months)

Same ranking. Passes if the top 5% holds at least 3.0 times its share and the lower end of the 95%
bootstrap range is above 1.5. Only this supports a claim of "about three times".

If Test 1 fails, predicting sellers from free data stops.

## Note after an independent review, 2026-12-26

The simple rule used above was too weak. Ranking by the average past handover rate of a company's
types of care scores 2.36 at the top 5% on the seven past dates, against 3.51 for the model (lead
+1.14, 95% range +0.47 to +1.81). In six-month windows, at the top tenth, it scores 2.06 against
3.05. On the latest date the two were close (3.8 and 4.0), and in the latest six-month window the
rule did better (2.9 and 1.9). The pass marks stay as they were. This rule will be reported beside
the result of Test 1, so a pass alone does not show that the model adds much.
