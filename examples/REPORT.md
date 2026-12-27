# STEP intake report

**5 files** · 2 passed · 2 to review · 1 failed

**Repeated exports:** 1 (included in the totals above).

| ID | Result | Evidence | Suggested next step |
| --- | --- | --- | --- |
| F001 | **OK** | No flags | Continue with downstream checks. |
| F002 | **OK** | Same bytes as F001 | Confirm quantity before counting the same export twice. |
| F003 | **REVIEW** | `no_solid`, `open_shell`, `geometry_outside_solids` | Request a solid export if a volume is needed. |
| F004 | **REVIEW** | `multiple_solids` | Confirm assembly intent or export the required body separately. |
| F005 | **ERROR** | `missing_end_marker`, `read_failed` | Request a fresh STEP export and check whether the transfer was cut short. |

IDs follow the local scan order. The summary omits names, file hashes and measurements. A passing result does not establish machinability or design intent.
