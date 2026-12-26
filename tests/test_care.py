import io
import zipfile

import duckdb
import pytest

from jpsucc import care

HEADER = ("都道府県コード又は市町村コード,No,事業所名,住所,電話番号,法人番号,法人の名称,事業所番号,定員,利用可能曜日,URL,緯度,経度")


def test_links_take_their_date_from_the_heading_above():
    html = """<h3>2025年６月末時点</h3><a href="/c/001528523.csv">780_地域密着型<span>［7.5MB］</span></a>
        <a href="/c/x.csv">999_対象外</a>
        <h3>2020年12月末時点</h3><a target="_blank" href="/c/a_s.zip">780_地域密着型</a>"""
    assert care.links(html) == {
        ("2025-06-30", "780"): "https://www.mhlw.go.jp/c/001528523.csv",
        ("2020-12-31", "780"): "https://www.mhlw.go.jp/c/a_s.zip",
    }


def test_zipped_and_plain_files_give_the_same_csv():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("a.csv", HEADER)
    assert care._csv(buffer.getvalue()) == care._csv(HEADER.encode())
    with zipfile.ZipFile(buffer, "a") as archive:
        archive.writestr("b.csv", HEADER)
    with pytest.raises(ValueError):
        care._csv(buffer.getvalue())


def test_load_reads_snapshot_and_service_from_the_path(tmp_path):
    folder = tmp_path / "2025-06-30"
    folder.mkdir()
    (folder / "780.csv").write_text(
        f'{HEADER}\n011011,1,青葉,"札幌市1,2",011,,株式会社青葉,0170,10,"平日,祝日",,43.0,141.3\n', encoding="utf-8-sig")
    con = duckdb.connect()
    assert care.load(con, tmp_path) == 1
    row = con.execute(
        "SELECT snapshot::VARCHAR, service, address, corporate_number, site_id FROM care_sites")
    assert row.fetchone() == ("2025-06-30", "780", "札幌市1,2", None, "0170")


def test_events_separate_handovers_closures_and_changes_of_form():
    con = duckdb.connect()
    con.execute("""CREATE TABLE care_sites (snapshot DATE, service VARCHAR, site_id VARCHAR,
        site_name VARCHAR, operator_name VARCHAR, corporate_number VARCHAR, area_code VARCHAR,
        address VARCHAR, phone VARCHAR, capacity VARCHAR)""")
    con.execute("""CREATE TABLE nta (corporate_number VARCHAR, prefecture_name VARCHAR,
        city_name VARCHAR, street_number VARCHAR, successor_corporate_number VARCHAR,
        name VARCHAR, furigana VARCHAR)""")
    con.execute("""INSERT INTO nta VALUES ('19', '東京都', '港区', '9-1', NULL, '株式会社千春会',
        'センシュンカイ')""")

    def site(day, site_id, name, operator, number, address, phone):
        con.execute("INSERT INTO care_sites VALUES (?, '780', ?, ?, ?, ?, '', ?, ?, '10')",
                    [day, site_id, name, operator, number, address, phone])

    one, two = "2025-06-30", "2025-12-31"
    site(one, "1", "デイ桜", "株式会社桜", "11", "東京都港区1-1", "03-1111-1111")
    site(two, "1", "デイ桜", "株式会社楓", "12", "東京都港区1-1", "03-1111-1111")
    site(one, "2", "デイ松", "有限会社松", None, "東京都港区2-1", "03-2222-2222")
    site(two, "2", "デイ松", "株式会社　松", "13", "東京都港区2-1", "03-2222-2222")
    site(one, "3", "デイ竹", "株式会社竹", "14", "東京都港区3-1", "03-3333-3333")
    site(two, "9", "デイ梅", "株式会社梅", "15", "東京都港区3-1", "０３－３３３３－３３３３")
    site(one, "4", "デイ菊", "株式会社菊", "16", "東京都港区4-1", "03-4444-4444")
    # Not handovers: a blank operator for one period, and a modern spelling of the same name.
    site(one, "5", "デイ藤", "株式会社藤澤實業", None, "東京都港区5-1", "03-5555-5555")
    site(two, "5", "デイ藤", "株式会社藤沢実業", "17", "東京都港区5-1", "03-5555-5555")
    site(one, "6", "デイ萩", "株式会社萩", "18", "東京都港区6-1", "03-6666-6666")
    site(two, "6", "デイ萩", None, None, "東京都港区6-1", "03-6666-6666")
    # Related, not handovers: the same reading in another script, and a likely rename.
    site(one, "7", "デイ菫", "株式会社せんしゅんかい", None, "東京都港区7-1", "03-7777-7777")
    site(two, "7", "デイ菫", "株式会社千春会", "19", "東京都港区7-1", "03-7777-7777")
    site(one, "8", "デイ蓮", "株式会社旧名", None, "東京都港区8-1", "03-8888-8888")
    site(two, "8", "デイ蓮", "株式会社新社名", "20", "東京都港区8-1", "03-8888-8888")
    site(one, "a", "エクラ三郷", "株式会社東部", "21", "東京都港区10-1", "03-1010-1010")
    site(two, "a", "エクラ三郷", "株式会社エクラ", "22", "東京都港区10-1", "03-1010-1010")
    care.build_events(con)
    assert con.execute("""SELECT site_id, event, matched_by, new_name FROM care_events
        WHERE coalesce(group_sign, 'none') = 'none' ORDER BY 1""").fetchall() == [
        ("1", "handover", "same_site_number", "株式会社楓"),
        ("3", "handover", "phone", "株式会社梅"),
        ("4", "closed", None, None),
    ]


def test_companies_that_share_a_name_stay_apart():
    con = duckdb.connect()
    con.execute("""CREATE TABLE care_sites (snapshot INT, site_id VARCHAR, operator_name VARCHAR,
        corporate_number VARCHAR, area_code VARCHAR)""")
    con.executemany("INSERT INTO care_sites VALUES (?,?,?,?,?)", [
        (1, "a", "株式会社絆", None, "13101"), (2, "a", "株式会社絆", "1", "13101"),
        (2, "b", "株式会社絆", "2", "27101"), (1, "c", "株式会社絆", None, "27102"),
        (1, "d", "株式会社唯一", None, "13101"), (2, "e", "(株)唯一", "3", "01101")])
    care.identify_operators(con)
    found = con.execute("SELECT snapshot, site_id, operator FROM care_sites ORDER BY 2, 1").fetchall()
    assert found == [(1, "a", "1"), (2, "a", "1"), (2, "b", "2"), (1, "c", "株式会社絆@27"),
                     (1, "d", "3"), (2, "e", "3")]
