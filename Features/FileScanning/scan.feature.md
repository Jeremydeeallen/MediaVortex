# Scan

**Slug:** scan

## What It Does

Discovers media files under registered RootFolders. Writes MediaFiles rows (one per file) with `filesize` + `filemodificationtime` + `LastScannedDate`. Does NOT open files. Does NOT probe. Auto-chains to probe via shared column state (`Resolution IS NULL OR NeedsReprobe = TRUE`).

Pipeline stage `ST1..ST3` in `ingest.flow.md`. This feature owns the scan vertical's contract; the flow doc owns the cross-stage seams.

## Workflows

| # | User action | Surface element | Handler | Backing class.method |
|---|---|---|---|---|
| W1 | Enter a canonical path + hit Sync Path | `/Settings` Sync Path input + button | `POST /api/Sync/Path` | `Features/Sync/SyncPathController.SyncPath` |
| W2 | Click Scan Now on a RootFolder row | `/Settings` Registered Drives Scan Now button | `POST /api/RootFolders/<id>/ScanNow` | `Features/FileScanning/FileScanningController.ScanNow` (existing) |
| W3 | Toggle a RootFolder's ScanEnabled | `/Settings` Registered Drives switch | `PATCH /api/RootFolders/<id>` | `Features/FileScanning/FileScanningController.UpdateRootFolder` (existing) |
| W4 | View in-flight scans | `/Activity` Active Scans block | reads `/api/TeamStatus/Overview` | existing |
| W5 | View scan history | `/Operations` Recent Scans card | reads `/api/SQLQueries/GetRecentScanRuns` | existing |
| W6 | Stop a running scan | `/Activity` per-row Stop button | `POST /api/Scan/<JobId>/Stop` | existing (soft-stop via `ScanJobs.Status='Stopping'`) |

## Success Criteria

C1. **Scan discovers all media files under the requested subtree and INSERTs one MediaFiles row per new file.** Idempotent identity: `(StorageRootId, LOWER(RelativePath))` via `idx_mediafiles_storageroot_relpath_unique` (existing). Verifiable: seed empty subtree, add N files, run scan, `SELECT COUNT(*) FROM MediaFiles WHERE StorageRootId=? AND RelativePath LIKE ?%` returns N.

C2. **Unchanged file produces zero DB write.** ScanJob over a subtree where every file's `(filesize, filemodificationtime)` matches the DB row completes with `NewFiles=0, UpdatedFiles=0, DeletedFiles=0, SkippedFiles=N`. Contract: `TestScanIdempotence.py`.

C3. **Changed file (size or mtime differs) UPDATEs row + sets `NeedsReprobe = TRUE`.** ProbeWorker picks up on its next tick without any auto-chain plumbing. Contract test.

C4. **One SQL per RootFolder per scan tick.** `BatchFetchForRootFolder` returns all rows for the RootFolder in one SELECT; in-memory diff produces new/changed/deleted/renamed sets; batch write via `execute_values` INSERT/UPDATE + batch soft-delete. No per-file SQL. Contract asserts query log shape.

C5. **Rename detection preserves row identity.** When a file with `(filesize, filename)` matches a deleted row's `(filesize, filename)`, the row's `RelativePath` is UPDATED in place (not delete + insert). Preserves `Id`, `AssignedProfile`, `TranscodedByMediaVortex`, `IsCompliant`, probe metadata, `MediaFilesArchive` FK, `TranscodeAttempts` FK. Rename cap at `SystemSettings('MoveDetectionMaxFiles')` (default 100000). Contract: `TestScanRenameDetection.py`.

C6. **Genuine deletion removes MediaFiles row only.** `TranscodeAttempts` + `MediaFilesArchive` rows referencing the deleted MediaFileId persist (no FK CASCADE per `polymorphic-fk-no-cascade` memory). Contract test.

C7. **Full-library scan cycle over unchanged tree completes < 5 min.** Instrumented + measured on target hardware. Target: 20-min operator budget with margin.

C8. **RootFolders.TotalSizeGB = post-scan aggregate.** Single UPDATE from `SUM(MediaFiles.filesize) WHERE StorageRootId = ? AND RelativePath LIKE ?%`. Not pre-scan disk walk. Contract test.

C9. **Continuous scanner honors per-RootFolder ScanEnabled + per-worker ScanEnabled + PreferredWorkerName affinity.** Existing contract preserved from `ad-hoc-drive-scans.feature.md`.

C10. **Pre-scan path validation.** Before `PerformScan` claims, `_ToLocalPath(canonical)` + `LocalIsDir(local)` must succeed. Failure -> `ScanJobs.Status='Failed', ErrorMessage='Path not accessible: <canonical> -> <local>'`. Existing behavior preserved.

C11. **Scan never opens files.** Grep production scan code paths for `open(` on file objects: zero hits (dir handles from `os.scandir` OK). Contract test.

C12. **Sync Path GUI endpoint.** `POST /api/Sync/Path` `{CanonicalPath}` validates prefix against StorageRoots; on match, enqueues ScanJobs row scoped to that path; returns `{Success, ScanJobId}`. Contract test.

C13. **ContinuousScanService cadence unchanged.** Existing `ScanIntervalMinutes` (default 60) + per-worker alphabetical iteration + affinity filter preserved.

C14. **Concurrent scan on same rootfolder refused.** `StartScanning` rejects with `Error='ScanAlreadyRunning'` when partial UNIQUE index `sj_one_active_per_root` (existing) conflicts.

C15. **[BUG-0096] Genuine-deletion preserves attempt history via archival cascade.** `TranscodeAttempts.mediafileid` is nullable + FK `ON DELETE SET NULL` (matches `transcodefiles` archival pattern). BUG-0061's INSERT-time accountability requirement (every new attempt names a MediaFile) is enforced at the app layer, not at the schema layer -- see `Tests/Contract/TestTranscodeAttemptInsertRequiresMediaFileId.py`. Verifiable: seed one MediaFile with one TranscodeAttempt, delete the source file, run scan; ScanJob completes without error, the attempt row survives with `MediaFileId IS NULL`. Contract test: `TestTranscodeAttemptInsertRequiresMediaFileId.py`.

C16. **[BUG-0097] Scan preserves Unicode filenames end-to-end.** Filenames containing non-ASCII characters (e.g. U+200E LEFT-TO-RIGHT MARK, U+FF1F FULLWIDTH QUESTION MARK, other BMP chars) survive the scan write path without lossy ASCII coercion. Verifiable: seed a synthetic disk file with U+200E in its name, run scan, `SELECT FileName FROM MediaFiles WHERE Id = ?` returns the exact Unicode string emitted by `os.scandir` (no `?` replacement). Contract test: `TestScanUnicodeFilenamePreservation.py`.

C17. **[BUG-0098] Scan-time canonical existence checks route through worker translation.** `FileScanningBusinessService.GetCanonicalPathFromFilesystem` must resolve canonical prefixes (`Z:\`, `T:\`, `M:\`) to the worker's local mount before calling `LocalExists`. Match the pattern already used by sibling helper `_CanonicalExists` (same file, line 56) which routes through `Core.Path.PathFs.Exists` + `_CanonicalToPath` + `_GetWorker`. Verifiable: on a worker whose `WorkerShareMappings.LocalMountPrefix` differs from the canonical prefix (e.g. I9 maps `Z` canonical -> `X:\` local), `GetCanonicalPathFromFilesystem('Z:\\Videos')` returns the case-corrected path via the local mount and emits zero `Path does not exist, cannot get canonical case` warnings when the underlying local path exists. Contract test: `TestScanCanonicalCaseUsesWorkerMapping.py`.

C18. **An excluded directory is outside MediaVortex on every worker.** The `/settings` exclusion list holds canonical paths under a storage root (e.g. `X:\Videos\VR`; anything else is refused with 400). For every listed directory: (a) no worker's scan walks into it -- each scan resolves the list to that worker's own mount (`/mnt/xxx/Videos/VR` on Linux, `X:\Videos\VR` on the I9), so no new row appears for a file placed there; (b) every existing row under it lands in the `Excluded` bucket (`transcode.flow.md` D4) and leaves the queue if Pending; (c) queueing such a file is refused, even with ForceAdd. Removing the entry returns those rows to their normal bucket. Verifiable: `SELECT COUNT(*) FROM MediaFiles WHERE StorageRootId=3 AND RelativePath LIKE 'Videos/VR/%' AND WorkBucket <> 'Excluded'` returns 0 while `X:\Videos\VR` is listed; `POST /api/TranscodeQueue/AddJob` on such a file returns `Success=False`. Contract test: `TestExcludedDirectories.py`.

## Seams

Intra-feature seams. Cross-stage seams (scan -> probe, scan -> compliance) live in `ingest.flow.md` `## Seams`.

| ID | Seam | Producer | Wire shape | Consumer expects | Verification |
|---|---|---|---|---|---|
| S1 | Controller -> BusinessService | any entry-point controller (`SyncPathController` / `FileScanningController.ScanNow` / `ContinuousScanService`) | `StartScanning(canonicalpath, WorkerName)` | writes ScanJobs row, returns `{Success, JobId}` | contract test per entry |
| S2 | BusinessService -> Repository (batch fetch) | `PerformScan` | `BatchFetchForRootFolder(StorageRootId, RelativePathPrefix)` | returns `dict[RelativePath] -> (filesize, filemodificationtime)` | contract test |
| S3 | BusinessService -> Repository (batch write) | `PerformScan` after diff | `BatchUpsert(new + changed)` + `BatchSoftDelete(deleted)` | executes `execute_values` INSERT/UPDATE; sets `NeedsReprobe=TRUE` on changed | contract test |
| S4 | BusinessService -> RootFolder aggregate | post-scan | `UPDATE RootFolders SET TotalSizeGB = ...` via aggregate query | one UPDATE per RootFolder | contract test |
| S5 | ScanJobs heartbeat | `_StartProgressHeartbeat` | writes `Progress, ProcessedFiles, CurrentDirectory, LastUpdated` every 5s | `/Activity` polls | existing behavior preserved |

## What this feature does NOT own

- Probe: `Features/MediaProbe/probe.feature.md`
- Classifier: `Features/ContentClassifier/classifier.feature.md`
- Compliance recompute: cascade fires from probe/classifier per `.claude/rules/writer-owns-cascade.md`
- WorkBucket derivation: `Features/WorkBucket/work-bucket.flow.md`
- Sonarr/Radarr webhook: `Features/Ingest/ingest-webhook.feature.md`
- /Failures page: `Features/Failures/failures.feature.md`
- Per-RootFolder registration + ScanEnabled column: `Features/FileScanning/ad-hoc-drive-scans.feature.md`
- Shared scanner config (Scanners table): `Features/FileScanning/scanners.feature.md`

## Status

DRAFTED under directive `ingest-pipeline-kiss`. Code lands in IMPLEMENTING phase.
