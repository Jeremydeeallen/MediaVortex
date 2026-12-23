# Feature: Failure Accounting -- per-MediaFile encode-failure budget + operator surface

**Slug:** failure-accounting

## What It Does

Caps the number of consecutive `TranscodeAttempts.Success=FALSE` rows a single MediaFile may accumulate; once the cap is reached the file is excluded from every claim, recompute, and Next-Batch surface until the operator explicitly resets it. Mirrors the existing VMAF `RetryBudgetService` for VMAF retries (`Features/QualityTesting/Disposition/`); this vertical handles the encode side.

Three reinforcing parts:
1. A **budget service** (`FailureBudgetService`) is the single source of truth for "may this MediaFile fail again."
2. A **single SQL fragment** (`Core/Database/FailureBudgetPredicate.BuildCapPredicate`) wires the cap into every claim / recompute / Next-Batch query so one helper emits the WHERE clause used by every surface.
3. An **operator surface** -- the Blocked section at the top of `/History` (API + repository) -- so the operator can see what is stuck, why it last failed, and Reset a file's budget. Reset writes an audit row to `FailureBudgetResets` and bumps `MediaFiles.LastFailureResetAt`; the counter on subsequent claims ignores anything older than that timestamp.

`TranscodeAttempts.MediaFileId` becomes structurally non-nullable from this commit forward: every INSERT path sets it; the historical 5510-row orphan population was archived to CSV + deleted; `\d TranscodeAttempts` shows `MediaFileId BIGINT NOT NULL`.

## Workflows

| #  | User action | Surface element | Handler | Backing class.method |
|----|-------------|-----------------|---------|----------------------|
| W1 | Open `/History`, read the Blocked section | Nav link "History" with red blocked-files badge | `GET /api/RecentTranscodes` (`Data.Blocked`, `Data.BlockedTotal`) | `Features/RecentTranscodes/RecentTranscodesRepository.GetBlockedFiles` -> `FailedJobsRepository.GetCappedJobs` |
| W2 | Click a blocked row's reason | Modal with the full last error text | client-side (error text already in the row) | `Templates/History.html` `_WhyRenderer` |
| W3 | Click Reset on a blocked row | Confirm dialog then row disappears | `POST /api/FailedJobs/ResetBulk` with one MediaFileId | `FailedJobsController.ResetFailureBudgetBulk` -> `FailedJobsRepository.ResetFailureBudgetBulk` |
| W4 | Worker boots, polls queue | (internal) | Claim path consults cap | `ClaimNextPendingTranscodeJob`, `ClaimNextPendingRemuxJob`, `ClaimQualityTestJob` |
| W5 | Operator triggers Recompute / Smart-Populate / Next-Batch | The buttons on `/Work/<bucket>` / `/TranscodeQueue` | All Next-Batch SQL excludes capped files | `QueueManagementBusinessService.NextTranscodeBatch` / `SmartPopulateQueue` / `AddSuggestionsToQueue` / `QueueAllMatching` |
| W6 | Click "Reset all" on the History Blocked section | Section button; confirm dialog; every listed blocked file reset in one call | `POST /api/FailedJobs/ResetBulk` `{MediaFileIds, OperatorName}` | `FailedJobsController.ResetFailureBudgetBulk` -> `FailedJobsRepository.ResetFailureBudgetBulk` |
| W7 | dropped: per-series grouping; the Blocked list shows full file locations and W6 resets in bulk | -- | -- | -- |
| W8 | `/api/Work/Transcode/Queue/<mfid>` add-single-file endpoint | HTTP-side | Single-file admission consults `FailureBudgetService.HasBudgetRemaining` before INSERT (respects ForceAdd) | `QueueManagementBusinessService.AddJobToQueue` |

## Success Criteria

C1. **`FailureBudgetService.HasBudgetRemaining(MediaFileId) -> bool` is the SOT.** Counts `TranscodeAttempts.Success=FALSE` for the given MediaFile since the most recent `Success=TRUE` OR `MediaFiles.LastFailureResetAt` (whichever is more recent). Reads fresh per call (no cache; `db-is-authority`). Verifiable: `Tests/Contract/TestFailureAccounting::TestFailureBudgetService`.

C2. **`FailureBudgetConfig` is single-row scalar config.** `Id INT PK DEFAULT 1 CHECK Id=1`, `MaxEncodeFailures INTEGER NOT NULL DEFAULT 3`, `ResetWindowDays INTEGER NULL`, `LastUpdated TIMESTAMP DEFAULT NOW()`. Idempotent migration `Scripts/SQLScripts/AddFailureBudgetConfig.py` -- second-run no-op. Verifiable: `\d FailureBudgetConfig`.

C3. **`TranscodeAttempts.MediaFileId` is `NOT NULL`.** Migration `Scripts/SQLScripts/SetTranscodeAttemptsMediaFileIdNotNull.py` runs AFTER orphan cleanup; asserts `NULL count = 0` precondition. Verifiable: `SELECT COUNT(*) FROM TranscodeAttempts WHERE MediaFileId IS NULL` returns 0; `information_schema.columns.is_nullable` = `NO`.

C4. **`Scripts/SQLScripts/CleanupOrphanFailedAttempts.py` archives orphans idempotently.** Best-effort backfill via `(StorageRootId, RelativePath)` -> `MediaFileId`; CSV archive to `Reports/OrphanFailedAttempts-<stamp>.csv`; delete archived rows. Second run on clean DB = no-op. Verifiable: `pre/post` counts logged; CSV file present.

C5. **INSERT discipline -- every `TranscodeAttempts` INSERT path sets both `MediaFileId` and `ProfileName`.** Verified for success AND failure AND every `ProcessingMode` (Transcode, Remux, AudioFix, TestVariant). `Worker/AttemptRecordService.Create`, `ProcessTranscodeQueueService.CreateTranscodeAttempt`, `ProcessTranscodeQueueService.HandleJobFailure` all resolve ProfileName as `MediaFile.AssignedProfile OR Job.AssignedProfile OR JobMode` -- JobMode is the mandatory last-resort fallback (always populated from `Job.ProcessingMode`). `SaveTranscodeAttempt` raises `ValueError` when ProfileName is missing at INSERT (fail-loud; no sentinel). MediaFileId falls back to `0` with WARN log for orphan-attempt audit. Verifiable: `Tests/Contract/TestFailureAccounting::TestProfileNameOnFailureRows`.

C6. **Single SQL helper for the cap predicate.** `Core/Database/FailureBudgetPredicate.BuildCapPredicate(MediaFileIdColumn)` is the one place that emits the cap WHERE clause. Consumers: `ClaimNextPendingTranscodeJob` + `ClaimNextPendingRemuxJob` + `ClaimQualityTestJob` (defense-in-depth at the claim layer) + `NextTranscodeBatch` + `SmartPopulateQueue` + `AddSuggestionsToQueue` + `QueueAllMatching` (primary gate at the admission layer). Reads `FailureBudgetConfig.MaxEncodeFailures` inline so operator changes apply on next query. Verifiable: `grep -rn 'BuildCapPredicate' Features/ Core/` shows ONE helper file + N call sites; `Tests/Contract/TestFailureAccounting::TestPendingQueueRespectsCap` asserts no Pending queue row exceeds the cap.

C7. **`FailedJobsRepository` is the read+reset SOT.** `GetCappedJobs(Limit, Offset, Search, SortBy, SortDir) -> List[FailedJobRow]` -- one row per capped MediaFile with FileName + FilePath + StorageRootId + FailureCount + LastErrorMessage + LastAttemptDate + AssignedProfile + LastWorkerName + LastFailureResetAt + Duration. `Duration` is `hh:mm:ss` (or `HHH:MM:SS` at >= 100 hours) rendered from `MAX(AttemptDate) - MIN(AttemptDate)` across the counted failures via the shared `Core.DateTimeHelpers.FormatDuration` helper; None when only one attempt spans. `ResetFailureBudget(MediaFileId, OperatorName)` writes `FailureBudgetResets` audit row (PriorFailureCount preserved) + bumps `MediaFiles.LastFailureResetAt = NOW()` + logs INFO. `ResetFailureBudgetBulk(MediaFileIds, OperatorName) -> int` is the single-TX bulk shape: one INSERT-SELECT for audit rows (one per input id) + one UPDATE `WHERE Id IN (...)`; returns rows-updated count. `CountCapped() -> int` for the nav badge. Verifiable: `Tests/Contract/TestFailureAccounting::TestFailedJobsRepository` + `test_bulk_reset_updates_all_supplied_ids` + `test_bulk_reset_empty_list_returns_zero`.

C8. **Blocked files are one click from the main menu, above recent failures.** `/History` opens with a Blocked section listing every capped file (newest failure first) with last failure time, worker, failure count, full file location, one-line reason (full error text one click away), and the remediation text for Terminal classes. Each row has Reset; the section has Reset all; both confirm first and the file leaves the list on reload. The History nav item carries a red count badge, hidden at 0. There is no separate failed-jobs page. Verifiable: `curl /api/RecentTranscodes` -> `Data.Blocked` + `Data.BlockedTotal`; `curl /FailedJobs` -> 404; `curl -X POST /api/FailedJobs/ResetBulk`.

C9. **Single-file admission consults the failure-budget cap.** `QueueManagementBusinessService.AddJobToQueue` calls `FailureBudgetService.HasBudgetRemaining(mediaFile.Id)` before INSERT, in the `IsTranscodeMode AND not ForceAdd` branch. Returns `{Success: False, CanOverride: True, FailureCapReached: True}` on cap-hit so the UI can offer a reset+requeue flow. Aligns single-file path with the bulk-admission BuildCapPredicate gate. Verifiable: grep `HasBudgetRemaining` shows call site inside `AddJobToQueue`.

C10. **[BUG-0095] Failure-class taxonomy surfaces operator-actionable remediation.** New column `TranscodeAttempts.FailureClass TEXT NULL` populated at every failure INSERT by `ClassifyFailure(ErrorMessage)` -> `SELECT ClassName FROM FailureClasses WHERE %s ~* ErrorPattern ORDER BY Priority LIMIT 1` (default `'unclassified'` on no match; first-match-wins). New table `FailureClasses(ClassName TEXT PK, Priority INT NOT NULL, ErrorPattern TEXT NOT NULL, Remediation TEXT NOT NULL)` seeded with `orphan_output` / `source_audio_corrupt_dts` / `source_video_corrupt_h264` / `demucs_daemon_down` / `codec_map_mismatch` / `ffmpeg_crash_midencode` / `unclassified` rules. The History Blocked list badges each capped file with its `FailureClass`. `/settings` gains a Failure Classes CRUD table (POSIX-regex validation). Ships strictly AFTER C1-C9 (BUG-0061 cap + surface must exist first). Verifiable: `\d TranscodeAttempts` shows `FailureClass TEXT`; `SELECT DISTINCT FailureClass FROM TranscodeAttempts WHERE Success=FALSE AND FailureClass IS NOT NULL` returns at least 3 distinct classes on production data; `Tests/Contract/TestFailureClassClassifier.py` asserts every seed-row pattern matches its intended sample stderr fixture.

C11. **[BUG-0095 amendment 2026-09-16] Terminal-vs-Transient discrimination + no-retry policy + expanded seed rules covering visible transcode-failure scope (BUG-0100..0104).** Extends C10 with the missing third failure bucket: `SourceTerminal`.

  Schema addition (single source of truth): `FailureClasses.Terminal BOOL NOT NULL DEFAULT FALSE`. Idempotent migration `Scripts/SQLScripts/AddFailureClassesTerminal_2026_09_16.py`. NO denormalized copy on `TranscodeAttempts` -- `db-is-authority.md` forbids two-writer sync tax on config-derived state; operator toggles Terminal in `/settings` CRUD, next claim tick observes fresh; no backfill mechanic ever.

  No-retry policy: any auto-requeue path (`TranscodeQueue` re-admission, `RetryBudgetService`, VMAF-decider follow-ups) MUST resolve the latest attempt's Terminal via JOIN to `FailureClasses` at gate time. Shape:

  ```sql
  LEFT JOIN LATERAL (
    SELECT ta.FailureClass
    FROM TranscodeAttempts ta
    WHERE ta.MediaFileId = mf.Id AND ta.Success = FALSE
    ORDER BY ta.AttemptDate DESC LIMIT 1
  ) latest_fail ON TRUE
  LEFT JOIN FailureClasses fc ON fc.ClassName = latest_fail.FailureClass
  WHERE (fc.Terminal IS NULL OR fc.Terminal = FALSE)
  ```

  Single SQL helper `Core/Database/TerminalFailurePredicate.BuildTerminalGate(MediaFileIdColumn)` emits the JOIN + WHERE fragment (mirrors `FailureBudgetPredicate.BuildCapPredicate` shape from C6). Consumers: every existing claim/admission query already gated via `BuildCapPredicate`. Terminal=TRUE => refuse re-queue AND refuse manual ForceAdd without an explicit operator-override toggle. `AddJobToQueue` returns `{Success: False, FailureClassTerminal: True, Remediation: <text>, CanOverride: False}` on Terminal gate-hit (resolves Terminal via one point-query JOIN in the single-file admission path). Reset on the History Blocked list (W3) DOES clear the block (operator authority to say "I regrabbed the source, try again"); reset writes `FailureBudgetResets.PriorFailureClass` for audit (bumps `LastFailureResetAt` per C7 which the existing cap predicate already respects; no new column on MediaFiles required).

  Expanded seed rules (Priority order preserves C10 rules; adds four new + amends one):

  | ClassName | Priority | ErrorPattern (regex) | Terminal | Remediation |
  |---|---|---|---|---|
  | `source_unreadable` | 10 | `moov atom not found\|Invalid data found when processing input\|Error opening input file` | TRUE | Regrab source (Sonarr/Radarr); source file is corrupt or truncated |
  | `source_audio_corrupt_dts` | 20 | `Error while decoding stream.*dca` | TRUE | Regrab source; audio stream corrupt |
  | `source_video_corrupt_h264` | 30 | `Error while decoding stream.*h264` | TRUE | Regrab source; video stream corrupt |
  | `subtitle_sample_too_large` | 40 | `mov_text.*Result too large` | FALSE (pipeline fix pending BUG-0102) | Auto-drop subtitle stream (BUG-0102 fix); or choose mkv container variant |
  | `pix_fmt_unsupported` | 50 | `Impossible to convert between the formats.*yuv4[24]2p16` | FALSE (pipeline fix pending BUG-0104) | Pipeline fix pending; VideoSlot pix_fmt normalization filter (BUG-0104) |
  | `stereo_downmix_source_unreadable` | 55 | `stereo downmix failed.*moov atom not found` | TRUE | Regrab source; pre-encode source-readability preflight (BUG-0103) will catch upstream once shipped |
  | `demucs_daemon_down` | 60 | `DemucsDaemonUnavailableError` | FALSE | Restart worker; then requeue the job |
  | `ffmpeg_crash_midencode` | 80 | `Segmentation fault\|core dumped` | FALSE | Retry once; escalate if repeats within 24h |
  | `codec_map_mismatch` | 90 | `Requested output format.*does not accept` | FALSE | Pipeline fix pending; codec assignment audit |
  | `orphan_output` | 100 | `Refusing to overwrite existing` | FALSE | Delete `.ip` at path; then retry |
  | `unclassified` | 9999 | `.*` (catch-all) | FALSE | Investigate manually via /FailedJobs modal attempt history |

  The History Blocked list prints the JOINed `FailureClasses.Remediation` text under the reason for Terminal-class rows only, so the operator's scan distinguishes "waiting for regrab" from "waiting for retry."

  Verifiable: `Tests/Contract/TestFailureClassTerminal.py` -- (a) classifier populates `TranscodeAttempts.FailureClass` on INSERT (no denorm-column write); (b) synthetic Terminal-class attempt row + auto-requeue call refuses insert (asserts no new `TranscodeQueue` row); (c) `AddJobToQueue` returns `{Success: False, FailureClassTerminal: True, CanOverride: False, Remediation: <text>}` on gate-hit; (d) Reset via W3 clears the block on next claim (asserts `TerminalFailurePredicate` returns admissible after `LastFailureResetAt` bump) + writes audit row with `PriorFailureClass` populated; (e) operator flip of `FailureClasses.Terminal` in `/settings` observed by next claim (no restart, no backfill).

## Seams

| ID | Seam | Producer | Wire shape | Consumer expects | Verification |
|---|---|---|---|---|---|
| S1 | `FailureBudgetService.HasBudgetRemaining` (function-call) | Service | `MediaFileId: int -> bool` (DB-fresh per call) | Future helper code that wants to check budget in Python before insert | `TestFailureBudgetService` |
| S2 | `BuildCapPredicate -> Claim/Recompute SQL` (function-call) | `Core/Database/FailureBudgetPredicate` | SQL fragment string + empty params tuple | Each claim/Next-Batch query inlines the fragment in its WHERE | `TestBuildCapPredicate` + `grep` |
| S3 | `FailedJobsRepository.GetCappedJobs -> /api/RecentTranscodes` (wire) | `RecentTranscodesRepository.GetBlockedFiles` shapes `FailedJobRow` | `Data.Blocked: [{MediaFileId, FinishedAt, WorkerName, FailureCount, File (canonical path), FailureClass, Remediation (Terminal only, else null), Reason, ErrorMessage}]` + `Data.BlockedTotal: int` | `Templates/History.html` Blocked table | `curl /api/RecentTranscodes` |
| S4 | `FailureBudgetResets` audit (state-store) | `ResetFailureBudget` | `FailureBudgetResets.(Id BIGSERIAL, MediaFileId BIGINT NOT NULL, OperatorName TEXT NOT NULL, ResetAt TIMESTAMP DEFAULT NOW(), PriorFailureCount INTEGER)` | Future "who reset what" report | `TestFailedJobsRepository::test_reset_writes_audit_and_bumps_lastreset` |
| S5 | `MediaFiles.LastFailureResetAt` (state-store) | `ResetFailureBudget` | `TIMESTAMP NULL` | `FailureBudgetService.CountConsecutiveFailures` uses GREATEST() to ignore failures older than the reset | Same test |
| S6 | `TranscodeAttempts.MediaFileId NOT NULL` (state-store) | Every INSERT path | `BIGINT NOT NULL`, FK -> `MediaFiles.Id` | All downstream readers can JOIN without coalesce | `TestTranscodeAttemptsMediaFileIdNotNull` |
| S7 | `TranscodeAttempts.ProfileName non-null on failure` (state-store) | Every INSERT path | `TEXT non-null on failure rows`, literal `Remux`/`AudioFix` for non-Transcode | History Blocked list Worker column; aggregates by profile | `TestProfileNameOnFailureRows` |
| S8 | `POST /api/FailedJobs/ResetBulk` (wire) | Client -> Controller JSON envelope | body `{MediaFileIds: [int...], OperatorName: str}` -> `{ResetCount: int}` | Client: single call resets N files; server: single-TX INSERT audit + UPDATE | `TestFailureAccounting::test_bulk_reset_updates_all_supplied_ids` |
| S9 | dropped: per-series grouping endpoint (W7 dropped) | -- | -- | -- | -- |
| S10 | `AddJobToQueue.HasBudgetRemaining` (function-call) | Single-file admission | `MediaFileId -> bool (fresh per call)` | Refuse INSERT when False AND not ForceAdd | grep + code review |

## Status

ACTIVE -- shipped 2026-06-13 (commit pending). Cluster A of 3.

## Files

| File | Role |
|------|------|
| `Models/FailedJobRow.py` | Immutable dataclass for one row on the surface |
| `Models/FailureBudgetConfigModel.py` | Immutable dataclass for the single-row config |
| `Repositories/FailureBudgetConfigRepository.py` | DB-fresh Get + Update for the single-row config |
| `Repositories/FailedJobsRepository.py` | GetCappedJobs + CountCapped + ResetFailureBudget + ResetFailureBudgetBulk |
| `Services/FailureBudgetService.py` | HasBudgetRemaining + CountConsecutiveFailures (constructor-injected) |
| `FailedJobsController.py` | `POST /api/FailedJobs/ResetBulk` + `/api/FailureClasses` CRUD |
| `Core/Database/FailureBudgetPredicate.py` | The ONE SQL-fragment helper emitting the cap WHERE clause |
| `Templates/History.html` (Blocked section) + `Features/RecentTranscodes/RecentTranscodesRepository.GetBlockedFiles` | Operator surface |
| `Scripts/SQLScripts/AddFailureBudgetConfig.py` | Idempotent migration: FailureBudgetConfig + FailureBudgetResets + MediaFiles.LastFailureResetAt |
| `Scripts/SQLScripts/CleanupOrphanFailedAttempts.py` | One-shot orphan archive (CSV) + delete; idempotent |
| `Scripts/SQLScripts/SetTranscodeAttemptsMediaFileIdNotNull.py` | NOT NULL migration with precondition assert |
| `Tests/Contract/TestFailureAccounting.py` | 10 contract tests covering AC1-AC9 |

## See also

- `Features/QualityTesting/Disposition/RetryBudgetService.py` -- the VMAF-retry sibling this vertical mirrors.
- `Features/TranscodeQueue/TranscodeQueue.feature.md` C10 -- the claim-time cap requirement (this vertical implements it).
- `Features/TranscodeQueue/next-batch-per-drive.feature.md` C12 -- the Next-Batch exclusion requirement (this vertical implements it).
- `Features/TranscodeJob/TranscodeJob.feature.md` BUG-0061 line -- the INSERT-discipline + cleanup + NOT NULL requirement (this vertical implements it).
- `failure-accounting.flow.md` -- pipeline detail: stages + cross-stage seams.

## Cross-Vertical Contract

### Columns the FailureAccounting vertical WRITES

| Column | Written by |
|---|---|
| FailureBudgetResets row INSERT | FailedJobsRepository.ResetFailureBudget |
| MediaFiles.LastFailureResetAt | Same |

### Columns the FailureAccounting vertical READS from external tables

| Column | Read by | Owner |
|---|---|---|
| TranscodeAttempts.{Id, MediaFileId, Success, AttemptDate, ErrorMessage, AssignedProfile, WorkerName} | History Blocked list + cap predicate | TranscodeJob |
| MediaFiles.{Id, FilePath, LastFailureResetAt} | Cap query exclusion | FileScanning + this vertical |
| PostTranscodeGateConfig.MaxRequeueAttempts | Cap threshold | QualityTesting |

### Stable function entry points

| Class.method | External caller(s) |
|---|---|
| Core.Database.FailureBudgetPredicate.BuildCapPredicate(...) -> str (SQL fragment) | Every claim + recompute + Next-Batch query |
| FailedJobsRepository.ResetFailureBudget(MediaFileId) | `AddJobToQueue` ForceAdd auto-reset |
| FailedJobsRepository.ResetFailureBudgetBulk(MediaFileIds) | History Reset / Reset all |
| FailureBudgetService.HasExceededCap(MediaFileId) -> bool | Pre-claim check |

### HTTP API surface

| Method + URL | Purpose |
|---|---|
| GET /api/RecentTranscodes (`Data.Blocked`, `Data.BlockedTotal`) | Capped files for the History Blocked list |
| POST /api/FailedJobs/ResetBulk | Reset failure budget for one or more files |

### What is EXPLICITLY NOT a contract

- The SQL inside BuildCapPredicate -- single source; consumers append it via the helper
- The consecutive-failures-since-last-reset counting semantics may extend to include time-window filters
- Whether ResetFailureBudget writes a synthetic Success row -- today no, may change
- Internal class names (FailedJobsRepository, FailureBudgetService) -- may be split
