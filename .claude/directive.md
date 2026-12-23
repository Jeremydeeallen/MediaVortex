# Current Directive

**Set:** 2026-12-23
**Status:** Active -- phase: NEEDS_STANDARDS_REVIEW
**Slug:** website-overhaul
**Replaces:** none (new directive)

## Outcome

The operator can run MediaVortex day to day from the web UI without hunting: everything checked often is one click from the main menu, every page leads with the problem (failures, blockers) before the routine, and every table is compact -- small headers, one row per record, only the columns that answer the operator's question, complete file locations, one-line failure reasons with the full text one click away. The overhaul runs one item at a time; each item is a page-level pain the operator names, lands as its own commit, and is added to `## Items` below with its own criteria. The reusable rules and kit live in the `mediavortex-ui-clean` skill so every item applies the same standard.

## Acceptance Criteria

Site-wide (hold after every item):

1. The main menu reaches every daily operator view in one click: Queue, Activity, History, Transcode / Remux / Audio buckets, Failed Jobs, Quality Test. Verifiable: `/ui-verify` text assertion on `#navbarNav` from any page.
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
```

### Promotions

| Source artifact | Target file | Commit |
|---|---|---|
| I1 criteria + seams (repository shape, reason summarizer, API -> page) | `Features/RecentTranscodes/recent-transcodes.feature.md` (new, at DELIVERING) | TBD until close |
| `/History` table workflow | `Features/SharedTable/shared-table-renderer.feature.md` W10 | TBD until close |
| Operator UI preferences + per-item procedure | `.claude/skills/mediavortex-ui-clean/SKILL.md` | TBD until close |

### Verification

- **Criterion 1-4 / I1.C1-C8:** `<evidence at VERIFYING>`

### Decisions Made

- Directive is an umbrella of operator-named items (operator's explicit ask: "adding new lines to it when needed"); KISS holds per item -- one pain, one commit.
