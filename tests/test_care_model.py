from datetime import date

import duckdb
import numpy as np
import pytest

from jpsucc import care_model

ONE, TWO, THREE, FOUR = (date(2024, 6, 30), date(2024, 12, 31), date(2025, 6, 30), date(2025, 12, 31))


NUMBERS = {"株式会社　青葉": "1", "(株)青葉": "1", "有限会社若草": "2", "社会福祉法人松": "3"}


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute("""CREATE TABLE care_sites (snapshot DATE, service VARCHAR, site_id VARCHAR,
        operator_name VARCHAR, area_code VARCHAR, capacity VARCHAR, days VARCHAR, website VARCHAR,
        corporate_number VARCHAR)""")
    c.execute("""CREATE TABLE care_events (service VARCHAR, site_id VARCHAR, before DATE, after DATE,
        event VARCHAR, matched_by VARCHAR, group_sign VARCHAR, new_site_id VARCHAR)""")
    rows = [(d, "780", "1", "株式会社　青葉", "131016", "10") for d in (ONE, TWO, THREE)]
    rows += [(d, "780", "2", "(株)青葉", "131016", "10") for d in (ONE,)]
    rows += [(d, "110", "3", "有限会社若草", "131016", None) for d in (ONE, TWO, THREE, FOUR)]
    rows += [(d, "110", "4", "社会福祉法人松", "131016", None) for d in (ONE, TWO, THREE, FOUR)]
    c.executemany("INSERT INTO care_sites VALUES (?,?,?,?,?,?,?,NULL,?)",
                  [(*r, "平日,土曜日" if r[0] == ONE else "平日",
                    NUMBERS[r[3]]) for r in rows])
    c.executemany("INSERT INTO care_events VALUES (?,?,?,?,?,?,?,?)", [
        ("780", "1", THREE, FOUR, "handover", "phone", "none", "9"),
        ("110", "3", ONE, TWO, "handover", "phone", "none", "3")])
    return c


def rows(con, day):
    data = care_model.build(con, day)
    return {name: {f: data[f][i].item() for f in (*care_model.FEATURES, "handover", "closed")}
            for i, name in enumerate(data["operator"])}


def test_only_companies_and_only_later_outcomes(con):
    found = rows(con, TWO)
    assert set(found) == {"1", "2"}
    assert found["1"]["handover"] == 1
    # This company's handover had already happened by the snapshot.
    assert found["2"]["handover"] == 0


def test_operators_that_recently_took_over_a_site_count_as_buyers(con):
    # Site 3 changed hands by the second date, so its operator counts as a buyer nearby.
    assert rows(con, TWO)["1"]["buyers_near"] == 1
    assert rows(con, ONE)["1"]["buyers_near"] == 0


def test_a_number_published_later_is_not_used(con):
    con.execute("UPDATE care_sites SET corporate_number = NULL WHERE site_id = '1' AND snapshot <= ?", [TWO])
    con.execute("DELETE FROM care_sites WHERE site_id = '2'")
    assert "株式会社青葉@13" in rows(con, TWO)


def test_features_do_not_change_when_the_future_does(con):
    before = {k: {f: v[f] for f in care_model.FEATURES} for k, v in rows(con, TWO).items()}
    con.execute("DELETE FROM care_sites WHERE snapshot > ?", [TWO])
    con.execute("DELETE FROM care_events WHERE after > ?", [TWO])
    after = {k: {f: v[f] for f in care_model.FEATURES} for k, v in rows(con, TWO).items()}
    assert before == after


def test_fit_copes_with_a_column_that_never_varies():
    rng = np.random.default_rng(0)
    x = rng.uniform(0, 5, (4000, len(care_model.FEATURES)))
    x[:, 0] = 1
    y = (rng.random(4000) < 0.02 * (x[:, 1] > 4)).astype(float)
    score = care_model.fit_logistic(x, y)(x)
    assert np.isfinite(score).all()
    assert score.mean() == pytest.approx(y.mean(), rel=0.05)
