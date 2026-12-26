import csv
import io
import re
import time
import urllib.request
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from itertools import groupby
from pathlib import Path
from urllib.parse import urljoin

import duckdb

from jpsucc.deals import FORMS, clean, name_key
from jpsucc.mergers import _block, _related_names

PAGE = "https://www.mhlw.go.jp/stf/kaigo-kouhyou_opendata.html"
SERVICES = {
    "110": "home-visit care",
    "130": "home nursing",
    "150": "day care",
    "170": "welfare equipment rental",
    "320": "dementia group homes",
    "331": "paid nursing homes",
    "334": "serviced senior housing",
    "730": "small multifunctional care",
    "780": "community day care",
    "120": "home bathing",
    "140": "home rehabilitation",
    "155": "day care for medical needs",
    "160": "outpatient rehabilitation",
    "210": "short stay",
    "220": "short medical stay, health facility",
    "230": "short medical stay, hospital",
    "332": "low-cost homes with care",
    "335": "paid nursing homes, outside care",
    "336": "low-cost homes, outside care",
    "337": "serviced housing, outside care",
    "361": "small paid nursing homes",
    "362": "small low-cost homes",
    "364": "small serviced housing",
    "410": "welfare equipment sales",
    "430": "care planning offices",
    "510": "special nursing homes",
    "520": "health facilities",
    "530": "medical care beds",
    "540": "small special nursing homes",
    "550": "medical care homes",
    "551": "short medical stay, medical care home",
    "710": "night home-visit care",
    "720": "dementia day care",
    "760": "round-the-clock home care",
    "770": "small multifunctional nursing care",
}
MONTH_END = {"6": "30", "12": "31"}
# Phone and address are kept only to follow a site when its number changes.
COLUMNS = {
    "事業所番号": "site_id", "事業所名": "site_name", "法人の名称": "operator_name",
    "法人番号": "corporate_number", "都道府県コード又は市町村コード": "area_code",
    "住所": "address", "電話番号": "phone", "定員": "capacity", "利用可能曜日": "days",
    "URL": "website", "緯度": "latitude", "経度": "longitude",
}


def links(html: str) -> dict[tuple[str, str], str]:
    # File names follow no single pattern, so the date comes from the heading above a link.
    html = html.translate(str.maketrans("０１２３４５６７８９", "0123456789"))
    found, snapshot = {}, None
    for part in re.finditer(
        r"(?P<year>20\d\d)年\s*(?P<month>\d+)月末時点"
        r'|<a[^>]*href="(?P<url>[^"]+\.(?:csv|zip))"[^>]*>(?P<text>.*?)</a>', html, re.S
    ):
        if part["year"]:
            month = part["month"]
            snapshot = f"{part['year']}-{month.zfill(2)}-{MONTH_END[month]}"
            continue
        service = re.match(r"\s*(\d{3})_", re.sub(r"<[^>]+>", "", part["text"]))
        if snapshot and service and service[1] in SERVICES:
            found[snapshot, service[1]] = urljoin(PAGE, part["url"])
    return found


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for wait in (5, 30, None):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except OSError:
            if wait is None:
                raise
            time.sleep(wait)


def _csv(body: bytes) -> bytes:
    if body[:2] != b"PK":
        return body
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        names = [n for n in archive.namelist() if n.lower().endswith(".csv")]
        if len(names) != 1:
            raise ValueError(f"Expected one CSV in the zip, found {names}")
        return archive.read(names[0])


def download(root: Path) -> int:
    def fetch(item) -> bool:
        (snapshot, service), url = item
        path = root / snapshot / f"{service}.csv"
        if path.exists():
            return False
        body = _csv(_get(url))
        header = next(csv.reader(io.StringIO(body.decode("utf-8-sig"))))
        if missing := COLUMNS.keys() - set(header):
            raise ValueError(f"{url}: columns missing: {missing}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        time.sleep(1)
        return True

    wanted = links(_get(PAGE).decode("utf-8"))
    with ThreadPoolExecutor(2) as pool:
        return sum(pool.map(fetch, wanted.items()))


def load(con: duckdb.DuckDBPyConnection, root: Path) -> int:
    columns = ", ".join(f'nullif(trim("{ja}"), \'\') AS {en}' for ja, en in COLUMNS.items())
    con.execute(f"""
        CREATE OR REPLACE TABLE care_sites AS
        SELECT strptime(parse_path(filename, '/')[-2], '%Y-%m-%d')::DATE AS snapshot,
               left(parse_filename(filename), 3) AS service, {columns}
        FROM read_csv('{root.as_posix()}/*/*.csv', all_varchar=true, header=true,
                      union_by_name=true, filename=true, quote='"', escape='"',
                      strict_mode=false)
    """)
    identify_operators(con)
    return con.execute("SELECT count(*) FROM care_sites").fetchone()[0]


LEGAL_FORMS = re.compile("|".join((
    *map(re.escape, FORMS), "合資会社", "合名会社", "社会福祉法人", "社会医療法人", "医療法人社団",
    "医療法人財団", "医療法人", "(?:公益|一般)?(?:社団|財団)法人", "特定非営利活動法人", "NPO法人",
    r"\([^)]{1,2}\)",
)))
# Too common in care to suggest that two operators or two sites are related.
CARE_WORDS = re.compile(
    "デイサービス|センター|訪問|看護|介護|ステーション|グループホーム|ケア|福祉会|福祉|サポート|ライフ|"
    "メディカル|医療|ヘルス|ホーム|リハビリ|サービス|事業所|通所|会$"
)


OLD_KANJI = str.maketrans("澤實濱邊邉齋齊廣國櫻榮惠德眞髙﨑嶋嶌壽圓學會", "沢実浜辺辺斎斉広国桜栄恵徳真高崎島島寿円学会")


def _core(name: str) -> str:
    return LEGAL_FORMS.sub("", name_key(name or "")).translate(OLD_KANJI)


def _distinctive(name: str) -> str:
    return CARE_WORDS.sub("", _core(name))


def _kana(text: str) -> str:
    # Hiragana to katakana, so that ふじもり and フジモリ compare as equal.
    return "".join(chr(ord(c) + 96) if "ぁ" <= c <= "ゖ" else c for c in text)


def _registered_names(con: duckdb.DuckDBPyConnection, wanted: set[str]) -> dict[str, set[tuple]]:
    # Which registered bodies, open or closed, hold each name now: (number, prefecture).
    found = defaultdict(set)
    cursor = con.execute("SELECT name, corporate_number, prefecture_name FROM nta")
    while rows := cursor.fetchmany(100_000):
        for name, number, prefecture in rows:
            if (key := name_key(name or "")) in wanted:
                found[key].add((number, prefecture))
    return found


def _phone(text: str) -> str:
    digits = re.sub(r"\D", "", clean(text or ""))
    return digits if len(digits) >= 10 else ""


def identify_operators(con: duckdb.DuckDBPyConnection, table: str = "care_sites") -> None:
    # Many companies share a name (31 are called 株式会社絆), so a name alone is not an
    # identity. In order: the row's own corporate number; the number the same site gives under
    # the same name at another date; the only number used with that name anywhere; otherwise
    # the name within its prefecture.
    rows = con.execute(f"""SELECT DISTINCT site_id, operator_name, corporate_number, left(area_code, 2)
        FROM {table} WHERE operator_name IS NOT NULL""").fetchall()
    by_site, by_name = defaultdict(Counter), defaultdict(set)
    for site, name, number, _ in rows:
        if number:
            by_site[site, _core(name)][number] += 1
            by_name[name_key(name)].add(number)

    def identity(site, name, number, prefecture):
        if number:
            return number
        if seen := by_site.get((site, _core(name))):
            return max(sorted(seen), key=seen.get)
        holders = by_name.get(name_key(name), ())
        return next(iter(holders)) if len(holders) == 1 else f"{name_key(name)}@{prefecture or ''}"

    found = [(*row, identity(*row)) for row in rows]
    con.execute("""CREATE OR REPLACE TEMP TABLE identities (site_id VARCHAR, operator_name VARCHAR,
        corporate_number VARCHAR, prefecture VARCHAR, operator VARCHAR)""")
    if found:
        columns = [list(column) for column in zip(*found)]
        con.execute("INSERT INTO identities SELECT " + ", ".join(["unnest(?)"] * 5), columns)
    con.execute(f"""CREATE OR REPLACE {"" if table == "care_sites" else "TEMP "}TABLE {table} AS
        SELECT s.*, i.operator FROM {table} s
        LEFT JOIN identities i ON i.site_id = s.site_id AND i.operator_name = s.operator_name
            AND i.corporate_number IS NOT DISTINCT FROM s.corporate_number
            AND i.prefecture IS NOT DISTINCT FROM left(s.area_code, 2)""")


def build_events(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    # One row per site that closed or passed to a different operator between two snapshots.
    days = [d for d, in con.execute("SELECT DISTINCT snapshot FROM care_sites ORDER BY 1").fetchall()]
    index = {day: i for i, day in enumerate(days)}
    rows = con.execute("""
        SELECT service, site_id, snapshot, site_name, operator_name, corporate_number, address, phone
        FROM care_sites WHERE operator_name IS NOT NULL
        ORDER BY service, site_id, snapshot""").fetchall()
    number_of = {(r[1], _core(r[4])): r[5] for r in rows if r[5]}
    holders = _registered_names(con, {name_key(r[4]) for r in rows if not r[5]})
    registered = {n: (_block(f"{p}{c}{s}"), successor, _kana(reading))
                  for n, p, c, s, successor, reading in con.execute("""
        SELECT corporate_number, coalesce(prefecture_name, ''), coalesce(city_name, ''),
               coalesce(street_number, ''), successor_corporate_number, coalesce(furigana, '')
        FROM nta SEMI JOIN care_sites USING (corporate_number)""").fetchall()}

    def operator(row):
        core = _core(row[4])
        number = row[5] or number_of.get((row[1], core))
        if not number:
            same_name = holders.get(name_key(row[4]), set())
            local = [n for n, prefecture in same_name if prefecture and (row[6] or "").startswith(prefecture)]
            number = local[0] if len(local) == 1 else None
        return number, core, row[4]

    def sign(old, new, site_name) -> str | None:
        # None: the same operator under another number, spelling or legal form.
        if old[1] == new[1] or (old[0] and old[0] == new[0]):
            return None
        # A facility name with no number or legal form does not say who runs the site.
        if not old[1] or not new[1]:
            return "operator_unclear"
        if any(not o[0] and not LEGAL_FORMS.search(name_key(o[2])) for o in (old, new)):
            return "operator_unclear"
        # The register shows current names only. If nobody holds the old name any more, the
        # operator was probably renamed.
        if not old[0] and not holders.get(name_key(old[2])):
            return "maybe_renamed"
        a, b = registered.get(old[0]), registered.get(new[0])
        readings = [_kana(r[2]) if r else "" for r in (a, b)]
        if _kana(old[1]) in (_kana(new[1]), readings[1]) or (readings[0] and readings[0] == readings[1]):
            return "related_name"
        if a and a[1] and a[1] == new[0]:
            return "merged_into_new_operator"
        if a and b and a[0] == b[0]:
            return "same_registered_address"
        alike = SequenceMatcher(None, old[1], new[1], autojunk=False).ratio() >= 0.6
        if alike or _related_names(_distinctive(old[2]), _distinctive(new[2])):
            return "related_name"
        # The site already carried the new operator's name, so they were probably one group.
        brand = _distinctive(new[2])
        if len(brand) >= 2 and _kana(brand) in _kana(name_key(site_name or "")):
            return "already_branded"
        return "none"

    last_seen = {(service, site): index[day] for service, site, day in con.execute(
        "SELECT service, site_id, max(snapshot) FROM care_sites GROUP BY 1, 2").fetchall()}
    histories = {key: list(group) for key, group in groupby(rows, key=lambda r: (r[0], r[1]))}
    by_phone, by_address = defaultdict(list), defaultdict(list)
    for (service, _), history in histories.items():
        first = history[0]
        if index[first[2]] > 0:
            if phone := _phone(first[7]):
                by_phone[service, phone].append(first)
            by_address[service, _block(first[6] or "")].append(first)

    def successor(last):
        start = index[last[2]]
        for how, matches in (
            ("phone", by_phone.get((last[0], _phone(last[7])), ())),
            ("address", by_address.get((last[0], _block(last[6] or "")), ())),
        ):
            for new in matches:
                if start < index[new[2]] <= start + 2 and new[1] != last[1]:
                    if how == "address":
                        same = _related_names(_distinctive(last[3]), _distinctive(new[3]))
                        how = "address_and_name" if same else "address_only"
                    return how, new
        return None, None

    output = []
    for (service, site), history in histories.items():
        for before, after in zip(history, history[1:]):
            if (kind := sign(operator(before), operator(after), before[3])) is not None:
                output.append((service, site, before[2], after[2], "handover", "same_site_number",
                               kind, *operator(before)[::2], *operator(after)[::2], site))
        # An operator that comes back was never replaced: the list was wrong for a while.
        operators = [operator(row)[1] for row in history]
        returned = {o for i, o in enumerate(operators) if i and operators[i - 1] != o
                    and o in operators[:i - 1]}
        if returned:
            for i in range(len(output) - 1, -1, -1):
                if output[i][:2] != (service, site):
                    break
                output[i] = (*output[i][:6], "changed_back", *output[i][7:])
        last = history[-1]
        if last_seen[service, site] == len(days) - 1:
            continue
        how, new = successor(last)
        old = operator(last)
        if new is None:
            output.append((service, site, last[2], days[index[last[2]] + 1], "closed", None, None,
                           *old[::2], None, None, None))
        elif (kind := sign(old, operator(new), last[3])) is not None:
            output.append((service, site, last[2], new[2], "handover", how, kind,
                           *old[::2], *operator(new)[::2], new[1]))
    con.execute("""CREATE OR REPLACE TABLE care_events (service VARCHAR, site_id VARCHAR,
        before DATE, after DATE, event VARCHAR, matched_by VARCHAR, group_sign VARCHAR,
        old_number VARCHAR, old_name VARCHAR, new_number VARCHAR, new_name VARCHAR,
        new_site_id VARCHAR)""")
    if output:
        columns = [list(column) for column in zip(*output)]
        con.execute("INSERT INTO care_events SELECT " + ", ".join(["unnest(?)"] * 12), columns)
    return dict(Counter((row[4], row[5], row[6]) for row in output).most_common())
