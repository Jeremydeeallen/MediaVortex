# Flow: Failure Accounting

**Slug:** failure-accounting

## Entry Points

Three orthogonal entry points consume the cap predicate:

1. **Claim-time gate** -- `TranscodeQueueRepository.ClaimNextPendingTranscodeJob` / `ClaimNextPendingRemuxJob` / `QualityTestRepository.ClaimQualityTestJob`. Defense-in-depth at the worker boundary -- even if a Pending row slipped past the admission gate, the worker cannot claim it for an over-cap MediaFile.

2. **Admission-time gate** -- `QueueManagementBusinessService.AddSuggestionsToQueue` + `QueueAllMatching` + `NextTranscodeBatch` + `SmartPopulateQueue`. Primary gate: capped files never enter `TranscodeQueue` to begin with.

3. **Surface-time read** -- `FailedJobsRepository.GetCappedJobs` powers the Blocked section of `/History`; same predicate inverted (`>=` cap rather than `<` cap).

All three resolve `MaxEncodeFailures` through `FailureBudgetConfig` -- one row, operator-tunable via `/settings` (future enhancement); current default `3`.

## Stages

| ID | Stage | Code | What it does |
|---|---|---|---|
| ST1 | Encode finalize | `ProcessTranscodeQueueService.HandleJobFailure` + `Worker/AttemptRecordService.Create` + `ProcessTranscodeQueueService.CreateTranscodeAttempt` | Write `TranscodeAttempts(MediaFileId NOT NULL, ProfileName non-null, Success=FALSE, ErrorMessage, WorkerName)`. ProfileName resolves as `MediaFile.AssignedProfile OR Job.AssignedProfile OR JobMode` (JobMode is always populated from `Job.ProcessingMode`). MediaFileId sentinel `0` + WARN when the lookup fails (audit row preserved). `SaveTranscodeAttempt` raises `ValueError` if ProfileName is missing at INSERT (fail-loud; no sentinel). |
| ST1.5 | Classify (BUG-0095 C10) | `TranscodeJobRepository.UpdateTranscodeAttempt` -> `FailureClassifier.Classify(ErrorMessage)` (auto-invoked when Updates has Success=FALSE + ErrorMessage + no explicit FailureClass) | Single injection at the canonical UPDATE dispatcher covers ~20 caller sites. Classifier reads `FailureClasses` fresh per call (db-is-authority); returns the first Priority-ASC ClassName whose ErrorPattern (POSIX regex) matches; falls back to `'unclassified'` catch-all. Writes `TranscodeAttempts.FailureClass TEXT`. Classifier exceptions are LogException'd but do not block the UPDATE; degraded observability rather than lost failure record. |
| ST2 | Budget eval | `FailureBudgetService.HasBudgetRemaining(MediaFileId)` | Count consecutive `Success=FALSE` rows since `GREATEST(last Success=TRUE, MediaFiles.LastFailureResetAt)`. Compare against `FailureBudgetConfig.MaxEncodeFailures`. Returns bool. |
| ST3 | Cap-gated SQL | `Core/Database/FailureBudgetPredicate.BuildCapPredicate(MediaFileIdColumn)` | Returns a `(sql_fragment, params_tuple)` pair (params always empty). The fragment is a correlated subquery on `TranscodeAttempts` against the supplied column, with the cutoff GREATEST() and the `FailureBudgetConfig` lookup inlined. Consumers compose it into their existing WHERE clauses. |
| ST3.5 | Terminal gate SQL (BUG-0095 C11) | `Core/Database/TerminalFailurePredicate.BuildTerminalGate(MediaFileIdColumn)` (embedded alongside ST3) + `IsMediaFileTerminalBlocked` / `GetTerminalRemediation` (Python point-query for AddJobToQueue envelope) | Whitelisted `(sql_fragment, empty_params)` pair. Semantics: admits UNLESS latest post-`LastFailureResetAt` failing attempt's `FailureClass` has `FailureClasses.Terminal=TRUE`. Operator flips `Terminal` in `/settings` CRUD; next claim tick observes fresh (db-is-authority, no cache, no backfill). Every ST3 consumer (5 admission sites + 1 unified claim path) adds this fragment alongside `BuildCapPredicate`. `AddJobToQueue` uses the point-query to return `{Success:False, FailureClassTerminal:True, CanOverride:False, Remediation}` envelope BEFORE the ForceAdd budget-reset path -- Terminal supersedes ForceAdd. |
| ST4 | Surface render | `RecentTranscodesController.GetRecentTranscodes` -> `RecentTranscodesRepository.GetBlockedFiles` -> `FailedJobsRepository.GetCappedJobs` | Same logic as the cap predicate but inverted (>= cap) -- returns the file row with FileName, FilePath, StorageRootId, FailureCount, LastErrorMessage, LastAttemptDate, AssignedProfile, LastWorkerName, LastFailureResetAt, plus BUG-0095 C11 columns via LEFT JOIN `FailureClasses` on latest FailureClass: FailureClass + Terminal + Remediation. `GetBlockedFiles` shapes each row for display (canonical file path, one-line reason, Remediation only for Terminal). `/History` renders it above Recent Failures. |
| ST5 | Operator reset | `FailedJobsController.ResetFailureBudgetBulk` -> `FailedJobsRepository.ResetFailureBudgetBulk` (History Reset / Reset all); `FailedJobsRepository.ResetFailureBudget` (ForceAdd auto-reset) | Two writes: (a) `INSERT FailureBudgetResets(MediaFileId, OperatorName, PriorFailureCount, PriorFailureClass)`; (b) `UPDATE MediaFiles SET LastFailureResetAt = NOW() WHERE Id = MediaFileId`. Counter on next eval ignores anything before this timestamp; Terminal-gate predicate (ST3.5) also gates on the same `LastFailureResetAt` cutoff, so Reset clears both cap AND Terminal blocks atomically. `PriorFailureClass` captured for who-reset-what-terminal audit trail. |

## Seams

| ID | Transition | Producer (writer) | Wire shape | Consumer (reader) expects | Verification |
|---|---|---|---|---|---|
| S1 | `ST1 -> ST2` (failure written, eval-able) | TranscodeAttempts row | `(MediaFileId BIGINT NOT NULL, Success=FALSE, AttemptDate TIMESTAMP, ProfileName TEXT NOT NULL, WorkerName TEXT)` | `HasBudgetRemaining` counts the row | `TestFailureBudgetService::test_caps_at_max` |
| S2 | `ST2 -> ST3` (Python eval -> SQL fragment) | Python service call OR SQL helper | Both share the same semantic: "consecutive failures since cutoff < cap". The SQL helper inlines the cutoff via `GREATEST()`; the Python service uses two queries. | Every claim/admission/surface uses the SQL helper consistently | `TestBuildCapPredicate` + `TestPendingQueueRespectsCap` |
| S3 | `ST3 -> claim/admission` (cap-gated SQL) | `BuildCapPredicate` | `(sql_fragment: str, params: tuple = ())` | 7 surfaces inline the fragment in their WHERE: claim x3 + Next-Batch x1 + SmartPopulate x1 + AddSuggestions x1 + QueueAllMatching x1 | Live AC6 end-to-end (synthetic over-cap MediaFileId excluded from each surface) |
| S4 | `ST4 surface` (read) | `RecentTranscodesRepository.GetBlockedFiles` over `FailedJobsRepository.GetCappedJobs` | `/api/RecentTranscodes` `Data.Blocked: [{MediaFileId, FinishedAt, WorkerName, FailureCount, File, FailureClass, Remediation, Reason, ErrorMessage}]` + `Data.BlockedTotal: int` | `Templates/History.html` Blocked table; nav badge reads `CountCapped` via `/api/Activity/NavBadges` `FailedJobsCount` | `curl /api/RecentTranscodes` |
| S5 | `ST5 reset` (state-store) | `ResetFailureBudget` | Two atomic writes: `FailureBudgetResets(..., PriorFailureClass)` audit + `MediaFiles.LastFailureResetAt` bump | Next eval (ST2/ST3/ST3.5) treats failures older than `LastFailureResetAt` as not counting; Terminal block clears atomically with cap block | `TestFailedJobsRepository::test_reset_writes_audit_and_bumps_lastreset` + `TestFailureClassTerminal::test_d_reset_clears_block_and_writes_audit` |
| S6 | `ST1 -> ST1.5` (attempt row -> FailureClass column) | `UpdateTranscodeAttempt` dispatcher auto-invokes `FailureClassifier.Classify(ErrorMessage)` when `Updates.Success is False and Updates.ErrorMessage and Updates.FailureClass is None` | `TranscodeAttempts.FailureClass TEXT NULL` populated with FailureClasses.ClassName (or 'unclassified'); single writer at repository layer | `TestFailureClassifier` 15 cases (every seed regex + first-match-wins + unclassified fallback) + `TestFailureClassTerminal::test_a_classifier_populates_failureclass_at_update` |
| S7 | `ST3.5 -> claim/admission` (Terminal-gated SQL) | `BuildTerminalGate` (SQL fragment) + `IsMediaFileTerminalBlocked` / `GetTerminalRemediation` (Python point-query) | 6 sites inline the fragment alongside `BuildCapPredicate`: `TranscodeQueueRepository.ClaimNextPendingJob` + 5 admission sites in `QueueManagementBusinessService`; `AddJobToQueue` uses point-query for the `{FailureClassTerminal, Remediation, CanOverride=False}` envelope | `TestTerminalFailurePredicate` (5 tests: fragment shape + column whitelist + injection refuse + SQL embed + point-query) + `TestFailureClassTerminal::test_c_addjobtoqueue_returns_terminal_envelope` |

## Failure Modes

| Failure | Symptom | Resolution |
|---|---|---|
| Operator forgets to reset, fleet drains the queue | Capped files do not re-enter the queue; History blocked badge stays high | Operator hits Reset on `/History` OR adjusts `FailureBudgetConfig.MaxEncodeFailures` via `/settings` |
| Producer cannot resolve `MediaFileId` on a TranscodeAttempts INSERT | `MediaFileId=0` sentinel + WARN log `TranscodeAttempts INSERT could not resolve MediaFileId; using sentinel 0 ... see failure-accounting.C5` | Grep logs for `using sentinel 0`; fix the producer's `Job.MediaFileId` -- the audit row was preserved |
| Operator wants to bulk-reset | Many files blocked at once | "Reset all" on the History Blocked section resets every listed file in one call (`ResetFailureBudgetBulk`) |
| `FailureBudgetConfig` table missing | `BuildCapPredicate` SQL falls back to default `3` via `COALESCE` | Run `Scripts/SQLScripts/AddFailureBudgetConfig.py` |
| Operator `AddJobToQueue(ForceAdd=True)` on a cap-hit MediaFile | Was: row lands Pending; claim `BuildCapPredicate` refuses forever; silent stall. Now: `AddJobToQueue` auto-calls `FailedJobsRepository.ResetFailureBudget(MediaFileId, 'ForceAdd')` before INSERT so the counter resets and the claim proceeds. Audit row records the auto-reset with `OperatorName='ForceAdd'`. | By design; log line `ForceAdd auto-reset failure budget for ...` records it |

## Out of Scope

- **VMAF retries** -- owned by `Features/QualityTesting/Disposition/RetryBudgetService`. Sibling service; this vertical is the encode-failure counterpart.
- **Cap-tuning UI** -- operator can adjust `MaxEncodeFailures` via SQL or a future `/settings` card; not in this directive.
- **Time-based reset window (`ResetWindowDays`)** -- column reserved (NULL default), behavior unwired; not in this directive's gate logic. Future enhancement.

## Code anchors

| Code | Anchor |
|---|---|
| `Features/FailureAccounting/Services/FailureBudgetService.py:HasBudgetRemaining` | `# see failure-accounting.ST2` |
| `Features/FailureAccounting/Services/FailureBudgetService.py:CountConsecutiveFailures` | `# see failure-accounting.ST2` |
| `Core/Database/FailureBudgetPredicate.py:BuildCapPredicate` | `# see failure-accounting.ST3` |
| `Features/FailureAccounting/Repositories/FailedJobsRepository.py:GetCappedJobs` | `# see failure-accounting.ST4` |
| `Features/FailureAccounting/Repositories/FailedJobsRepository.py:ResetFailureBudget` | `# see failure-accounting.ST5` |
