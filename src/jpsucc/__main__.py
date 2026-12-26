import argparse
import csv
import sys
from datetime import date, timedelta
from pathlib import Path

import duckdb

from jpsucc import care, care_model, deals, edinet, ingest, links, takeovers

DATA = Path("data")
DATABASE = DATA / "jpsucc.duckdb"


def _load(con: duckdb.DuckDBPyConnection) -> None:
    folder = ingest.latest_snapshot(DATA / "raw" / "nta", "*.zip")
    if folder is None:
        raise FileNotFoundError("No company register in data/raw/nta; see data/README.md")
    print(f"companies registered ({folder.name}): {ingest.load_nta(con, folder):,}")
    ingest.create_companies(con)


def _deals(start: date, end: date) -> None:
    with duckdb.connect(str(DATABASE)) as con:
        ingest.create_companies(con)  # fails now, not after hours of downloading
    client = edinet.Client(edinet.read_key(), DATA / "raw" / "edinet")
    reports = []
    for filing in client.annual_reports(start, end):
        reports.append((filing, client.csv_zip(filing["docID"])))
        if len(reports) % 100 == 0:
            print(f"{len(reports):,} annual reports ready, up to "
                  f"{filing['submitDateTime'][:10]}", flush=True)
    # The database is only locked once the slow part is over.
    with duckdb.connect(str(DATABASE)) as con:
        for part in (deals, links):
            for name, count in part.build(con, reports).items():
                print(f"{name}: {count:,}")
        out = DATA / "deals.csv"
        con.execute(
            f"COPY (SELECT * FROM deals ORDER BY submitted) TO '{out.as_posix()}' (HEADER)"
        )
    print(f"Wrote {out}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="jpsucc")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("load", help="load the company register")
    commands.add_parser("care", help="download care facility lists and find operator changes")
    commands.add_parser("care-model", help="train the handover model and score past years")
    commands.add_parser("care-buyers", help="write the tables of takeovers and buyers")
    ranks = commands.add_parser("care-rank", help="rank one-site companies on a list")
    ranks.add_argument("day", type=date.fromisoformat)
    find = commands.add_parser("deals", help="find past acquisitions in EDINET")
    yesterday = date.today() - timedelta(days=1)
    find.add_argument("--from", dest="start", type=date.fromisoformat,
                      default=date(2017, 4, 1))
    find.add_argument("--to", dest="end", type=date.fromisoformat, default=yesterday)
    args = parser.parse_args()
    if not DATA.is_dir():
        parser.error("no data folder here; run this from the repository root")
    try:
        if args.command == "deals":
            _deals(args.start, args.end)
            return
        if args.command == "care":
            print(f"New files: {care.download(DATA / 'raw' / 'care')}")
        if args.command == "care-rank":
            out = DATA / "predictions" / f"{args.day}_one_site.csv"
            if out.exists():
                sys.exit(f"{out} exists. Predictions are never overwritten.")
            with duckdb.connect(str(DATABASE), read_only=True) as con:
                con.execute("SET enable_progress_bar = false")
                rows, lists = care_model.rank_one_site(con, args.day)
            out.parent.mkdir(exist_ok=True)
            with open(out, "w", newline="", encoding="utf-8") as file:
                csv.writer(file).writerows(
                    [("rank", "operator", "name", "prefecture", "site_id", "site_name", "score", "capacity"),
                     *rows])
            print(f"{len(rows):,} companies ranked, trained on {lists} lists: {out}")
            return
        if args.command == "care-model":
            with duckdb.connect(str(DATABASE), read_only=True) as con:
                con.execute("SET enable_progress_bar = false")
                report = care_model.validate(con)
            (DATA / "care_model.md").write_text(report, encoding="utf-8")
            print(report)
            return
        with duckdb.connect(str(DATABASE)) as con:
            if args.command == "care":
                print(f"Rows: {care.load(con, DATA / 'raw' / 'care'):,}")
                for (event, how, sign), count in care.build_events(con).items():
                    print(f"{count:,} {event} {how or ''} {sign or ''}".rstrip())
            elif args.command == "care-buyers":
                takeovers.build(con)
                for name, count in takeovers.write(con, DATA / "buyers").items():
                    print(f"{name}: {count:,}")
            elif args.command == "load":
                _load(con)
    except KeyboardInterrupt:
        sys.exit("Stopped.")
    except (edinet.EdinetError, FileNotFoundError) as error:
        sys.exit(f"Stopped: {error}\nAnything already downloaded is kept.")


if __name__ == "__main__":
    main()
