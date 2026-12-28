"""Local triage reports. No STEP text, paths or hashes in the summary."""
from collections import Counter
from html import escape

_GUIDANCE = {
    "reader_timeout": "Check the file locally and retry with a longer timeout.",
    "worker_failed": "The reader stopped unexpectedly. Inspect the file in isolation.",
    "worker_unavailable": "Check Python and the resources available to start a worker.",
    "file_too_large": "Check the file size before increasing the byte limit.",
    "stat_failed": "Check that the input still exists and is readable.",
    "nonfinite_bounds": "Check units and coordinate ranges in CAD.",
    "unbounded_or_empty": "Check for empty or unbounded geometry in CAD.",
    "bad_area": "Verify surface geometry before using the area.",
    "bad_volume": "Check the solid and its orientation before using the volume.",
    "null_shape": "Check the export and confirm the file contains geometry.",
    "read_failed": "Request a fresh STEP export and check whether the transfer was cut short.",
    "missing_end_marker": "Check for truncation and re-export the file.",
    "step_syntax_error": "Resolve STEP syntax errors before using the import.",
    "partial_transfer": "Compare all transferred roots with the original model.",
    "no_shapes": "Check whether the export contains transferable geometry.",
    "no_solid": "Request a solid export if a volume is needed.",
    "multiple_solids": "Confirm assembly intent or export the required body separately.",
    "geometry_outside_solids": "Inspect loose surfaces, curves or points in CAD.",
    "open_shell": "Check the shell for gaps and confirm that it should be closed.",
    "invalid_brep": "Validate the body in CAD and correct the failing topology.",
}


def triage(rows):
    """Yield allowlisted facts, with batch-local IDs instead of identifying metadata.

    Keep local filenames and hashes in the original scan. Never pass a path,
    exception message, unrecognized issue text or geometry measurement through.
    """
    ids = {}
    for number, row in enumerate(rows, start=1):
        ref = f"F{number:03d}"
        status = row["status"]
        if status not in ("ok", "review", "error"):
            raise ValueError("Unexpected inspection status")
        issues = list(dict.fromkeys(i if i in _GUIDANCE else "other_issue"
                                    for i in row["issues"]))
        duplicate = ids.get(row.get("duplicate_of"))
        if status == "ok" and issues:
            raise ValueError("An OK result cannot contain unresolved issues")
        if status == "ok":
            action = ("Confirm quantity before counting the same export twice."
                      if duplicate else "Continue with downstream checks.")
        elif status == "error":
            action = next((_GUIDANCE[k] for k in reversed(issues) if k in _GUIDANCE),
                          "Review the local reader diagnostics and request a fresh export.")
        else:
            action = next((_GUIDANCE[k] for k in _GUIDANCE if k in issues),
                          "Inspect the original report and check the model in CAD.")
        ids[row["file"]] = ref
        yield {"id": ref, "status": status, "issues": issues,
               "duplicate_of": duplicate, "action": action}


def markdown(rows):
    """Return a GitHub-friendly summary in scan order, without identifying fields."""
    items = list(triage(rows))
    counts = Counter(r["status"] for r in items)
    duplicates = sum(bool(r["duplicate_of"]) for r in items)
    lines = [
        "# STEP intake report", "",
        f"**{len(items)} files** · {counts['ok']} passed · {counts['review']} "
        f"to review · {counts['error']} failed", "",
        f"**Repeated exports:** {duplicates} (included in the totals above).", "",
        "| ID | Result | Evidence | Suggested next step |",
        "| --- | --- | --- | --- |",
    ]
    for item in items:
        evidence = [f"`{i}`" for i in item["issues"]]
        if item["duplicate_of"]:
            evidence.append("Same bytes as " + item["duplicate_of"])
        status = item["status"].upper()
        lines.append(f"| {item['id']} | **{status}** | "
                     f"{', '.join(evidence) or 'No flags'} | {item['action']} |")
    lines += ["", "IDs follow the local scan order. The summary omits names, file hashes "
              "and measurements. A passing result does not establish machinability "
              "or design intent.", ""]
    return "\n".join(lines)


_STYLE = """
* { box-sizing:border-box }
body { margin:0; color:#152f41; background:#f1f5f7; font:16px/1.5 system-ui,sans-serif }
main { width:min(1060px,94%); margin:4vh auto; padding-bottom:2rem }
header { padding:1.6rem; border-radius:14px; color:white; background:#143144 }
small { color:#87e6ca; font-weight:700; letter-spacing:.14em }
h1 { font-size:clamp(1.6rem,4vw,2.35rem); margin:.3rem 0; line-height:1.25 }
p { margin:.6rem 0 0 }
header p { color:#d5e4ed }
fieldset { padding:0; margin:1.6rem 0 0; border:none; min-width:0 }
legend { font-weight:600; padding:0 0 .4rem }
input { accent-color:#086855 }
label { display:inline-block; padding:.25rem .6rem .25rem .2rem; cursor:pointer }
input:checked + label { color:#086855; font-weight:700 }
input:focus-visible + label { outline:2px solid #086855 }
.table { margin-top:1rem; overflow:auto; border:1px solid #d8e1e6; border-radius:12px }
table { border-collapse:collapse; background:white; width:100%; font-size:.94rem }
th,td { padding:1rem; text-align:left; vertical-align:top; border-bottom:1px solid #e4ebef }
tr:last-child td,tr:last-child th { border-bottom:0 }
thead { background:#e3ebf0 }
tbody th { font-family:monospace; font-size:1rem }
b { color:#04634a; background:#dcf7eb; padding:.2rem .55rem; border-radius:5px }
.review b { color:#894900; background:#fff0cf }
.error b { color:#a0243a; background:#ffeaec }
code { display:block; overflow-wrap:anywhere }
footer { margin-top:1rem; font-size:.9rem; color:#425a69 }
@media screen {
  #flagged:checked ~ .table tr.ok,
  #copies:checked ~ .table tbody tr:not(.copy) { display:none }
}
@media(max-width:680px) {
  thead { position:absolute; clip-path:inset(100%); width:1px; height:1px; overflow:hidden }
  tbody, tr { display:block }
  tr { padding:1rem; border-bottom:1px solid #d8e1e6 }
  tbody th,td { padding:.25rem 0; display:block; border:none }
  tbody th,td:first-of-type { display:inline-block; margin-right:.6rem }
}
@media print {
  body,header { background:white; color:black }
  main { width:100%; margin:0 }
  header { padding:0 }
  small,header p { color:black }
  input,label,legend,.hint { display:none }
  .table { overflow:visible }
  th,td { padding:.5rem }
  tr { break-inside:avoid }
}
"""


def html_report(rows):
    """Return a self-contained, printable UTF-8 HTML summary using triage fields."""
    items = list(triage(rows))
    counts = Counter(item["status"] for item in items)
    copies = sum(bool(item["duplicate_of"]) for item in items)
    flagged = counts["review"] + counts["error"]
    filters = []
    for key, label, count in (("all", "All files", len(items)),
                              ("flagged", "Review or error", flagged),
                              ("copies", "Repeated exports", copies)):
        state = " checked" if key == "all" else (" disabled" if not count else "")
        filters.append(f'<input type="radio" name="filter" id="{key}"{state}>'
                       f'<label for="{key}">{label} ({count})</label>')
    records = []
    for item in items:
        status = item["status"]
        duplicate = item["duplicate_of"]
        css = status + (" copy" if duplicate else "")
        evidence = [f"<code>{escape(k)}</code>" for k in item["issues"]]
        if duplicate:
            evidence.append(f"Same bytes as {duplicate}")
        records.append(
            f'<tr class="{css}"><th scope="row">{item["id"]}</th>'
            f'<td><b>{status.upper()}</b></td><td>{"".join(evidence) or "No flags"}</td>'
            f'<td>{escape(item["action"])}</td></tr>'
        )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>STEP intake report</title><style>{_STYLE}</style></head>
<body><main>
<header><small>STEP FILE INSPECTOR</small>
<h1>STEP intake report</h1>
<p>{len(items)} total · {counts['ok']} passed · {counts['review']} to review · {counts['error']} failed</p>
</header>
<fieldset><legend>Show results</legend>
{" ".join(filters)}
<div class="table"><table aria-label="STEP inspection results">
<thead><tr><th scope="col">ID</th><th scope="col">Result</th>
<th scope="col">Evidence</th><th scope="col">Suggested next step</th></tr></thead>
<tbody>{"".join(records)}</tbody></table></div>
</fieldset>
<footer><p>IDs follow the order in the full local report. Repeated exports count toward the totals.
Check quantity with the sender before discarding a duplicate.</p>
<p>Passing these checks does not establish machinability or design intent.</p>
<p class="hint">Printing includes all rows, regardless of the selected filter.</p></footer>
</main></body></html>
"""
