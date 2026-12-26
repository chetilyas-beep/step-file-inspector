"""Command-line reports with native STEP diagnostics kept out of stdout."""
import argparse
import csv
import json
import os
from pathlib import Path
import sys
from .core import scan


def cell(value):
    if isinstance(value, list):
        return "|".join(value)
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="STEP file or directory")
    parser.add_argument("--format", choices=("json", "csv"), default="json")
    args = parser.parse_args()
    if not args.path.exists():
        parser.error("Input does not exist")
    sys.stdout.flush()
    saved = os.dup(1)
    try:
        os.dup2(2, 1)
        rows = list(scan(args.path))
    finally:
        os.dup2(saved, 1)
        os.close(saved)
    if not rows:
        parser.error("No STEP files found")
    if args.format == "json":
        print(json.dumps(rows, indent=2, allow_nan=False))
    else:
        columns = ("file status issues roots transferred valid solids shells faces edges "
                   "x_mm y_mm z_mm area_mm2 volume_mm3 duplicate_of sha256").split()
        writer = csv.DictWriter(sys.stdout, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: cell(v) for k, v in row.items()})
    return int(any(r["status"] != "ok" for r in rows))


if __name__ == "__main__":
    sys.exit(main())
