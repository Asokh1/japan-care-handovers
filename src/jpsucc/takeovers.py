import csv
import re
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import duckdb

from jpsucc.care import SERVICES, _core, _distinctive, _kana
from jpsucc.deals import clean, name_key
from jpsucc.romaji import romaji

FOUND_BY = {"phone": "new site number, same phone", "same_site_number": "same site number",
            "address_and_name": "new site number, same address and similar name"}


# Cities, prefectures and joint public offices, by the first digits of a corporate number.
PUBLIC_NUMBER = re.compile(r"\d0000[12]0")
PUBLIC_NAME = re.compile(r"[^会社法人]+(?:[都道府県市区町村]|広域連合|事務組合|広域行政組合)$")
# A public site run by a contractor: a change of manager, not a sale.
PUBLIC_SITE = re.compile(r"[都道府県市区町村]立(?!.{1,12}前)|[市区町村]営")


def _same_group(con: duckdb.DuckDBPyConnection) -> list[tuple]:
    # Moves between a company and its own subsidiary, or between two subsidiaries of one filer.
    parents, by_name = defaultdict(list), defaultdict(set)
    for company, holder, seen, name in con.execute("""
            SELECT DISTINCT l.corporate_number, l.holder, l.public_on, n.name
            FROM links l LEFT JOIN nta n USING (corporate_number)
            WHERE l.kind = 'subsidiary'""").fetchall():
        parents[company].append((holder, seen))
        by_name[name_key(name or "")].add(company)

    def linked(operator, name):
        # Older lists often lack the number: use the name if only one linked company has it.
        if "@" in operator and len(found := by_name.get(name_key(name), ())) == 1:
            return next(iter(found))
        return operator

    same = []
    for seller_id, seller, buyer_id, buyer, day in con.execute("""
            SELECT DISTINCT seller_id, seller, buyer_id, buyer, first_seen_with_buyer FROM moved""").fetchall():
        a, b = linked(seller_id, seller), linked(buyer_id, buyer)
        # A subsidiary can first appear in a report filed well after the move.
        direct = any(h == y and seen <= day + timedelta(days=730)
                     for x, y in ((a, b), (b, a)) for h, seen in parents.get(x, ()))
        near = lambda c: {h for h, seen in parents.get(c, ()) if seen <= day + timedelta(days=365)}
        if direct or near(a) & near(b):
            same.append((seller_id, buyer_id, day))
    return same


def _latin(name: str) -> str:
    # いわさき and IWASAKI should compare as equal.
    return re.sub(r"[^a-z0-9]", "", romaji(_kana(_core(name))).lower())


def _kind(seller_id, seller, buyer_id, buyer, site, address, same_group) -> str:
    if same_group:
        return "same group"
    for number, name in ((seller_id, seller), (buyer_id, buyer)):
        if PUBLIC_NUMBER.match(number) or PUBLIC_NAME.fullmatch(clean(name).replace(" ", "")):
            return "public body"
    if PUBLIC_SITE.search(clean(site)):
        return "public site"
    a, b = _latin(seller), _latin(buyer)
    brand = _kana(_distinctive(buyer))
    place = _kana(name_key(f"{site}{address or ''}"))
    if (len(a) >= 4 and a == b) or (len(brand) >= 3 and brand in place):
        return "possibly related"
    return "independent"


def build(con: duckdb.DuckDBPyConnection) -> None:
    # One row per site that passed to another operator. `kind` sets aside the ones that are not
    # sales between independent parties. The label rules in care.py are left alone: they are
    # locked for the forecast test.
    con.execute("CREATE OR REPLACE TEMP TABLE service_names (code VARCHAR, service VARCHAR)")
    con.executemany("INSERT INTO service_names VALUES (?, ?)", list(SERVICES.items()))
    con.execute("""
        CREATE OR REPLACE TEMP TABLE moved AS
        SELECT e.before AS last_seen_with_seller, e.after AS first_seen_with_buyer,
               e.new_site_id AS site_id, min(s.site_name) AS site, min(left(s.area_code, 2)) AS prefecture,
               min(s.address) AS address,
               string_agg(DISTINCT n.service, ', ' ORDER BY n.service) AS services,
               s.operator AS seller_id, min(s.operator_name) AS seller,
               a.operator AS buyer_id, min(a.operator_name) AS buyer, min(e.matched_by) AS found_by
        FROM care_events e
        JOIN care_sites s ON s.site_id = e.site_id AND s.service = e.service AND s.snapshot = e.before
        JOIN care_sites a ON a.site_id = e.new_site_id AND a.service = e.service AND a.snapshot = e.after
        JOIN service_names n ON n.code = e.service
        WHERE e.event = 'handover' AND e.group_sign = 'none' AND e.matched_by <> 'address_only'
          AND s.operator <> a.operator
        GROUP BY e.before, e.after, e.new_site_id, s.operator, a.operator""")
    same = set(_same_group(con))
    moved = con.execute("SELECT * FROM moved ORDER BY ALL")
    names, rows = [c[0] for c in moved.description], moved.fetchall()
    con.execute("CREATE OR REPLACE TABLE takeovers AS SELECT *, '' AS kind FROM moved LIMIT 0")
    for row in rows:
        m = dict(zip(names, row))
        kind = _kind(m["seller_id"], m["seller"], m["buyer_id"], m["buyer"], m["site"], m["address"],
                     (m["seller_id"], m["buyer_id"], m["first_seen_with_buyer"]) in same)
        con.execute(f"INSERT INTO takeovers VALUES ({', '.join('?' * (len(row) + 1))})", [*row, kind])
    con.execute("""
        CREATE OR REPLACE TABLE buyers AS
        WITH latest AS (SELECT max(snapshot) AS day FROM care_sites),
        now AS (SELECT operator, count(DISTINCT site_id) AS sites FROM care_sites, latest
                WHERE snapshot = day GROUP BY 1)
        SELECT buyer_id, max_by(buyer, first_seen_with_buyer) AS buyer,
               count(DISTINCT site_id) AS sites_taken,
               count(DISTINCT site_id) FILTER (WHERE first_seen_with_buyer > day - INTERVAL 1 YEAR)
                   AS taken_last_year,
               count(DISTINCT seller_id) AS sellers,
               string_agg(DISTINCT prefecture, ' ' ORDER BY prefecture) AS prefectures,
               max(first_seen_with_buyer) AS latest_takeover, coalesce(max(sites), 0) AS sites_now
        FROM takeovers JOIN latest ON true LEFT JOIN now ON now.operator = buyer_id
        WHERE kind = 'independent'
        GROUP BY 1""")


def write(con: duckdb.DuckDBPyConnection, folder: Path) -> dict[str, int]:
    folder.mkdir(parents=True, exist_ok=True)
    counts = {}
    for table, order in (("takeovers", "first_seen_with_buyer DESC, buyer, site"),
                         ("buyers", "sites_taken DESC, sellers DESC, buyer")):
        result = con.execute(f"SELECT * FROM {table} ORDER BY {order}")
        names, rows = [c[0] for c in result.description], result.fetchall()
        with open(folder / f"{table}.csv", "w", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file)
            writer.writerow(names)
            place = names.index("found_by") if "found_by" in names else None
            for row in rows:
                row = list(row)
                if place is not None:
                    row[place] = FOUND_BY[row[place]]
                writer.writerow(row)
        counts[table] = len(rows)
    return counts
