import zipfile

import duckdb
import pytest

from jpsucc import corpnum, ingest

A, B, CLOSED = "1000000000001", "1000000000002", "1000000000003"


def nta_row(number, kind="301", close_date="", name="株式会社テスト"):
    row = dict.fromkeys(ingest.NTA_COLUMNS, "")
    row |= {"corporate_number": number, "process": "01", "name": name,
            "kind": kind, "close_date": close_date, "latest": "1"}
    return ",".join(f'"{v}"' for v in row.values())


def write_zip(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("data.csv", text.encode("utf-8"))


@pytest.fixture
def con():
    with duckdb.connect() as c:
        yield c


@pytest.fixture
def nta(tmp_path):
    folder = tmp_path / "nta" / "2026-12-25"
    rows = [nta_row(A, name='株式会社""引用"",カンマ'), nta_row(B),
            nta_row(CLOSED, close_date="2024-01-01"), nta_row("1000000000004", kind="101")]
    write_zip(folder / "all.zip", "\n".join(rows) + "\n")
    return folder


def test_corporate_number_check_digit():
    assert corpnum.is_valid("7000012050002")  # National Tax Agency
    assert not corpnum.is_valid("8000012050002")
    assert not corpnum.is_valid("700001205000")
    assert not corpnum.is_valid("７０００012050002")


def test_nta_columns_line_up(con, nta):
    assert len(ingest.NTA_COLUMNS) == 30
    assert ingest.load_nta(con, nta) == 4
    row = con.execute(
        "SELECT name, kind, close_date, latest FROM nta WHERE corporate_number = ?", [A]
    ).fetchone()
    assert row == ('株式会社"引用",カンマ', "301", None, "1")


def test_nta_rejects_duplicate_companies(con, nta):
    write_zip(nta / "again.zip", nta_row(A) + "\n")
    with pytest.raises(ValueError, match="corporate numbers"):
        ingest.load_nta(con, nta)


def test_nta_malformed_row_is_an_error(con, nta):
    write_zip(nta / "bad.zip", nta_row("1000000000005") + '\n"only","three","fields"\n')
    with pytest.raises(duckdb.Error):
        ingest.load_nta(con, nta)


def test_companies_leave_out_public_bodies(con, nta):
    ingest.load_nta(con, nta)
    ingest.create_companies(con)
    found = con.execute("SELECT corporate_number, close_date::VARCHAR FROM companies ORDER BY 1")
    assert found.fetchall() == [(A, None), (B, None), (CLOSED, "2024-01-01")]


def test_newest_snapshot_folder_is_used(tmp_path):
    for day in ("2026-11-30", "2026-12-25", "notes"):
        write_zip(tmp_path / day / "all.zip", "x")
    assert ingest.latest_snapshot(tmp_path, "*.zip").name == "2026-12-25"
