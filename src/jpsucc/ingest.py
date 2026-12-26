# Malformed rows raise an error; nothing is silently skipped.

import shutil
import tempfile
import zipfile
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import duckdb

# The NTA CSV has no header. Order: resource definition v4.0, items 7 to 36.
NTA_COLUMNS = """
sequence_number corporate_number process correct update_date change_date name
name_image_id kind prefecture_name city_name street_number address_image_id
prefecture_code city_code post_code address_outside address_outside_image_id
close_date close_cause successor_corporate_number change_cause assignment_date
latest en_name en_prefecture_name en_city_name en_address_outside furigana hihyoji
""".split()

def latest_snapshot(root: Path, pattern: str) -> Path | None:
    found = []
    for path in root.glob("*"):
        try:
            taken = date.fromisoformat(path.name)
        except ValueError:
            continue
        if any(path.glob(pattern)):
            found.append((taken, path))
    return max(found)[1] if found else None


@contextmanager
def _extracted_csvs(zips: list[Path]):
    with tempfile.TemporaryDirectory() as tmp:
        out = []
        for zip_path in zips:
            with zipfile.ZipFile(zip_path) as archive:
                for member in archive.infolist():
                    if member.filename.lower().endswith(".csv"):
                        # Our own file names, so an archive cannot choose a path.
                        target = Path(tmp) / f"{len(out)}.csv"
                        with archive.open(member) as src, target.open("wb") as dst:
                            shutil.copyfileobj(src, dst)
                        out.append(str(target))
        if not out:
            raise FileNotFoundError(f"No CSV found in {[str(z) for z in zips]}")
        yield out


def load_nta(con: duckdb.DuckDBPyConnection, snapshot: Path) -> int:
    zips = sorted(snapshot.glob("*.zip"))
    with _extracted_csvs(zips) as files:
        con.execute(
            """
            CREATE OR REPLACE TABLE nta AS
            SELECT *, CAST(? AS DATE) AS snapshot_date
            FROM read_csv(?, header = false, all_varchar = true, delim = ',',
                          quote = '"', escape = '"', names = ?)
            """,
            [snapshot.name, files, NTA_COLUMNS],
        )
    rows, distinct = con.execute(
        "SELECT count(*), count(DISTINCT corporate_number) FROM nta"
    ).fetchone()
    if rows != distinct:
        raise ValueError(
            f"NTA: {rows} rows but {distinct} corporate numbers. Use one full file "
            "(全件), not daily change files or overlapping prefecture files."
        )
    return rows


def create_companies(con: duckdb.DuckDBPyConnection) -> None:
    # Kinds: 301 株式会社, 302 有限会社, 303 合名会社, 304 合資会社, 305 合同会社.
    con.execute("""
        CREATE OR REPLACE VIEW companies AS
        SELECT corporate_number, name, prefecture_name, city_name, kind,
               assignment_date::DATE AS numbered_on, close_date::DATE AS close_date
        FROM nta WHERE kind BETWEEN '301' AND '305'""")
