import os
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import duckdb

from jpsucc import deals

HEADERS = re.compile(
    r"(?P<affiliate>持分法(?:の)?適用(?:の)?(?:非連結子会社及び)?(?:関連会社|会社)|[(〔\[<【]関連会社[)〕\]>】])"
    r"|(?P<subsidiary>[(〔\[<【](?:連結)?子会社[)〕\]>】]|連結子会社(?=[\s)]*(?:会社)?(?:の)?名(?:称)?\s*住所))"
    r"|(?P<other>[(〔\[<【]?(?:その他の関係会社|親会社)[)〕\]>】]?|\(注\)\s*1\s*[.、\s])"
)
PLACES = (
    "北海道|東京都|京都府|大阪府|青森県|岩手県|宮城県|秋田県|山形県|福島県|茨城県|栃木県|群馬県|埼玉県|"
    "千葉県|神奈川県|新潟県|富山県|石川県|福井県|山梨県|長野県|岐阜県|静岡県|愛知県|三重県|滋賀県|兵庫県|"
    "奈良県|和歌山県|鳥取県|島根県|岡山県|広島県|山口県|徳島県|香川県|愛媛県|高知県|福岡県|佐賀県|長崎県|"
    "熊本県|大分県|宮崎県|鹿児島県|沖縄県|札幌市|仙台市|さいたま市|千葉市|横浜市|川崎市|相模原市|新潟市|"
    "静岡市|浜松市|名古屋市|京都市|大阪市|堺市|神戸市|岡山市|広島市|北九州市|福岡市|熊本市"
)
# A name followed at once by a Japanese address.
ENTRY = re.compile(
    r"(?P<name>(?:株式会社|有限会社|合同会社|\([株有]\))[^\d、。,()株有]{1,30}?"
    r"|[^\d、。,()\s]{1,25}?(?:株式会社|有限会社|合同会社|\([株有]\)))"
    r"\s*(?:\(注\)?[\d,、.\s]*\)?)?\s*"
    rf"(?P<place>(?:{PLACES})[^\s\d()]{{0,12}})"
)


def extract(affiliates: str) -> list[tuple[str, str, str]]:
    # Returns (kind, company name, address) for each listed Japanese company.
    marks = list(HEADERS.finditer(affiliates))
    found = []
    for i, mark in enumerate(marks):
        if mark.lastgroup == "other":
            continue
        end = marks[i + 1].start() if i + 1 < len(marks) else len(affiliates)
        for entry in ENTRY.finditer(affiliates, mark.end(), end):
            found.append((mark.lastgroup, entry["name"], deals.name_key(entry["place"])))
    return found


def _possible_names(name: str) -> list[str]:
    # Files drop table borders, so 役員の兼任あり and the next name run together. Offer every
    # ending of a name that closes with its legal form, longest first.
    if name.startswith(("株式会社", "有限会社", "合同会社", "(")):
        return [name]
    core = re.sub(r"(?:株式会社|有限会社|合同会社|\([株有]\))$", "", name)
    return [name[i:] for i in range(max(1, len(core) - 2))]


def _read(path: Path) -> list[tuple[str, str, str]]:
    return extract(deals.read_report(path)[1])


def build(con: duckdb.DuckDBPyConnection, reports: list[tuple[dict, Path]]) -> dict[str, int]:
    paths = [path for _, path in reports]
    if len(paths) < 500:
        contents = [_read(path) for path in paths]
    else:
        with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
            contents = list(pool.map(_read, paths, chunksize=50))
    keys = {name for entries in contents for _, name, _ in entries}
    keys = {name: [deals.name_key(n) for n in _possible_names(name)] for name in keys}
    candidates = deals.find_companies(con, {key for options in keys.values() for key in options})
    rows, listed = set(), 0
    for (filing, _), entries in zip(reports, contents, strict=True):
        day = deals.date.fromisoformat(filing["submitDateTime"][:10])
        for kind, name, place in entries:
            listed += 1
            for key in keys[name]:
                number, quality = deals._choose(candidates.get(key, []), place, None)
                if quality == "name_and_city":
                    if number != filing.get("JCN"):
                        rows.add((number, filing.get("JCN"), kind, day, filing["docID"], name, place))
                    break
    con.execute("""CREATE OR REPLACE TABLE links (corporate_number VARCHAR, holder VARCHAR,
        kind VARCHAR, public_on DATE, doc_id VARCHAR, name VARCHAR, place VARCHAR)""")
    if rows:
        columns = [list(column) for column in zip(*sorted(rows, key=str), strict=True)]
        con.execute("INSERT INTO links SELECT " + ", ".join(["unnest(?)"] * 7), columns)
    return {"companies listed": listed, "links matched": len(rows)}
