import csv

import duckdb

from jpsucc import takeovers

A, B, C = "2025-06-30", "2025-12-31", "2026-06-30"


def test_tables_count_sites_once_and_keep_same_named_companies_apart(tmp_path):
    con = duckdb.connect()
    con.execute("""CREATE TABLE care_sites (snapshot DATE, service VARCHAR, site_id VARCHAR,
        site_name VARCHAR, area_code VARCHAR, address VARCHAR, operator_name VARCHAR, operator VARCHAR)""")
    con.execute("""CREATE TABLE care_events (service VARCHAR, site_id VARCHAR, new_site_id VARCHAR,
        before DATE, after DATE, event VARCHAR, matched_by VARCHAR, group_sign VARCHAR)""")

    con.execute("CREATE TABLE links (corporate_number VARCHAR, holder VARCHAR, kind VARCHAR, public_on DATE)")

    def site(day, service, number, name, operator):
        con.execute("INSERT INTO care_sites VALUES (?,?,?,'デイ',?,'x',?,?)",
                    [day, service, number, "131016", name, operator])

    def handover(service, old, new, before, after, sign="none"):
        con.execute("INSERT INTO care_events VALUES (?,?,?,?,?,'handover','phone',?)",
                    [service, old, new, before, after, sign])

    for service in ("150", "110"):  # one site with two services
        site(A, service, "1", "株式会社売手", "9")
        site(B, service, "2", "株式会社絆", "1")
        handover(service, "1", "2", A, B)
    site(B, "150", "3", "株式会社別", "8")
    site(C, "150", "4", "株式会社絆", "2")  # another company called 絆
    site(C, "150", "2", "株式会社絆", "1")
    handover("150", "3", "4", B, C)
    handover("150", "3", "4", B, C, sign="related_name")
    # A move to the seller's own subsidiary, and one from a city, are not sales.
    site(A, "150", "5", "株式会社親", "70")
    site(B, "150", "6", "株式会社子", "71")
    handover("150", "5", "6", A, B)
    con.execute("INSERT INTO links VALUES ('71', '70', 'subsidiary', '2025-06-20')")
    con.execute("CREATE TABLE nta (corporate_number VARCHAR, name VARCHAR)")
    con.execute("INSERT INTO nta VALUES ('71', '株式会社子'), ('72', '株式会社兄弟')")
    # The seller has no number on the list, but its name belongs to the same group.
    site(A, "150", "10", "(株)兄弟", "株式会社兄弟@13")
    site(B, "150", "11", "株式会社子", "71")
    handover("150", "10", "11", A, B)
    con.execute("INSERT INTO links VALUES ('72', '70', 'subsidiary', '2026-06-20')")
    site(A, "150", "7", "港区", "1000020131032")
    site(B, "150", "8", "株式会社別", "8")
    handover("150", "7", "8", A, B)
    takeovers.build(con)
    assert con.execute("SELECT buyer_id, sites_taken, sellers, sites_now FROM buyers ORDER BY 1"
                       ).fetchall() == [("1", 1, 1, 1), ("2", 1, 1, 1)]
    assert takeovers.write(con, tmp_path) == {"takeovers": 5, "buyers": 2}
    with open(tmp_path / "takeovers.csv", encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    assert {r["services"] for r in rows} == {"day care", "day care, home-visit care"}
    assert sorted(r["kind"] for r in rows) == ["independent", "independent", "public body", "same group",
                                               "same group"]


def test_kinds_that_are_not_sales():
    kind = lambda seller, buyer, site="デイ桜", address="港区1": takeovers._kind(
        "1", seller, "2", buyer, site, address, False)
    assert kind("株式会社売手", "株式会社買手") == "independent"
    assert kind("海津市", "社会福祉法人豊寿会") == "public body"
    assert kind("木曽広域連合", "社会福祉法人木曽") == "public body"
    assert kind("社会福祉法人甲", "社会福祉法人乙", "枚方市立総合福祉会館") == "public site"
    assert kind("有限会社いわさき", "株式会社ＩＷＡＳＡＫＩ") == "possibly related"
    assert kind("株式会社ウェルオフ", "株式会社エクラシア", address="桜区72エクラシア与野") == "possibly related"
    assert kind("有限会社四日市", "株式会社買手") == "independent"
