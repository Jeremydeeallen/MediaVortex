# Plan: `/Progress` page, flow census, flow harness

## Context

The operator wants a page on the MediaVortex WebService that shows how far the codebase is from 100% correctly architected, flow by flow, in a way that invites questioning every flaw. Stated expectations: one source of truth with documented seams; eventually the whole codebase, corrected flow by flow with all legacy code and docs removed; a test harness that proves complete flows and stays simple because the architecture is right; the flaws list derived from directive Out of Scope, Decisions Made and open bugs. Visual reference: a row of filled/unfilled coins (Edge "daily coins").

Facts from exploration: no route renders repo docs today; `ARCHITECTURE.md` `## Gap to Target` is already the definition of done (empty = done); every `*.flow.md` has `**Slug:**` and `## Seams`; 5 of 79 `*.feature.md` lack `## Status`, about 40 lack `## Seams`; 110 of 175 archived directives lack a `Closed -- Success|Partial|Abandoned` status line; `memory/BUG-INDEX.md` has 3 `resolved` rows under `## Active`; `DeployHistory` has no reader; `/TranscodeProgress` (`WebService/Main.py:326-332`) renders a template that does not exist and returns 500; the deployed server tree is a `git archive` of the commit (no `.gitattributes`), so every doc ships to `/opt/mediavortex/src-<sha16>` which is the unit's `WorkingDirectory` and `Core.CodeVersion.ProjectRoot`.

## Decisions (by principle, operator asked me to decide)

1. **No second source of truth.** The page renders the docs that already are the authority: `ARCHITECTURE.md` (Gap to Target, Vertical Roster), `.claude/directive.md`, `.claude/directives/closed/*.md`, every `*.flow.md` and `*.feature.md`, `memory/BUG-INDEX.md`, plus code anchors `# see <slug>.<ID>` counted across `*.py`. Editing a doc and refreshing changes the page. No JSON copy, no DB table of program state.
2. **Program-agnostic.** Coins = Gap rows + closed directives since the last re-audit. The active directive, whatever it is, is the current work. Nothing names target-policy.
3. **Honest live state only.** Fleet facts (server sha, worker shas, last deploys) read fresh per request through repositories. Harness results are stored per run with the sha they ran on and shown stale when the sha differs from the server. Nothing is synthesized. No cached state (R3), no `MediaFileTargets` reads (TestTargetAuthority).
4. **Flaws are derived:** active directive `(b)` Out-of-Scope items, Decisions Made, active bugs, plus doc-shape flaws the parsers find (missing sections, non-standard closed statuses, bug-index state mismatches, slugs with zero code anchors).
5. **Delete the dead `/TranscodeProgress` route** in the page directive (four-bucket: genuinely-dead orphan; no template, no href, no fetch).
6. **Sequencing:** 1a close-out (one short session) → A `progress-page` → C `flow-census` (docs only) → B `flow-harness` → target-policy 1b onward. Reason: the page must show the true distance before more phases land; the census makes "100%" mean the whole codebase, not one program; the harness then proves each flow and the page shows it. Three sessions before 1b.
7. **KISS:** no markdown library; a small pipe-table / numbered-list / bullet / header-field parser whose every marker is pinned by a contract test against the real docs. Prose rendered as text (`textContent`), never as markup.

## Directive A -- `progress-page`

**Outcome.** `/Progress` on the farm server shows: a coin row (filled = closed directive since the re-audit date, outlined = active directive's Gap row, empty = open Gap row, filled+red badge = a Gap row whose directive is already archived but the row was not removed); the active directive (criteria, out-of-scope with `(a)/(b)` tags, decisions, verification, files); one row per flow doc and per feature doc (stages/criteria, seams, anchors in code); bugs (active, recently resolved); fleet (server sha, each Enabled worker's sha and whether it agrees, last server and fleet deploys); a Flaws card grouped by kind; the closed-directive archive collapsed. `/TranscodeProgress` returns 404.

**Acceptance criteria** (curl/SQL-verifiable):
1. `GET /Progress` = 200 with `id="GapCoins"`; `GET /TranscodeProgress` = 404; every page's nav has `href="/Progress"`.
2. `GET /api/Progress/Snapshot` = `{Success, Message, Data}`; `Data` keys exactly `GeneratedAt, DocRoot, Phases, ActiveDirective, ClosedDirectives, Flows, Features, Bugs, Fleet, Flaws`.
3. `Phases.Rows` = the `| Gap | Evidence | Directive |` rows under `## Gap to Target`, in order, each with `State ∈ open|active|closed`; `Phases.ReauditDate` = the `Re-audited YYYY-MM-DD` date; coin counts add up (`Filled+Outlined+Empty == len(Done)+len(Rows)`). Negation via fixture: removing a row removes one coin.
4. `ActiveDirective` parsed from `.claude/directive.md` (`Slug, Set, Phase, Outcome, Criteria[], OutOfScope[{Tag,Text}], Decisions[], Verification[], Files[]`); `len(Criteria)` = numbered items under `## Acceptance Criteria`; `null` when the status line is `(no active directive ...)`.
5. `len(ClosedDirectives)` = file count in `.claude/directives/closed/`; `Date`/`Slug` from the filename; `Outcome ∈ Success|Partial|Abandoned|Unspecified`; non-standard status lines appear as flaws `closed-directive-status-shape` (today 110).
6. `Flows`: one per `*.flow.md` (today 19): `Slug` = `**Slug:**` value; `Stages` = distinct `ST\d+` in heading lines; `Seams` = rows under `## Seams` with first cell `S\d+`; `AnchorsInCode` equals an independent grep count of `# see <slug>.`.
7. `Features`: one per `*.feature.md` (today 79) with criteria/workflow/seam counts and `HasStatus/HasSeams/HasWorkflows`; missing sections become flaws `feature-doc-missing-section`.
8. `Bugs.Active` / `RecentlyResolved` from `memory/BUG-INDEX.md` lines; a non-`active` state under `## Active` becomes flaw `bug-index-state-mismatch` (today 3).
9. `Fleet.ServerSha` = `/api/Version` sha; `Fleet.Workers` = `SELECT WorkerName, Status, Version FROM Workers WHERE Enabled ORDER BY WorkerName` with `Agrees`; `LastServerDeploy` / `LastFleetDeploy` = latest `DeployHistory` rows split on `HostsAttempted = deploy.common.ServerDeployTarget`. Flipping a worker's `Enabled` changes the next response.
10. No caching: `grep -rn "_cache\|lru_cache\|_Cached" Features/Progress/` = 0; three `curl -w '%{time_total}'` on the snapshot under 1.5 s. If exceeded: cache keyed by file mtime only, recorded in Decisions Made with the number.
11. `TestProgressParsers` (real docs + fixture negations) and `TestProgressPage` (bare Flask, patched service) green.
12. `Features/Progress/progress.feature.md` (Slug `progress`, W1-W3, C1-C13, S1-S7, Status + Files); `ARCHITECTURE.md` Operator UI line gains `` Progress `/Progress` ``; `.github/copilot-instructions.md` no longer lists `/TranscodeProgress`.
13. Deployed: `py deploy/deploy-server.py` OK, new `DeployHistory` row; on the server `Data.DocRoot` starts with `/opt/mediavortex/src-`, `Fleet.ServerSha` = that row's `NewSha`, `/TranscodeProgress` = 404.

**Files**
```
Features/Progress/__init__.py
Features/Progress/ProgressController.py            -- ProgressBlueprint = Blueprint('progress', __name__); GET /Progress (endpoint progress.render_page); GET /api/Progress/Snapshot
Features/Progress/ProgressSnapshotService.py       -- BuildSnapshot(DocRoot=Core.CodeVersion.ProjectRoot, Db=None): parsers + repositories -> ProgressSnapshot; computes Coins, State, Flaws; built per request
Features/Progress/ProgressSnapshot.py              -- dataclasses + ToJson()
Features/Progress/DocTree.py                       -- pathlib rglob (exclude venv/.git/__pycache__/node_modules), ReadText, CountAnchorsBySlug (one regex pass over *.py); paths emitted as_posix()
Features/Progress/Parsers/Markdown.py              -- header field, section slice, pipe table (ragged rows flagged), numbered list, bullets
Features/Progress/Parsers/ArchitectureParser.py    -- ParseGapToTarget -> (ReauditDate, [GapRow]); ParseVerticalRoster
Features/Progress/Parsers/DirectiveParser.py       -- ParseActiveDirective -> ActiveDirective|None; ParseClosedDirective(Path, Text)
Features/Progress/Parsers/FlowDocParser.py         -- ParseFlowDoc -> FlowSummary (Harness=None in A)
Features/Progress/Parsers/FeatureDocParser.py      -- ParseFeatureDoc -> FeatureSummary
Features/Progress/Parsers/BugIndexParser.py        -- ParseBugIndex -> (Active, RecentlyResolved, Flaws)
Features/Progress/Repositories/FleetRepository.py  -- BaseRepository: GetEnabledWorkers(); GetLastDeploy(IsServer) (SELECT only)
Templates/Progress.html                            -- extends Base.html; Activity.html shape (container-fluid, h1.h3, card mb-4, vanilla fetch, _Esc, formatTime); coin CSS
Templates/Base.html                                -- nav <li> after Activity, active on request.endpoint == 'progress.render_page', fa-coins
WebService/Main.py                                 -- delete /TranscodeProgress (326-332); register ProgressBlueprint in _register_blueprints
.github/copilot-instructions.md                    -- drop /TranscodeProgress from the Pages line
ARCHITECTURE.md                                    -- Vertical Roster Operator UI line
Features/Progress/progress.feature.md              -- written FIRST (R13 override in the directive)
Tests/Contract/TestProgressParsers.py, TestProgressPage.py, Tests/Contract/Fixtures/Progress/*
```
Patterns reused: module-level Blueprint + envelope (`Features/Activity/ActivityController.py:10`, `Features/Failures/FailuresController.py:8`); `BaseRepository` (`Core/Database/BaseRepository.py`); `Core.CodeVersion.ProjectRoot`; `deploy.common.ServerDeployTarget`; bare-Flask test (`Tests/Contract/TestFailuresPage.py:38-42`); `Templates/Failures.html:38` `_Esc`; `Static/js/timezone.js` `formatTime`.

**Parsing contracts** (each pinned by a test on the real docs; a shape change fails the test in the same commit; a bad doc becomes a `doc-unreadable` flaw, never a 500):
- header field `^\*\*(\w[\w ]*):\*\*\s*(.+?)\s*$` in first 15 lines; section = heading `^(#{2,3})\s+(.+)$` to the next heading of equal or shallower depth.
- pipe table: header/separator/row regexes; cells split on unescaped `|`; ragged rows kept + flaw `table-ragged-row`.
- numbered `^(\d+)\.\s+(.*)$` and bullets `^-\s+(.*)$` with continuation lines appended.
- Gap table = first table under `## Gap to Target` with header exactly `Gap, Evidence, Directive`; `Re-audited (\d{4}-\d{2}-\d{2})`.
- directive status `^\*\*Status:\*\*\s*Active -- phase:\s*(\w+)` | `\(no active directive` | else flaw `directive-status-shape`; out-of-scope tag `^\(([ab])\)\s*(.*)$`; Files block lines `^(\S+)\s+--\s+(CREATE|EDIT|MOVE|DELETE)[^:]*:\s*(.*)$`.
- closed directive: filename `^(\d{4}-\d{2}-\d{2})-(.+)\.md$`; status `Closed\s*--\s*(Success|Partial|Abandoned)` else `Unspecified` + flaw.
- flow stages: `\bST(\d+)\b` in heading lines; seams: table under `## Seams` with first header cell `ID`, rows `^S\d+$`.
- feature criteria: numbered items or `^C(\d+)[.:]?\s` lines, deduped by number; section presence booleans.
- bug index line `^- (BUG-\d{4}) \| (\w+) \| ([^|]+) \| (.+?) \| (\d{4}-\d{2}-\d{2})(?: -> (\d{4}-\d{2}-\d{2}).*)?$`.
- anchors `# see ([a-z0-9-]+)\.(?:ST|S|C|W)\d+` -> `Counter[slug]`.

**Snapshot `Data` schema:** `GeneratedAt, DocRoot, Phases{ReauditDate, Rows[{Gap,Evidence,Directive,State}], Done[{Date,Slug,Outcome}], Coins{Filled,Outlined,Empty}}, ActiveDirective{...}|null, ClosedDirectives[{Date,Slug,Outcome,StatusLine,Path}], Flows[{Slug,Path,Title,Stages,Seams,AnchorsInCode,Harness:null}], Features[{Slug,Path,Title,Criteria,Workflows,Seams,HasStatus,HasSeams,HasWorkflows,AnchorsInCode}], Bugs{Active[],RecentlyResolved[]}, Fleet{ServerSha,Instance,Workers[{Name,Status,Sha,Agrees}],LastServerDeploy{...},LastFleetDeploy{...}}, Flaws[{Kind,Path,Detail}]`.

**Seams:** S1 docs -> parsers (markers above; unreadable = flaw); S2 parsers -> service (typed dataclasses); S3 DB -> FleetRepository (two SELECTs); S4 service -> controller -> JSON (schema above; `UtcJsonProvider` ISO Z); S5 JSON -> template (DOM ids `GapCoins, ActiveDirective, FlowsBody, FeaturesBody, BugsBody, FleetBody, FlawsBody, ClosedBody`; `Success:false` shows `Message`); S6 nav -> page (`progress.render_page`); S7 deleted route -> 404 handler.

**Steps:** `/n progress-page` → feature doc first → parsers + `TestProgressParsers` (red → green on real docs) → repository, service, controller, `TestProgressPage` → template, nav, Main.py, copilot line, roster line → local smoke on I9 WebService + three timed curls + `ui-verify` → full contract suite vs pre-directive run → commit, push → operator: `py deploy/deploy-server.py` → criterion 13 on the server → VERIFYING, Promotions (feature doc Status, ARCHITECTURE roster, `startup.flow.md` blueprint list if enumerated), close.

## Directive C -- `flow-census` (docs only)

**Outcome.** `ARCHITECTURE.md` `## Gap to Target` names every pipeline in the system, so the coin row measures the whole codebase. One row per flow (scan, probe, ingest, transcode, quality test / disposition, file replacement, audio normalization, worker lifecycle, deploy, startup, clip builder, intro detection, activity dashboard, cull, ...): what is missing for 100% (flow doc complete, seams verified, harness defined, legacy code/doc to delete), the evidence, and a directive slug. Flows with no `*.flow.md` get a row that says so. `## Deprecated / dying` names every legacy module and doc the census found, each with the directive that deletes it. Re-audit date updated. The page shows the new rows as empty coins the same day.

Criteria: every `*.flow.md` slug appears in a Gap row or is explicitly listed as "at target" with its evidence; every top-level `Features/<X>/` with code but no flow or feature doc has a row; no `(b)` debt in any open directive is absent from the table; `TestProgressParsers` still green. One session, no code.

## Directive B -- `flow-harness`

**Outcome.** Every `*.flow.md` has a `## Harness` table (`| # | Test | Proves | Notes |`; `Test` = pytest node id or `script: <path>`; `Proves` = `ST<N>`/`S<N>` ids of that doc; empty table = honest zero). `py Scripts/Harness/RunFlowHarness.py <slug>|--all` runs the listed tests in-process (`pytest.main` with a collector plugin, no new dependency) and inserts exactly one `FlowHarnessRuns` row per flow with the HEAD sha. `/Progress` Flows table shows the last run per flow (`P/F/S sha[:8] age`), `stale` when the sha differs from the server, red when zero tests are defined, grey "never run" when no row exists. `transcode.flow.md` rows 1-4: `TestGoldenTvCommands`, `TestComplianceCountsUnchanged`, `TestTargetResolver`, `TestSchemaSnapshot`.

**Criteria:** (1) `FlowHarnessRuns(Id, FlowSlug, Sha, RanAt, Passed, Failed, Skipped, DurationSeconds, Details JSONB NULL)` + index `(FlowSlug, RanAt DESC)`; migration idempotent (two runs identical); snapshot regenerated; `TestSchemaSnapshot` green. (2) `grep -L "^## Harness" $(git ls-files '*.flow.md')` = 0; `TestFlowHarnessTable` asserts every `Test` path exists and every `Proves` id exists in its doc. (3) single-flow run: one row, sha = `git rev-parse HEAD`, counts = collected tests, exit 0 iff `Failed == 0`. (4) `--all`: one row per flow, continues past failures, unknown slug exits 2 with no row. (5) page `Harness` = `{Sha, RanAt, Passed, Failed, Skipped, DurationSeconds, Stale, Defined}|null`, cross-checked by `SELECT DISTINCT ON (FlowSlug) ...`. (6) `TestFlowHarnessTable`, `TestRunFlowHarness` (fixture flow doc + fixture tests under `Tests/Contract/Fixtures/Harness/`, repository patched) green. (7) deployed; stale badge observed after a sha change. `Details` is display-only; the typed counts carry every decision.

**Files:** `Scripts/SQLScripts/AddFlowHarnessRuns_<date>.py` (pattern `CreateDeployHistoryTable_2026_07_24.py`), `Scripts/Harness/RunFlowHarness.py`, `Features/Progress/Repositories/FlowHarnessRunRepository.py` (`RecordRun`, `GetLastRunPerFlow`), edits to `FlowDocParser` (ParseHarnessTable), `ProgressSnapshot`, `ProgressSnapshotService` (flaws `flow-harness-empty`, `flow-harness-never-run`), `Templates/Progress.html`, all 19 `*.flow.md`, `.claude/rules/flow-docs.md` (Harness shape; contract test is the gate, no hook), `progress.feature.md` (W4, C14-C17, S7-S11), tests + fixtures.

## Verification (end to end)

- A: `py -m pytest Tests/Contract/TestProgressParsers.py Tests/Contract/TestProgressPage.py`; local WebService on I9: `curl -s localhost:5000/api/Progress/Snapshot | jq '.Data | keys'`, three `curl -w '%{time_total}'`; `ui-verify` of `/Progress` (coin count equals `Coins` sum, no console errors); after the operator's `py deploy/deploy-server.py`: same curls against `http://10.0.0.49:5000`, `/TranscodeProgress` = 404, `DeployHistory` row.
- C: `grep` every flow slug against the Gap table; page shows the new empty coins.
- B: migration twice; `py Scripts/Harness/RunFlowHarness.py transcode` then the `DISTINCT ON` cross-check; `--all`; page shows transcode fresh, others "never run" or "0 tests defined"; stale badge after sha change.
- Each directive: full `py -m pytest Tests/Contract/ --ignore=Tests/Contract/TestWhisperBackendLangDetect.py` with no new failures vs the clean baseline (79 failed / 27 errors pre-existing), commit + push, exit checklist, handoff memory.

## Risks and closures

- Doc-shape drift: every marker pinned by a real-doc test; bad input becomes a visible flaw, never a 500.
- Archive non-uniformity (110 files): bucketed `Unspecified`, listed as flaws; not rewritten here (a docs-hygiene directive burns it down and the page shows the number dropping).
- Per-request file cost: measured (criterion 10); mtime-keyed cache is the stated fallback.
- Paths: `pathlib` only in `DocTree.py`, `as_posix()` in JSON (R6); fixtures run on both OSes.
- Freshness: repositories built per request; grep forbids `_cache*`; SELECT only; no policy tables touched.
- Live DB writes and deploys are refused for the assistant by the auto-mode classifier: the operator runs `py Scripts/SQLScripts/AddFlowHarnessRuns_<date>.py` (twice), `py deploy/deploy-server.py`, and the first `RunFlowHarness.py` with the `!` prefix, or adds `/permissions` rules.
- Scope: A deletes one dead route and edits one doc line; the two legacy docs still naming `/TranscodeProgress` (`specs/002-add-a-feature/tasks.md:93`, `Docs/Workflows/TranscodeQueueManagementWorkflow.md:71`) are `(b)` Out of Scope for the census/hygiene work.
