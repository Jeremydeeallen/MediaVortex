# Recent Transcodes (History)

**Slug:** recent-transcodes

## What It Does

`/History` (main-menu item `History`) is the operator's one page for what the pipeline did lately and what it is refusing to retry. It leads with the problem: files blocked by the retry cap (with Reset), then recent failures, then recent completed attempts. Every row names the complete file location; every failure shows a one-line reason with the full error text one click away. The page is read-only except for Reset.

## Workflows

| # | User action | Surface element | Handler | Backing class.method |
|---|---|---|---|---|
| W1 | Review blocked files, recent failures and recent transcodes | `/History` page (main menu `History`) | `GET /History`, `GET /api/RecentTranscodes?successLimit=N&failureLimit=N` | `Features/RecentTranscodes/RecentTranscodesController.GetRecentTranscodes` |
| W2 | Read the full error behind a one-line reason | click the reason cell | client modal over the row's `ErrorMessage` | `Templates/History.html` |
| W3 | Let a blocked file be retried | Blocked row `Reset`, section `Reset all` | `POST /api/FailedJobs/ResetBulk` | `Features/FailureAccounting/FailedJobsController.ResetFailureBudgetBulk` |

## Success Criteria

C1. The main menu reaches `/History` in one click from any page, and carries a red count of blocked files (hidden at 0).

C2. Blocked files (retry cap reached) appear above recent failures, newest failure first: last failure time, worker, failure count, full file location, one-line reason, and for regrab-class failures the remediation text.

C3. Reset on a blocked row (or Reset all) writes one `FailureBudgetResets` audit row per file, and the file leaves the blocked list on reload.

C4. Recent failures appear above recent transcodes, collapsed when the page opens; their header shows the count and the date and time of the newest failure, and a click expands the table. Newest first, one row per attempt: when, worker, mode, full file location, one-line reason (error headline + first ffmpeg error line, never a raw dump); the reason click shows the complete error text.

C5. Each completed row shows the full old file location and, when replaced, the full location of the file now on disk; size before -> after, percent saved, VMAF when measured (dash otherwise), and the outcome (Replaced / Requeued / Rejected / Pending + reason).

C6. Calibration test-variant encodes never appear.

C7. Loading the page or clicking a reason writes nothing to the database.

C8. Every failure and completed row shows the tier the attempt ran at (`T6 ICQ`, `T7 ICQ Plus`, ...; the profile name for a non-ladder profile), so an escalation reads as consecutive rows at rising tiers.

## Seams

| ID | Seam | Producer | Wire shape | Consumer expects | Verification |
|---|---|---|---|---|---|
| S1 | Repository -> API | `RecentTranscodesRepository.GetBlockedFiles / GetRecentFailures / GetRecentSuccesses` | list of dicts: `File` / `OldFile` / `NewFile` canonical display strings (`T:\...`), `Reason` one line, `ErrorMessage` full text, sizes in bytes, `VMAF` float or null | `GET /api/RecentTranscodes` -> `{Success, Message, Data: {Blocked, BlockedTotal, Failures, Successes}}`; limits 1-200 else 400 | `Tests/Unit/test_failure_reason.py`; live `GET /api/RecentTranscodes` |
| S2 | Error text -> one-line reason | `FailureReason.SummarizeFailure(Message)` | str, no newline | History reason cell | `Tests/Unit/test_failure_reason.py` |
| S3 | API -> page | `/api/RecentTranscodes` JSON | as S1 | `Templates/History.html`: one `ClientArrayDataSource` + `TableRenderer` per table (`shared-table-renderer.feature.md` W10) | `/ui-verify` on `/History`: no console errors |

## Status

Shipped (directive `website-overhaul`, closed 2026-12-23).

### Files

```
Features/RecentTranscodes/RecentTranscodesController.py
Features/RecentTranscodes/RecentTranscodesRepository.py
Features/RecentTranscodes/FailureReason.py
Templates/History.html
Tests/Unit/test_failure_reason.py
```
