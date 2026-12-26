# Data sources

Checked 2026-12-25. Re-check terms before publishing or selling anything.

| Source | Terms | Status |
|---|---|---|
| NTA corporate numbers | [PDL1.0](https://www.digital.go.jp/resources/open_data/public_data_license_v1.0): commercial use allowed, attribution required, processed data must say so | [Read](https://www.houjin-bangou.nta.go.jp/riyokiyaku/) |
| EDINET | PDL1.0; scraping restricted, use the API; no heavy request bursts | [Read](https://disclosure2dl.edinet-fsa.go.jp/guide/static/submit/WZEK0030.html) |
| gBizINFO | [Terms of use](https://help.info.gbiz.go.jp/hc/ja/articles/4795140981406): commercial use allowed, attribution required, CC BY 4.0 compatible | Read 2026-12-25 in translation. The separate [API and download terms](https://help.info.gbiz.go.jp/hc/ja/articles/4999421139102) were read by the project owner, who reports no restriction (2026-12-25); not independently checked |
| TDnet via J-Quants | Price and reuse terms unknown | **NOT READ: confirm before use** |

NTA attribution: 「国税庁法人番号公表サイト（国税庁）（URL）を加工して作成」

gBizINFO attribution: 「Gビズインフォ」（経済産業省）（URL）を加工して作成

The gBizINFO terms also forbid uses that harm the companies listed or third parties. So
never publish a list of companies "likely to be sold", and never present our scores as
government data.

## Personal data

Representative and major-shareholder columns are dropped on load. The raw zips
still contain them, so keep `data/` private. Business data naming an individual
can still be personal information under APPI; get legal advice before selling.

## Known limits

- Deals come from buyers' annual reports, so buyers are mostly listed companies and
  immaterial deals may be missing or unnamed. This is not a sample of all SME sales.
- Targets are matched on their **current** registered name. A company renamed after
  its sale is missed, or could match an unrelated namesake. Only `name_and_city`
  matches should be used as labels until `name_only` accuracy has been measured.
- Being acquired by a company is not proof of a succession sale: sellers include
  other companies and funds.
- NTA close cause `11` (merger) with a successor number is not a clean sale label:
  it can include group reorganisations, and share sales do not appear at all.
- NTA daily change files go back 40 days. The gBizINFO download is current values only.
- gBizINFO basic file of 2026-12-23: 5,869,182 organisations, but employee count is
  filled for 2.7%, founding date 1.2% and capital 0.1%. 102,102 active companies report
  5 to 300 employees. Those are the firms in government workplace data, not a random
  sample of SMEs, so results on them do not generalise to all SMEs.
- Only 60.0% of companies in that file have a unique name, hence the city check.
- First EDINET trial (143 annual reports filed 14, 18 and 20 June 2024): 20 deals, 18
  matched, 12 confirmed by city. The rules were tuned on these same reports, so this is
  not an accuracy estimate; that needs a fresh random sample. Only 4 of the 18 matched
  companies have an employee count in gBizINFO's basic file. Some deals are plainly not
  succession sales (business lines, project companies, listed targets).
- gBizINFO office file of 2026-12-25 (values last updated 2026-07-07): 739,631 active
  companies have 5 to 300 insured staff, summed over open sites. Where both exist, this
  agrees closely with employee count (log correlation 0.94, median ratio 0.99).
- **Leakage risk:** insured staff is a July 2026 value. For a company sold earlier it is a
  post-sale value, and it is blank once a company is merged away, so both the number and
  its absence can reveal the outcome. It may describe companies today, but must not be a
  feature for past deals. Choosing the study population by it also introduces bias.

## Care facility lists (health ministry)

[Open data page](https://www.mhlw.go.jp/stf/kaigo-kouhyou_opendata.html), read 2026-12-25.
Half-yearly lists from December 2020 to June 2026, one CSV per service. Licence CC BY 4.0 and
the ministry's terms; credit the 介護サービス情報公表システム and say the data was processed.
Reporting use through the page's form is requested, not required.

Checked on community-based day care (service 780), December 2020 against June 2026:

- 18,951 and 18,023 sites. Capacity is filled for 84% and 88%, phone for 100%. The corporate
  number is filled for 54% in 2020 and 97% in 2026; 99.4% of the numbers are in the NTA register.
- 5,806 of the 2020 site numbers are gone. Of those, 671 have a new site at the same address or
  phone run by a differently named operator. Another 106 sites kept their number but the
  operator's corporate number changed. Some of both are typing errors, changes of legal form or
  moves inside a group, so these counts are upper estimates, not confirmed sales.
- A sale of the operator's shares leaves the operator unchanged and cannot be seen here.

Full set downloaded 2026-12-25: nine services, twelve dates, 108 files, 1,508,482 rows, matching
an independent count. `python -m jpsucc care` repeats it.

**Operator changes.** A handover is a site whose operator changes under the same number, or a
site that ends while a new one starts within a year at the same phone or address under another
operator. Left out: the same name in another spelling, script or legal form, mergers, a shared
registered address, related names, likely renames, unclear operators, operators that change
back, sites already carrying the new operator's name, and matches by address alone.

- 1,974 handovers remain, from 2021 to mid-2026. One operator can account for several.
- Checked on three random samples of 100, by the developer's AI assistant reading the names. The
  first two found about 83 to 89 and about 91 sound, and led to new rules. The third, drawn
  fresh, had about 95: four wrong or probably wrong and one doubtful. That only just meets the
  95 mark. Nobody has checked the cases against outside sources.
- The main remaining error is a takeover some years earlier followed by a merger inside the
  group (for example into ALSOK介護), which shows up here as a new handover.
- 31,783 other site endings are counted as closures. **These have not been checked.**

2026-12-25: the other 26 services were added. 420 files, 2,669,932 rows, matching an independent
count; 2,666 handovers and 54,057 sites leaving the list. In a fresh sample of 100 handovers from
the new services, about 94 to 96 looked right, judged from names only.

## Financial and history sources checked 2026-12-26

- **介護サービス情報公表システム, facility pages.** Prefecture documents say operators must upload
  financial statements from fiscal 2024 (exempt: up to 1 million yen of care income a year), by
  site or, where accounts are not split, by company. The site refuses automated reading (HTTP
  403), so its terms, coverage and format are unread. **Do not collect from it** until the terms
  are read or the ministry agrees. With statements only from fiscal 2024, there is no history to
  train on yet.
- **WAM NET, social welfare corporations.** Statements can be downloaded one corporation at a
  time; only summary tables were found in bulk. Terms: PDL1.0. These bodies have no shares.
- **NTA Web-API.** Returns the change history of a corporate number, which would settle whether an
  operator was renamed. Needs a free application ID, issued in 2 weeks to 1 month.

## Local data checked 2026-12-26 (not downloaded yet)

- **介護保険事業状況報告, monthly provisional report** (health ministry,
  [index](https://www.mhlw.go.jp/topics/0103/tp0329-1.html)). Excel tables for every insurer, mostly
  one municipality each: people 65 and over (h1), people certified as needing care (h2-1), users
  of home services (h3-1) and by service (h3-2-1). Pages go back to 2000. Server dates show
  February's files were posted by mid-May and August's by mid-November, so they were public
  before the June and December snapshots; two tables for February 2020 were reposted that
  October. Terms: PDL1.0, credit the ministry and say the data was processed. Some insurers are
  groups of municipalities.
- **Resident register population by city and age** (interior ministry): yearly. Not needed, as
  the first table above gives older residents by city.
- **Job openings for care workers:** found only by prefecture, with no past series located.

2026-12-26: 44 files of the monthly report above were downloaded to `data/raw/care_insurance`
(February and August, 2020 to 2024, and February 2025). They were tested and are not used.

## Hotels, catalogue check 2026-12-26 (nothing downloaded)

Hotel and ryokan licences (旅館業) are listed by each local government; no official national list
was found. Areas that keep old lists: Neyagawa (monthly since February 2022), Shizuoka city
(monthly new licences since January 2020, yearly full lists), Kumamoto prefecture outside the city
(since 2023, with closures and room numbers), Kitakyushu (yearly since 2019). Meguro ward lists
takeovers (承継) separately, from April 2025. Mie, Fukuoka city, Oita, Otsu, Nagano, Amagasaki and
Shizuoka prefecture showed only the current list. Those five name the operator, and so do most of
the others checked; only Oita's columns include a corporate number. Licences are often CC BY 4.0.
Several lists name private individuals or company representatives, which should not be collected.

## Monthly care-site changes, page check 2026-12-26 (nothing downloaded)

Prefectures and larger cities license care sites and some list new and closed ones between the
half-yearly national lists.

- **Ten prefectures publish them:** Tokyo (care facilities, updated around the 10th; new home
  services also, with past years), Chiba (to November 2026), Saitama (to June 2026), Nagano (new
  and closed by month, to December 2026, back to 2022), Shizuoka (this fiscal year), Gifu,
  Niigata, Fukushima (95 monthly files, back to about 2018), Hiroshima and Yamanashi (yearly
  files, back to about 2014 and 2017). Niigata, Saitama and Kurume cities publish their own.
- **Not found in this search:** Osaka, Kanagawa, Aichi, Hyogo, Fukuoka and Hokkaido. Not proof
  that none exist.
- A prefecture's list leaves out sites licensed by its larger cities, and usually care planning
  offices and community services, which municipalities license. Osaka prefecture licenses only
  eight cities and a town.
- Formats are Excel, and PDF in Chiba and Saitama city. Terms of use have not been read for any.

**Terms read 2026-12-26.** Nagano, Shizuoka, Fukushima, Hiroshima, Gifu, Yamanashi and Chiba say
their site content may not be copied or reused without permission beyond what copyright law
allows. Tokyo's welfare bureau allows personal, non-commercial use only. Saitama's terms were not
read. **These are not collected.** Niigata's list is in its open-data section, whose CC BY 4.0
terms apply only to pages marked for it; the mark was not seen on this page, and only the latest
month is shown. Openly licensed (CC BY 4.0) with 75 dated lists each: Kurume (October 2020 to
December 2026) and Iizuka (March 2019 to March 2026). Kitakyushu and Kagoshima lists end in 2021
and 2023.
