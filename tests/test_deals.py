import json
import zipfile
from datetime import date

import duckdb
import pytest

from jpsucc import deals, edinet, ingest

# Invented companies, written in the standard layout of the accounting note.
NOTE = """（企業結合等関係）取得による企業結合
(1) 企業結合の概要 ① 被取得企業の名称及びその事業の内容
被取得企業の名称　　株式会社山田製作所（以下「山田」という。）　事業の内容　　金属加工
② 企業結合を行った主な理由　事業拡大のため ③ 企業結合日　2023年４月３日（みなし取得日 2023年４月１日）
④ 企業結合の法的形式　現金を対価とする株式取得 ⑥ 取得した議決権比率　80.5％
(1) 企業結合の概要 ① 被取得企業の名称及び事業の内容 名称：㈲海山物産 事業の内容：卸売 ② 企業結合日 令和５年10月２日
(1) 企業結合の概要 被取得企業の名称　Example Holdings Inc.　事業の内容 投資
共通支配下の取引等 結合当事企業の名称 株式会社グループ内再編 企業結合日 2023年7月1日"""


def test_extracts_japanese_targets_only_and_skips_group_reorganisations():
    first, second = deals.extract(NOTE)
    assert (first.target, first.effective, first.share) == (
        "株式会社山田製作所", date(2023, 4, 3), 80.5)
    assert (second.target, second.effective, second.share) == (
        "(有)海山物産", date(2023, 10, 2), None)


@pytest.mark.parametrize(("text", "expected"), [
    ("被取得企業の名称 株式会社A Foods、B株式会社 事業の内容 食品", ["株式会社A Foods", "B株式会社"]),
    ("被取得企業の名称 株式会社ABC ２ 企業結合日 2024年1月5日", ["株式会社ABC"]),
    ("被取得企業の名称A株式会社B株式会社事業の内容 卸売", ["A株式会社", "B株式会社"]),
    ("被取得企業の名称 株式会社A 被取得企業の事業の内容 広告", ["株式会社A"]),
    ("被取得企業の概要名称A株式会社設立日1990年4月 事業内容 介護", ["A株式会社"]),
    ("被取得企業の名称および事業の内容 株式会社A 他3社 事業の内容 娯楽", ["株式会社A"]),
    ("被取得企業の名称 該当事項はありません。", []),
])
def test_name_layouts(text, expected):
    assert [m.target for m in deals.extract(text)] == expected


@pytest.mark.parametrize(("text", "share"), [
    ("取得した議決権比率 直前に所有していた議決権比率 14.1% 取得後の議決権比率 100%", 100),
    ("取得した議決権比率 企業結合直前に所有していた議決権比率 5.9%", None),
    ("取得した議決権比率 51.0%", 51),
])
def test_share_is_the_stake_after_the_deal(text, share):
    assert deals.extract("被取得企業の名称 株式会社A " + text)[0].share == share


def test_name_key_ignores_width_and_short_forms():
    assert deals.name_key("㈱ＡＢＣ フーズ") == deals.name_key("株式会社abcフーズ")
    assert deals.name_key("株式会社ABC") != deals.name_key("ABC株式会社")


def report_zip(path, note, affiliates):
    rows = [["要素ID", "項目名"] + [""] * 7,
            ["x:NotesBusinessCombinationsTextBlock", "企業結合等関係"] + [""] * 6 + [note],
            ["x:OverviewOfAffiliatedEntitiesTextBlock", "関係会社の状況"] + [""] * 6 + [affiliates]]
    body = "\n".join("\t".join('"' + c.replace('"', '""') + '"' for c in r) for r in rows)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("XBRL_TO_CSV/r.csv", body.encode("utf-16"))
    return path


def filing(doc, submitted, jcn="9000000000009"):
    return {"docID": doc, "submitDateTime": submitted, "JCN": jcn, "filerName": "買手株式会社"}


def test_build_matches_namesakes_by_city_and_removes_repeats(tmp_path):
    con = duckdb.connect()
    con.execute("CREATE TABLE nta (corporate_number VARCHAR, name VARCHAR, city_name VARCHAR, "
                "kind VARCHAR, close_date VARCHAR, prefecture_name VARCHAR, assignment_date VARCHAR)")
    con.executemany("INSERT INTO nta VALUES (?,?,?,?,NULL,NULL,'2015-10-05')", [
        ("1", "株式会社山田製作所", "大田区", "301"),
        ("2", "株式会社山田製作所", "東大阪市", "301"),
        ("3", "有限会社海山物産", "函館市", "302")])
    ingest.create_companies(con)
    path = report_zip(tmp_path / "a.zip", NOTE, "(連結子会社) ㈱山田製作所 大阪府東大阪市 50 金属加工")
    counts = deals.build(con, [(filing("S2", "2025-06-25 09:00"), path),
                               (filing("S1", "2024-06-25 09:00"), path)])
    assert counts == {"reports": 2, "reports_without_note": 0, "deals": 2,
                      "name_and_city": 1, "name_and_prefecture": 0, "name_only": 1, "ambiguous": 0, "not_found": 0}
    rows = con.execute(
        "SELECT target_number, match_quality, doc_id FROM deals ORDER BY target_number").fetchall()
    assert rows == [("2", "name_and_city", "S1"), ("3", "name_only", "S1")]


def company(number, prefecture, city, numbered="2015-10-05", closed=None):
    parse = date.fromisoformat
    return deals.Company(number, prefecture, city, parse(numbered), closed and parse(closed))


CHIBA, TOKYO = company("1", "千葉県", "千葉市中央区"), company("2", "東京都", "大田区")
DAY = date(2022, 1, 1)


@pytest.mark.parametrize(("companies", "address", "expected"), [
    ([CHIBA, TOKYO], "", (None, "ambiguous")),
    ([CHIBA, TOKYO], "千葉県千葉市50", ("1", "name_and_city")),
    ([CHIBA, TOKYO], "千葉県千葉市緑区50", ("1", "name_and_prefecture")),
    ([CHIBA, TOKYO], "千葉県船橋市50", ("1", "name_and_prefecture")),
    ([CHIBA, company("3", "千葉県", "千葉市緑区")], "千葉県千葉市50", (None, "ambiguous")),
    ([CHIBA, company("3", "千葉県", "千葉市中央区", numbered="2023-01-01")], "千葉市中央区", ("1", "name_and_city")),
    ([company("3", "千葉県", "千葉市中央区", closed="2021-01-01")], "千葉市中央区", (None, "not_found")),
])
def test_choosing_between_namesakes(companies, address, expected):
    assert deals._choose(companies, address, DAY) == expected


def test_address_stops_at_the_next_company():
    text = deals.clean("株式会社A 東京都調布市 40,000 地盤調査 株式会社B 東京都江東区 100,000")
    assert "調布市" in deals._address_text(text, "株式会社A")
    assert "江東区" not in deals._address_text(text, "株式会社A")


def test_address_skips_mentions_in_running_text():
    text = deals.clean("株式会社A&amp;Bの全株式を取得しました。(連結子会社) (株)A&amp;B (注)2 大阪府堺市 10")
    assert deals._address_text(text, "株式会社A&B").startswith("(注)2大阪府堺市")


def reply(status, results=()):
    body = {"metadata": {"status": status}, "results": list(results)}
    return "application/json; charset=utf-8", json.dumps(body).encode()


def client(tmp_path, replies, sleeps=None):
    queue = iter(replies)
    record = sleeps if sleeps is not None else []
    return edinet.Client("SECRET", tmp_path, fetch=lambda url: next(queue), sleep=record.append)


def test_filings_are_filtered_and_cached(tmp_path):
    good = {"docID": "S1", "docTypeCode": "120", "ordinanceCode": "010",
            "csvFlag": "1", "withdrawalStatus": "0"}
    others = [good | {"docTypeCode": "180"}, good | {"ordinanceCode": "030"},
              good | {"csvFlag": "0"}, good | {"withdrawalStatus": "1"}]
    day = date(2024, 6, 25)
    c = client(tmp_path, [reply("200", [good, *others])])  # a second request would fail
    assert list(c.annual_reports(day, day)) == [good]
    assert list(c.annual_reports(day, day)) == [good]


def test_rate_limit_waits_then_retries(tmp_path):
    sleeps = []
    limited = ("application/json", b'{"StatusCode": 429, "message": "Too Many Requests"}')
    c = client(tmp_path, [limited, reply("200")], sleeps)
    assert c.filings(date(2024, 6, 25)) == []
    assert sleeps == [1.0, 60, 1.0]


def test_network_drop_is_retried_and_never_shows_the_key(tmp_path):
    outcomes = [OSError("SECRET"), reply("200")]

    def fetch(url):
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    ok = edinet.Client("SECRET", tmp_path / "a", fetch=fetch, sleep=lambda _: None)
    assert ok.filings(date(2024, 6, 25)) == []

    def down(url):
        raise OSError(url)

    dead = edinet.Client("SECRET", tmp_path / "b", fetch=down, sleep=lambda _: None)
    with pytest.raises(edinet.EdinetError) as error:
        dead.filings(date(2024, 6, 25))
    assert "SECRET" not in str(error.value)


def test_buying_out_minority_holders_is_flagged():
    text = "被取得企業の名称 株式会社A{} 事業の内容 広告 法的形式 現金を対価とする{}"
    assert deals.extract(text.format("(当社の連結子会社)", "株式取得"))[0].already_owned
    assert deals.extract(text.format("", "非支配株主からの株式取得"))[0].already_owned
    assert not deals.extract(text.format("", "株式取得"))[0].already_owned


def test_business_line_sales_are_flagged():
    sale = "被取得企業の名称 株式会社A 事業の内容 広告 企業結合の法的形式 現金を対価とする{}"
    assert deals.extract(sale.format("事業譲受"))[0].business_only
    assert not deals.extract(sale.format("株式取得"))[0].business_only
    later = " 事業分離 分離先企業の名称 株式会社B 法的形式 吸収分割"
    assert not deals.extract(sale.format("株式取得") + later)[0].business_only


def test_errors_are_raised_not_cached_and_hide_the_key(tmp_path):
    c = client(tmp_path, [reply("404"), ("application/pdf", b"x")])
    for _ in range(2):
        with pytest.raises(edinet.EdinetError) as error:
            c.csv_zip("S100ABCD")
        assert "SECRET" not in str(error.value)
    assert not (tmp_path / "docs").exists()


def test_saving_retries_when_windows_blocks_the_file(tmp_path, monkeypatch):
    real, calls = edinet.Path.replace, []

    def blocked_once(self, target):
        calls.append(self)
        if len(calls) == 1:
            raise PermissionError
        return real(self, target)

    monkeypatch.setattr(type(tmp_path), "replace", blocked_once)
    monkeypatch.setattr(edinet.time, "sleep", lambda _: None)
    edinet._write(tmp_path / "a.zip", b"x")
    assert [p.name for p in tmp_path.iterdir()] == ["a.zip"]


def test_key_is_read_from_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv("EDINET_API_KEY", raising=False)
    env = tmp_path / ".env"
    with pytest.raises(edinet.EdinetError):
        edinet.read_key(env)
    env.write_text("GBIZINFO_API_TOKEN=a\nEDINET_API_KEY=abc\n", encoding="utf-8")
    assert edinet.read_key(env) == "abc"
