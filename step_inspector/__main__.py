"""Command-line reports with native STEP diagnostics kept out of stdout."""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import sys
from .core import scan
from .report import html_report, markdown, triage


def cell(value):
    if isinstance(value, list):
        return "|".join(value)
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="STEP file or directory")
    parser.add_argument("--format", choices=("json", "csv", "markdown", "triage", "html"),
                        default="json", help="Full JSON/CSV or compact HTML/Markdown/triage JSON "
                        "without names, hashes or measurements")
    parser.add_argument("--timeout", type=float, metavar="SECONDS",
                        help="Run each file in a separate process with this time limit")
    parser.add_argument("--max-bytes", type=int, metavar="BYTES",
                        help="Skip files larger than this many bytes and report an error")
    args = parser.parse_args()
    if args.timeout is not None and (not math.isfinite(args.timeout) or args.timeout <= 0):
        parser.error("--timeout requires a finite positive number of seconds")
    if args.max_bytes is not None and args.max_bytes <= 0:
        parser.error("--max-bytes requires a positive integer")
    if not args.path.exists():
        parser.error("Input does not exist")
    sys.stdout.flush()
    saved = os.dup(1)
    try:
        os.dup2(2, 1)
        rows = list(scan(args.path, timeout=args.timeout, max_bytes=args.max_bytes))
    finally:
        os.dup2(saved, 1)
        os.close(saved)
    if not rows:
        parser.error("No STEP files found")
    if args.format in ("markdown", "html"):
        render = html_report if args.format == "html" else markdown
        sys.stdout.buffer.write(render(rows).encode("utf-8"))
    elif args.format in {"json", "triage"}:
        data = rows if args.format == "json" else list(triage(rows))
        print(json.dumps(data, indent=2, allow_nan=False))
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
