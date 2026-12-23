---
name: mediavortex-ui-clean
description: Use when making a MediaVortex WebService page more intuitive or clean -- moving a view to the main menu, shrinking or reorganizing tables, choosing which columns to show, or presenting failures/errors. One page (one item) per pass. Holds the operator's UI preferences and the shared compact-table kit.
---

# MediaVortex UI Clean

One item per pass. The operator names the pain ("I have to dig for X", "this table is too big"); fix that one page, show it, then stop for the next item.

## Operator preferences (stated 2026-12-23 -- do not re-derive)

1. **Frequently-checked views live on the main menu.** One click from anywhere. Never bury a daily view under Admin -> subpage.
2. **Small headers, small tables.** Section titles are small uppercase labels, not cards with colored banners. One row per record.
3. **Show what matters, nothing else.** Every column must answer a question the operator actually asks. Drop internal IDs, durations, profile names unless they are the question.
4. **Complete file locations.** Full canonical path, never a bare filename or a truncated path. Old file when it failed; new file when it was replaced.
5. **Failures above successes.** Problems first.
6. **Failures say why in one line.** A short reason (headline + first real error line), never a raw ffmpeg dump. The full text is one click away (modal), not inline.
7. **Clean and informational.** Muted secondary text beats extra columns; badges only for state (Replaced / Requeued / Rejected / failure class).

## Kit (reuse, don't reinvent)

| Need | Use |
|---|---|
| Compact table styling | wrap the page in `<div class="container-fluid px-3 mv-compact">` (`Static/css/common.css`) |
| Section title | `<h6 class="mv-section-title">` + count badge |
| Full path cell | `<span class="mv-path">` (monospace, wraps, never truncates) |
| Clickable one-line reason | `<span class="mv-why">` -> Bootstrap modal with `<pre>` full text |
| Tables | `Static/js/TableRenderer/` only (`shared-table-renderer.C2`); page-specific `ICellRenderer` subclasses in the page's module script |
| Error -> one line | `Features/RecentTranscodes/FailureReason.SummarizeFailure` (server-side) |
| Canonical path display | `Core.Path.Path(Sid, Rel).CanonicalDisplay(GetPrefixMap())` |
| Reference page | `Templates/History.html` |

## Procedure per item

1. Restate the item as a task contract (`scope-discipline.md`).
2. Find the current surface + its API; sample real rows from the DB to see actual data shape (long errors, NULL paths, legacy rows).
3. Decide columns from preferences 3-6. Shape data server-side (repository returns display-ready fields; the page only formats).
4. Move, don't duplicate: when a view gets a new home, remove the old card and any endpoint / JS left without callers (grep the whole tree first).
5. Main-menu label must not collide with an existing tab (e.g. `Transcode` bucket vs a transcodes history page -> `History`).
6. Verify live: restart WebService, `curl` the API, drive `/ui-verify` for a screenshot of the page; show the operator.
7. Record the page in `Features/SharedTable/shared-table-renderer.feature.md` Workflows if it renders tables.

## Done items

| Date | Item | Page |
|---|---|---|
| 2026-12-23 | Recent transcodes off Admin -> Operations onto main menu; compact failures-over-successes tables | `/History` |
| 2026-12-23 | Failed Jobs page folded into History (Blocked section + Reset / Reset all; badge on History) | `/History` |
