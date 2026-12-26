import argparse
import csv
import re
from pathlib import Path


def parse_columns(value):
    columns = []
    for item in re.split(r"[,\s]+", value.strip()):
        if item:
            try:
                column = int(item)
            except ValueError:
                raise argparse.ArgumentTypeError(
                    f"Invalid column number: {item}"
                )
            if column < 1:
                raise argparse.ArgumentTypeError(
                    f"Column numbers must be 1 or greater: {item}"
                )
            columns.append(column - 1)
    if not columns:
        raise argparse.ArgumentTypeError("At least one column number is required")
    return columns


def prompt(text):
    value = input(text).strip()
    if not value:
        raise ValueError("A value is required")
    return value


def safe_name(value):
    value = value.strip() or "BLANK"
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value)
    value = value.rstrip(". ")
    value = value[:96].rstrip(". ")
    return value or "BLANK"


def main():
    parser = argparse.ArgumentParser(
        description="Split a comma-delimited CSV file using one or more columns."
    )
    parser.add_argument("input_file", nargs="?")
    parser.add_argument("output_directory", nargs="?")
    parser.add_argument(
        "columns",
        nargs="?",
        help="One or more 1-based column numbers, separated by commas",
    )
    args = parser.parse_args()

    try:
        input_file = args.input_file or prompt("Input CSV file: ")
        output_directory = args.output_directory or prompt(
            "Output directory: "
        )
        columns_text = args.columns or prompt(
            "Column number(s), separated by commas: "
        )
        columns = parse_columns(columns_text)
    except (ValueError, argparse.ArgumentTypeError) as error:
        parser.error(str(error))

    input_path = Path(input_file)
    if not input_path.is_file():
        parser.error(f"Input file does not exist: {input_path}")

    output_path = Path(output_directory)
    output_path.mkdir(parents=True, exist_ok=True)

    with input_path.open("r", newline="", encoding="utf-8-sig") as source:
        reader = csv.reader(source)
        try:
            header = next(reader)
        except StopIteration:
            parser.error(f"Input file is empty: {input_path}")

        if max(columns) >= len(header):
            parser.error(
                f"Requested column exceeds CSV header columns "
                f"(available: 1-{len(header)})"
            )

        writers = {}
        for row in reader:
            values = [
                row[index].strip() if index < len(row) else ""
                for index in columns
            ]
            key = safe_name("_".join(values) if len(values) > 1 else values[0])

            if key not in writers:
                file = (output_path / f"{key}.csv").open(
                    "w", newline="", encoding="utf-8-sig"
                )
                writer = csv.writer(file)
                writer.writerow(header)
                writers[key] = (file, writer)

            writers[key][1].writerow(row)

    for file, _ in writers.values():
        file.close()

    print(
        f"Split {input_path} into {len(writers)} file(s) "
        f"inside {output_path}"
    )


if __name__ == "__main__":
    main()
