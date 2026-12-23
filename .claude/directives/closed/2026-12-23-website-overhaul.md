# Current Directive

**Set:** 2026-12-23
**Closed:** 2026-12-23
**Status:** Closed -- Success
**Slug:** website-overhaul
**Replaces:** none (new directive)

## Outcome

The operator can run MediaVortex day to day from the web UI without hunting: everything checked often is one click from the main menu, every page leads with the problem (failures, blockers) before the routine, and every table is compact -- small headers, one row per record, only the columns that answer the operator's question, complete file locations, one-line failure reasons with the full text one click away. The overhaul runs one item at a time; each item is a page-level pain the operator names, lands as its own commit, and is added to `## Items` below with its own criteria. The reusable rules and kit live in the `mediavortex-ui-clean` skill so every item applies the same standard.

## Acceptance Criteria

Site-wide (hold after every item):

1. The main menu reaches every daily operator view in one click: Queue, Activity, History, Transcode / Remux / Audio buckets, Quality Test. Verifiable: `/ui-verify` text assertion on `#navbarNav` from any page.
2. No two main-menu labels differ only by plural/suffix (no "Transcode" next to "Transcodes"). Verifiable: same `#navbarNav` text read.
3. A view has exactly one home: when an item moves a view, the old card, its JS, and any endpoint left without callers are removed in the same item. Verifiable: `grep` for the old handler / endpoint names returns only the new home.
4. Every page an item touches renders tables through the shared TableRenderer and the `.mv-compact` kit, and loads with zero JS console errors. Verifiable: `/ui-verify` run on the page against the live WebService -> `consoleErrors: []`.

Per item -- see `## Items`; each item's criteria are numbered `I<n>.C<m>`.

## Items

### I1 -- Recent transcodes on the main menu (2026-12-23)

Pain: recent transcodes lived under Admin -> Operations, in two oversized side-by-side cards with the wrong columns.

- I1.C1. A `History` main-menu item opens `/History` from any page in one click.
- I1.C2. Recent failures appear above recent transcodes, newest first, one row per attempt.
- I1.C3. Each failure row shows when, worker, mode, the full file location, and a one-line reason (error headline + first ffmpeg error line, never a raw dump); clicking the reason shows the complete error text.
- I1.C4. Each completed row shows the full old file location and, when the file was replaced, the full location of the file now on disk.
- I1.C5. Each completed row shows size before -> after, percent saved, VMAF when measured (dash otherwise), and the outcome (Replaced / Requeued / Rejected / Pending + reason).
- I1.C6. Calibration test-variant encodes never appear.
- I1.C7. `/Operations` no longer shows recent successes / failures; it links to History instead.
- I1.C8. The page is read-only (no DB writes on load or click).

### I2 -- One failures page, not two (2026-12-23)

Pain: History and Failed Jobs both sat on the main menu showing failures; the operator needs one.

- I2.C1. The main menu has no `Failed Jobs` item; `/FailedJobs` returns 404.
- I2.C2. History shows, above Recent Failures, every file blocked by the retry cap (newest failure first): last failure time, worker, failure count, full file location, one-line reason (full text one click away), and for regrab-class failures the remediation text.
- I2.C3. Each blocked row has a Reset button, and the section has Reset all; a reset writes the `FailureBudgetResets` audit row and the file leaves the blocked list on reload.
- I2.C4. The History main-menu item carries the red blocked-files count badge (hidden at 0).
- I2.C5. Operator-facing messages that pointed at `/FailedJobs` now point at History.
- I2.C6. Code left without callers by the move is deleted: the FailedJobs template, page route, list / attempts / groups / count endpoints, and their repository methods.

### Next items

Operator adds lines here as pains are named. Each new item gets a heading `### I<n> -- <pain> (<date>)` and its own `I<n>.C<m>` criteria before code.

## Call-Graph Audit

- **Flow docs touched:** none. I1 is a read-only UI over `TranscodeAttempts`; it does not participate in `transcode.flow.md` stages. `activity-dashboard.flow.md` untouched.
- **Orchestration-level mode branches:** none. One query shape for every `ProcessingMode`; mode is a displayed column only.
- **Mode-sparse shared output columns:** I1 reads `TranscodeAttempts.VMAF` / `Disposition` / `DispositionReason`; NULL for AudioFix (no quality test) is by design (`QualityTestNotRequired`), rendered as a dash, not a gap.
- **OOS items:** categorized in `## Out of Scope`.

## Out of Scope

- (b) `Templates/SQLQueries.html` is a dead template (`/SQLQueries` redirects to `/Operations`) still calling `/api/FailureTracking/RecentFailures`. Acknowledged debt; its removal is its own item.
- (b) `/api/FailureTracking/RecentFailures` stays (feature-doc'd in `failure-tracking.feature.md`); no current page calls it after I1 except the dead template above.
- (b) Backlog UI services (`ajax-client-service`, `modal-service`, `notification-service`, `form-renderer-service`, `drop-api-prefix` in `.claude/directives/backlog/`) are not pulled in by this directive unless an item needs one; then that item absorbs it.
- (b) Preexisting failures: `Tests/Unit` 3 path-injection tests, `TestFailLoud` growth in files no item touches.

## Constraints

- One item = one commit (or one small series), smoke-verified on the live WebService before the next item starts.
- No DB schema changes unless an item's criteria require one.
- WebService runs on the farm server; operator releases via `py deploy/release.py`.

## Escalation Defaults

- Fewer columns vs more data -> fewer columns; full text one click away.
- New page vs extend existing -> extend existing unless the label would be ambiguous.
- Risk tolerance: medium (UI only; read paths).

## Engineering Calls Already Made

- Main-menu label `History` (not `Transcodes`) -- avoids collision with the `Transcode` bucket tab.
- Completed table includes Requeued / Rejected encodes, not only replacements -- shows the VMAF ladder leading to the final replace.
- Failure one-liner is computed server-side (`FailureReason.SummarizeFailure`) and unit-tested; the page only formats.
- Compact styles live in `Static/css/common.css` under `.mv-compact` so every item reuses them.

## Status

Phases advance by editing the `**Status:**` header line at the top of this file: `**Status:** Active -- phase: <NEXT>`. The PreToolUse hook reads ONLY that header line (NOT this section). See `.claude/standards/index.md` for the phase machine.

I1 code is already in the working tree (written in task-delegation mode before this directive opened); it gets verified against the live WebService at VERIFYING.

### Files

```
Features/RecentTranscodes/RecentTranscodesController.py  -- CREATE: /History page + GET /api/RecentTranscodes (I1)
Features/RecentTranscodes/RecentTranscodesRepository.py  -- CREATE: recent failures / completed attempts, display-ready (I1)
Features/RecentTranscodes/FailureReason.py               -- CREATE: error -> one-line reason (I1)
Templates/History.html                                   -- CREATE: compact two-table page (I1)
Templates/Base.html                                      -- EDIT: History main-menu item (I1)
Templates/Operations.html                                -- EDIT: remove recent success/failure cards (I1)
Features/SQLQueries/SQLQueriesController.py              -- EDIT: delete callerless GetRecentSuccesses (I1)
Static/css/common.css                                    -- EDIT: .mv-compact kit (I1)
WebService/Main.py                                       -- EDIT: register RecentTranscodesBlueprint (I1)
Tests/Unit/test_failure_reason.py                        -- CREATE: reason summarizer tests (I1)
Tests/Contract/failloud_baseline.json                    -- EDIT: ratchet SQLQueriesController 10 -> 9 (I1)
.claude/skills/mediavortex-ui-clean/SKILL.md             -- CREATE: UI preferences + kit + per-item procedure
Templates/FailedJobs.html                                -- DELETE: page folded into History (I2)
Features/FailureAccounting/FailedJobsController.py       -- EDIT: drop page / list / attempts / groups / count routes (I2)
Features/FailureAccounting/Repositories/FailedJobsRepository.py -- EDIT: GetCappedJobs carries StorageRootId; drop grouped + attempt-history (I2)
Features/FailureAccounting/Models/FailedJobRow.py        -- EDIT: StorageRootId field (I2)
Features/RecentTranscodes/RecentTranscodesRepository.py  -- EDIT: GetBlockedFiles display-ready (I2)
Features/RecentTranscodes/RecentTranscodesController.py  -- EDIT: Blocked + BlockedTotal in /api/RecentTranscodes (I2)
Templates/History.html                                   -- EDIT: Blocked section + Reset / Reset all (I2)
Templates/Base.html                                      -- EDIT: drop Failed Jobs item; badge on History (I2)
Features/TranscodeQueue/QueueManagementBusinessService.py -- EDIT: messages point at History (I2)
Features/FailureAccounting/failure-accounting.feature.md / .flow.md, Features/SharedTable/shared-table-renderer.feature.md, Features/FailureTracking/failure-tracking.feature.md -- EDIT: surface moved to /History (I2)
```

### Promotions

| Source artifact | Target file | Commit |
|---|---|---|
| I1 + I2 criteria + seams (repository shape, reason summarizer, API -> page, blocked + Reset) | `Features/RecentTranscodes/recent-transcodes.feature.md` (new, at DELIVERING) | 9b9b6bfc |
| `/History` table workflow | `Features/SharedTable/shared-table-renderer.feature.md` W10 | fa648df9 (W4 dropped -> W10 in 5fa7221b) |
| Operator UI preferences + per-item procedure | `.claude/skills/mediavortex-ui-clean/SKILL.md` | 5fa7221b |

### Verification

- **Criterion 1-4 / I1.C1-C8 (2026-12-23, farm WebService 10.0.0.49:5000 on 5fa7221b, DeployHistory Id=117):** nav text `Queue Activity History Transcode Remux Audio Quality Test Admin` (C1, C2, I1.C1); `/api/RecentTranscodes` live -> 10 failures newest-first, every reason one line, every row a full path; 25 successes, every replaced row carries the new path (I1.C2-C5); `/Operations` has 0 recent-success/failure cards and links `/History` (I1.C7); `/ui-verify` on farm `/History` ok, no console errors, TableRenderer tables present (C4).
- **I2 (2026-12-23, I9 scratch Flask on :5055 with RecentTranscodes + FailedJobs + Activity blueprints, live DB):** `GET /FailedJobs` 404, `GET /api/FailedJobs` 404 (I2.C1, C6); `/api/RecentTranscodes` returns `Blocked: []`, `BlockedTotal: 0` (0 capped files live); `/ui-verify` on `/History` -> ok, no console errors, nav text `Queue Activity History Transcode Remux Audio Quality Test Admin`, Blocked section shows "None.", Reset all + nav badge hidden at 0 (I2.C1, C4). `_ShapeBlocked` on an in-memory Terminal row -> canonical `T:\...` path, one-line reason, remediation (I2.C2). Reset round-trip: `TestFailureAccounting` repository + bulk-reset tests 4/4 (I2.C3). Farm (5fa7221b): `/History` 200, `/FailedJobs` + `/api/FailedJobs` + `/api/FailedJobs/Count` 404, Blocked 0 / Total 0, `/ui-verify` ok with no console errors. Browser Reset on farm (operator-run `reset_smoke.py`, synthetic capped file, 2026-12-23 13:37): before -> 1 blocked row `Dec 23, 13:37 | TestWorker | 3 | T:\__test_history_blocked__\Synthetic Show\Synthetic.S01E01.mkv | one-line reason | Reset`, section count 1, nav badge 1, Reset all visible (I2.C2, C4); reason click -> modal with full multi-line error (I2.C2); Reset -> confirm names the full path, then section "None.", count 0, nav badge hidden, Reset all hidden, zero console errors (I2.C3, C4); `FailureBudgetResets` row `OperatorName=web-ui, PriorFailureCount=3` (I2.C3); fixture deleted (0 rows left).

### Decisions Made

- Directive is an umbrella of operator-named items (operator's explicit ask: "adding new lines to it when needed"); KISS holds per item -- one pain, one commit.
