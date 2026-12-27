"""Local triage reports. No STEP text, paths or hashes in the summary."""
from collections import Counter

_GUIDANCE = {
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
            action = _GUIDANCE["read_failed"] if "read_failed" in issues else (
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
