import csv
import html
import io
import os
import re
import unicodedata
import zipfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import NamedTuple

import duckdb

FORMS = ("株式会社", "有限会社", "合同会社", "合資会社", "合名会社")
SHORT_FORMS = {"(株)": "株式会社", "(有)": "有限会社", "(同)": "合同会社"}
ERAS = {"令和": 2018, "平成": 1988}

LABEL = re.compile(r"被取得企業の(?:概要\s?)?名称(?:\s?(?:及び|および|と|、)\s?(?:その|主な)?\s?事業の?内容)?")
NAME_END = re.compile(
    r"(?:主な)?事業の?内容|被取得企業|企業結合|所在地|住所|取得日|設立|代表者|資本金|他\s?\d+\s?社|。|;"
)
NAME_PREFIX = re.compile(r"^[\s:・\-]*(?:(?:名称|会社名|商号)[\s:]*)?")
ASIDE = re.compile(r"\((?!株\)|有\)|同\))[^()]*\)")
TRAILING_NUMBER = re.compile(r"\s+\(?\d{1,2}\)?\.?$")
NEXT_COMPANY = re.compile(r"(?<=.)(?:株式会社|有限会社|合同会社|\(株\)|\(有\))")
PLACE = re.compile(r"[都道府県市]")
# Existing companies were all numbered from October 2015.
NUMBERING_STARTED = date(2015, 12, 31)
DATE = re.compile(
    r"(?:企業結合日|支配獲得日|取得日)[^0-9令平]{0,20}(令和|平成)?\s?(\d{1,4}|元)\s?年\s?(\d{1,2})\s?月\s?(\d{1,2})\s?日"
)
PERCENT = r"[^0-9]{0,20}?(\d{1,3}(?:\.\d+)?)\s?%"
# Only a business line changed hands, so the named company itself was not sold.
BUSINESS_ONLY = re.compile(r"法的形式.{0,40}?(?:事業譲|事業の譲|吸収分割|会社分割|新設分割)")
# The buyer already controlled the company and only bought out other holders.
ALREADY_OWNED = re.compile(r"非支配株主からの|当社の(?:連結)?子会社\)")
# Later sections of the note, about disposals or group reorganisations.
OTHER_SECTION = re.compile(r"事業分離|分離先企業|共通支配下")
SHARE_AFTER = re.compile(r"取得後の議決権比率" + PERCENT)
SHARE_BOUGHT = re.compile(r"取得した議決権比率" + PERCENT)
FORM_AT = re.compile("|".join(re.escape(form) for form in (*FORMS, *SHORT_FORMS)))


@dataclass(frozen=True)
class Mention:
    target: str
    effective: date | None
    share: float | None
    business_only: bool
    already_owned: bool
    evidence: str


class Company(NamedTuple):
    number: str
    prefecture: str
    city: str
    numbered_on: date | None
    closed_on: date | None


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", html.unescape(text)))


def name_key(name: str) -> str:
    name = unicodedata.normalize("NFKC", name).upper()
    for short, full in SHORT_FORMS.items():
        name = name.replace(short, full)
    name = name.replace("ヶ", "ケ")
    return re.sub(r"[\s・.,'\-‐–—−]", "", name)


def _split_joined(name: str) -> list[str]:
    # Names can run together without a separator: 'A株式会社B株式会社'.
    forms = list(FORM_AT.finditer(name))
    if len(forms) > 1 and forms[0].start() == 0:
        cuts = [form.start() for form in forms] + [len(name)]
    elif len(forms) > 1 and forms[-1].end() == len(name):
        cuts = [0] + [form.end() for form in forms]
    else:
        return [name]
    return [name[a:b].strip() for a, b in zip(cuts, cuts[1:])]


def _share(segment: str) -> float | None:
    # The stake after the deal; None if only an earlier stake is stated.
    if after := SHARE_AFTER.search(segment):
        return float(after.group(1))
    bought = SHARE_BOUGHT.search(segment)
    return float(bought.group(1)) if bought and "直前" not in bought.group() else None


def _names(window: str) -> list[str]:
    window = NAME_END.split(ASIDE.sub("", window), maxsplit=1)[0]
    names = []
    for part in re.split(r"[、,]|\s?及び\s?", window):
        part = TRAILING_NUMBER.sub("", NAME_PREFIX.sub("", part).strip()).strip()
        for name in _split_joined(part):
            if FORM_AT.search(name) and name not in FORMS and len(name) <= 60:
                names.append(name)
    return names


def _date(segment: str) -> date | None:
    found = DATE.search(segment)
    if not found:
        return None
    era, year, month, day = found.groups()
    number = 1 if year == "元" else int(year)
    try:
        return date(number + ERAS.get(era, 0), int(month), int(day))
    except ValueError:
        return None


def extract(note: str) -> list[Mention]:
    text = clean(note)
    labels = list(LABEL.finditer(text))
    mentions = []
    for i, label in enumerate(labels):
        end = labels[i + 1].start() if i + 1 < len(labels) else len(text)
        segment = OTHER_SECTION.split(text[label.end():end], maxsplit=1)[0]
        for name in _names(segment[:300]):
            mentions.append(Mention(
                target=name,
                effective=_date(segment),
                share=_share(segment),
                business_only=bool(BUSINESS_ONLY.search(segment)),
                already_owned=bool(ALREADY_OWNED.search(segment[:600])),
                evidence=text[label.start():min(end, label.start() + 300)],
            ))
    return mentions


def read_report(path: Path) -> tuple[str, str]:
    notes, affiliates = [], []
    with zipfile.ZipFile(path) as archive:
        for member in archive.namelist():
            if not member.lower().endswith(".csv"):
                continue
            text = archive.read(member).decode("utf-16")
            for row in csv.reader(io.StringIO(text), delimiter="\t"):
                if len(row) < 9 or "TextBlock" not in row[0]:
                    continue
                if "BusinessCombination" in row[0] or "企業結合" in row[1]:
                    notes.append(row[8])
                elif "AffiliatedEntities" in row[0] or "関係会社の状況" in row[1]:
                    affiliates.append(row[8])
    return "\n".join(notes), clean("\n".join(affiliates))


def _address_text(affiliates: str, target: str) -> str:
    # The name may also appear in running text, so prefer a mention followed by a place.
    squashed, key = name_key(affiliates), name_key(target)
    first = ""
    for found in re.finditer(re.escape(key), squashed):
        # Stop at the next company, or its address would be read as this one's.
        after = NEXT_COMPANY.split(squashed[found.end():found.end() + 60], maxsplit=1)[0]
        if PLACE.search(after[:20]):
            return after
        first = first or after
    return first


def _same_city(company: Company, address: str) -> bool:
    return bool(company.city) and name_key(company.city) in address


def _same_city_ward_omitted(company: Company, address: str) -> bool:
    # Reports often give 千葉市 for 千葉市中央区. A different ward is not a match.
    city = re.match(r".+市(?=.+区$)", company.city)
    return bool(city and re.search(name_key(city.group()) + r"(?!\D{1,4}区)", address))


def _choose(candidates: list[Company], address: str, day: date | None) -> tuple[str | None, str]:
    if day:
        candidates = [
            c for c in candidates
            if (c.numbered_on is None or c.numbered_on <= max(day, NUMBERING_STARTED))
            and (c.closed_on is None or c.closed_on >= day)
        ]
    if not candidates:
        return None, "not_found"
    for quality, fit in (
        ("name_and_city", _same_city),
        ("name_and_city", _same_city_ward_omitted),
        ("name_and_prefecture", lambda c, text: bool(c.prefecture) and c.prefecture in text),
    ):
        fits = [c for c in candidates if fit(c, address)]
        if len(fits) == 1:
            return fits[0].number, quality
        if fits:
            return None, "ambiguous"
    return (candidates[0].number, "name_only") if len(candidates) == 1 else (None, "ambiguous")


def _read_deals(path: Path) -> tuple[bool, list[tuple[Mention, str]]]:
    notes, affiliates = read_report(path)
    return bool(notes), [(m, _address_text(affiliates, m.target)) for m in extract(notes)]


def _read_all(paths: list[Path]) -> list[tuple[bool, list[tuple[Mention, str]]]]:
    if len(paths) < 500:
        return [_read_deals(path) for path in paths]
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
        return list(pool.map(_read_deals, paths, chunksize=50))


def find_companies(con: duckdb.DuckDBPyConnection, wanted: set[str]) -> dict[str, list[Company]]:
    candidates = defaultdict(list)
    cursor = con.execute(
        "SELECT name, corporate_number, coalesce(prefecture_name, ''), coalesce(city_name, ''), "
        "numbered_on, close_date FROM companies"
    )
    while rows := cursor.fetchmany(100_000):
        for name, *company in rows:
            if (compare := name_key(name or "")) in wanted:
                candidates[compare].append(Company(*company))
    return candidates


def build(con: duckdb.DuckDBPyConnection, reports: list[tuple[dict, Path]]) -> dict[str, int]:
    found: dict[tuple, tuple] = {}
    own_filers = {filing.get("JCN") for filing, _ in reports}
    without_note = 0
    reports = sorted(reports, key=lambda r: r[0]["submitDateTime"])
    contents = _read_all([path for _, path in reports])
    for (filing, _), (has_note, mentions) in zip(reports, contents, strict=True):
        without_note += not has_note
        for m, address in mentions:
            # Later reports repeat last year's deals: keep the first mention.
            key = (filing.get("JCN"), name_key(m.target), m.effective)
            found.setdefault(key, (filing, m, address))

    wanted = {key[1] for key in found}
    candidates = find_companies(con, wanted)

    con.execute("""
        CREATE OR REPLACE TABLE deals (
            target_name VARCHAR, target_number VARCHAR, match_quality VARCHAR,
            target_files_reports BOOLEAN, effective_date DATE, share_acquired DOUBLE,
            business_only BOOLEAN, already_owned BOOLEAN,
            acquirer_name VARCHAR, acquirer_number VARCHAR,
            doc_id VARCHAR, submitted TIMESTAMP, evidence VARCHAR)
    """)
    counts = {"reports": len(reports), "reports_without_note": without_note,
              "deals": len(found), "name_and_city": 0, "name_and_prefecture": 0, "name_only": 0,
              "ambiguous": 0, "not_found": 0}
    output = []
    for (acquirer, compare, _), (filing, m, address) in found.items():
        number, quality = _choose(candidates[compare], address, m.effective)
        counts[quality] += 1
        output.append((
            m.target, number, quality, number in own_filers if number else None,
            m.effective, m.share, m.business_only, m.already_owned, filing.get("filerName"), acquirer,
            filing["docID"], filing["submitDateTime"], m.evidence,
        ))
    if output:
        con.executemany("INSERT INTO deals VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", output)
    return counts
