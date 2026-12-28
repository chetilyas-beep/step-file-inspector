# STEP File Inspector

Inspect a folder of STEP files before importing it into CAM, quoting software or a dataset pipeline. Find open shells, extra bodies and repeated exports. Get dimensions in millimetres and see when the reader withheld a volume.

**Runs offline** · Python 3.11–3.12 · Open CASCADE · MIT

| Example from the included demo | Result | Recommended action |
| --- | --- | --- |
| Solid block | Pass | Compare the 6,000 mm³ volume with the drawing |
| Byte-for-byte copy | Pass, duplicate | Confirm quantity before counting twice |
| Isolated face | Review | Request a solid if volume is required |
| Two solids | Review | Confirm assembly intent |
| Broken export | Error | Request a new file and keep scanning |

**[View a real five-file report](examples/REPORT.md)** · [Reproduce the demo](#five-file-demo) · [Python API](#python)

## Quick start

Use Python 3.11 or 3.12 with a compatible cadquery-ocp wheel. Activate a virtual environment and run these commands.

```sh
git clone https://github.com/chetilyas-beep/step-file-inspector.git
cd step-file-inspector
python -m pip install .
python -m step_inspector --help
```

On Windows PowerShell 5, use `step-inspector drawings --format csv | Set-Content -Encoding utf8 report.csv` for a UTF-8 file. Native reader diagnostics go to stderr in the CLI. For untrusted files, use a disposable, isolated environment with resource limits.

## Scan a delivery folder

```sh
step-inspector part.step
step-inspector drawings --timeout 60 --max-bytes 104857600 --format html > review.html
step-inspector drawings --timeout 60 --max-bytes 104857600 --format csv > local.csv
```

Open `review.html` in a browser. Filter by **Review or error** or **Repeated exports**.
Print to include all rows. The page uses inline CSS and needs no scripts, network or server.
Keep the CSV locally to find the matching files. Compare separate scans only when
the inputs are unchanged.

| Option | Behavior |
| --- | --- |
| `--timeout 60` | Start a fresh Python process for each file. Allow 60 seconds including imports and hashing. If the reader stalls, record `reader_timeout` and move on. An abnormal exit or unreadable result gives `worker_failed`. |
| `--max-bytes 104857600` | Skip files larger than 100 MiB before hashing or loading them. They get a `file_too_large` error row. A file exactly at the limit is inspected. |

Both settings are optional. The default runs in process with no limits and is faster
for trusted small files. A native crash can stop that default scan. Process isolation
does not restrict filesystem access or limit memory consumption. A size check only
measures the file on disk. Skipped or interrupted files have no recorded hash or
measurements. A scan containing such an error exits with code 1.

## Five-file demo

Run these commands from the repository root after installing the package. Choose a new directory.
The demo generates a block, an exact copy, an isolated face, a two-body assembly and an intentionally broken file.

```sh
python -m examples.demo_batch sample-batch
step-inspector sample-batch --format markdown > review.md
step-inspector sample-batch --format triage > facts.json
step-inspector sample-batch --timeout 60 --format html > review.html
```

All three scans intentionally exit with code **1** because the batch includes flagged files.
An error from the CAD reader on the last fixture is expected. Open [the sample report](examples/REPORT.md)
to check the results. The test suite regenerates it and compares every row.

The first two exports both pass and refer to identical bytes. A duplicate is a reason to
check quantity with the sender. It is never an instruction to delete a file. The surface
has measurable area but no solid volume. The two-body assembly needs a decision about
which bodies are in scope.

### Choosing what to share

| Format | Contents | Typical use |
| --- | --- | --- |
| `json` or `csv` | Full local measurements, paths relative to the input and file hashes | CAD review and internal batch checks |
| `html` | Filterable, printable report with batch IDs and suggested actions | Offline review meetings |
| `markdown` | Short report, batch IDs, flags and suggested actions | Code review and issue triage |
| `triage` | Compact JSON with the same allowlisted facts | Downstream tools that only need review decisions |

IDs such as `F001` follow scan order and can change when files are added. Keep the full report
locally to map the rows back. The compact outputs omit filenames, hashes and measurements.
Issue patterns and file counts can still be confidential. Review the output before sharing.
Keep diagnostic stderr separate as it may include paths. No format sends data to a service.

## Python

```python
from pathlib import Path
from step_inspector import html_report, inspect_step, scan

part = inspect_step("part.stp")
if part["status"] == "ok":
    print(part["volume_mm3"])
rows = list(scan("drawings", timeout=60, max_bytes=100 * 1024**2))
Path("review.html").write_text(html_report(rows), encoding="utf-8")
for report in rows:
    if report["issues"]:
        print(report["file"], report["issues"])
```

Use `scan("part.step", timeout=60)` to isolate a single file. The lower-level
`inspect_step()` always runs in the calling process. To create multiple formats
with consistent IDs, reuse the same list of rows.

## Reading a report

An ideal 10 × 20 × 30 mm box has 6 faces, 12 edges, area 2,200 mm² and volume 6,000 mm³. The test suite generates this example and checks these values. To reproduce without any customer data, run `python examples/make_box.py` in an empty working folder using the script's full path, then `step-inspector box.step`.

| Status | Interpretation | Next step |
|---|---|---|
| ok | One solid passed this set of checks | Continue to your own downstream validation |
| review | Geometry read, but one or more checks raised a flag | Inspect issues in CAD before using dimensions |
| error | Read, transfer or measurement failed | Check the source and re-export it |

Exit codes are 0 for all ok, 1 for any flagged row and 2 for missing or empty input or argument errors. JSON output is an array. CSV joins issues with a vertical bar and prefixes formula-like strings with an apostrophe. Directory scans recurse through .step and .stp files case-insensitively and skip symlink entries. The first matching SHA-256 is recorded as duplicate_of for later byte-identical files. Re-exporting an identical shape can change its bytes.

* x_mm, y_mm and z_mm are world-axis bounding spans of the transferred shape. They depend on orientation.
* area_mm2 covers transferred surfaces, including those in a multi-body file. It can be partial on review rows. Missing fields are unknown, never zero by default.
* volume_mm3 is withheld for multi-body files, open shells, missing solids, invalid B-reps, loose geometry, incomplete transfers and other detected problems. A multi-solid model can be a legitimate assembly. The tool does not resolve assembly metadata, count purchased parts or infer manufacturing operations.
* A missing end marker in the last 64 KiB is a heuristic. Reader failures are checked separately. The CAD kernel can heal or omit geometry during import. A passing report cannot prove that the design matches the original, is machinable, or meets tolerances.

## Verification

```sh
python -m unittest discover -s tests -v
```

The [batch tests](tests/test_batch.py) compare direct and isolated results on
the same files. They exercise a real timeout, simulate abnormal worker exits,
and check that private fields stay out of the HTML. The geometry cases include
a metre-based STEP export and three drilled spacers. For a spacer with outer
radius 10 mm, bore radius 4 mm and height 12 mm, the expected volume is
1,008π mm³. The test also checks the area of both annular ends and both walls.

## Contributing

Use synthetic, redistributable examples only. Include the Python and cadquery-ocp versions, expected result, actual report and the smallest reproducer possible. Please remove personal paths and proprietary model metadata. Run the tests before opening a pull request. Tests use only generated fixtures and require no network.

The source uses the Open CASCADE bindings distributed by cadquery-ocp. Install dependencies separately under their own licenses.
