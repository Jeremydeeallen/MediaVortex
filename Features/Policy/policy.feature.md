# Policy

**Slug:** policy

## What It Does

Owns what a file should become. Policy is operator data with one home per fact: `StorageRoots` (default tier, default content class, genre source, review-before-replace), `GenreQualityTiers` (tier and class per genre), `TargetOverrides` (file or series tier), `Profiles` (one row per tier: label, quality-test switch, VMAF floor and held-frame acceptance), `LadderCells` (tier x class x source resolution x frame-rate class -> target resolution, kbps, ICQ, VMAF ceiling), `FrameRateClasses`, `EncoderSettings` (encoder x tier knobs), `AudioPolicyTracks` (per audio policy). The SQL VIEW `MediaFileTargets` joins them with the file's facts into one row per `MediaFiles` row; `TargetResolver` reads that row and returns a frozen `Target` or `Undecided(reason)`. Compliance verticals, queue admission, the command composer, the disposition decider and the placement hand-off take `Target` as an argument and read no policy table. `EncoderSelector` maps a worker's capability flags to its encoder. `MovieGenreSyncService` fills `MediaFiles.Genres` from Radarr at the end of each scan. Pipeline position: `transcode.flow.md` D13, ST4-ST9.

## Workflows

| # | User action | Surface element | Handler | Backing class.method |
|---|---|---|---|---|
| W1 | Resolve a file's target (internal; every recompute, admission, encode, disposition) | none | in-process | `Features/Policy/TargetResolver.Resolve(MediaFileId)` / `.ResolveMany(Ids)` -> `SELECT ... FROM MediaFileTargets` |
| W2 | Override a series' or a file's tier, see the resolved tier next to the control | `/Work/<bucket>` series dropdown; per-file control on `/Work` and `/Optimization` | `PUT /api/Policy/Override {StorageRootId, Scope, Key, QualityTier}`; `DELETE` same | `Features/Policy/TargetOverrideRepository.Upsert / Delete` -> `RecomputeForFiles` of the affected files |
| W3 | Edit a ladder cell | `/settings` Transcoding card, ladder grid per content class with a frame-rate-class tab | `PUT /api/Policy/LadderCells` | `Features/Policy/LadderCellRepository.Update` -> recompute of files in that cell |
| W4 | Edit an encoder's knobs for a tier | `/settings` Transcoding card, encoder settings grid per encoder | `GET` / `PUT /api/Policy/EncoderSettings` | `Features/Policy/EncoderSettingsController` -> `EncoderSettingsRepository.Update` (next encode reads it; no recompute needed). `GET /api/Policy/Tiers` lists the ladder tiers + library defaults for every tier picker (`TierLadderRepository.ListTierProfiles`) |
| W5 | Edit a tier's acceptance (label, quality test required, VMAF min/max, held-frame thresholds) | `/settings` Transcoding card, tier table | `PUT /api/Policy/Tiers` | `Features/Policy/TierAcceptanceRepository.Update` (next disposition reads it) |
| W6 | Edit a library's tier, class, genre source, review-before-replace; a genre's tier and class; frame-rate class boundaries | `/settings` Transcoding card, library table, genre table, frame-rate classes | `PUT /api/SystemSettings/LibraryTiers`, `PUT /api/SystemSettings/GenreTiers`, `PUT /api/Policy/FrameRateClasses` | `Features/Policy/LibraryPolicyRepository`, `GenreQualityTierRepository`, `FrameRateClassRepository` -> recompute of the affected library |

Rows W2-W6 are implemented by `target-policy-1d-gui`; W1 and the repositories by `target-policy-1a-tables` and `target-policy-1c-pipeline` (`ARCHITECTURE.md` `## Gap to Target`).

## Success Criteria

C1. **No stored target.** `MediaFiles` has no `AssignedProfile`, `AssignedProfileSource` or `KeepSource` column, nor does `MediaFilesArchive`; the production tree has no reference to them. Verify: `\d MediaFiles`; the grep in `transcode.flow.md` D13's program criteria returns 0.

C2. **One reader of policy.** Exactly one Python module per policy table reads it for a decision, and that module lives under `Features/Policy/`. Verify: `Tests/Contract/TestTargetAuthority.py` walks the tree for `FROM`/`JOIN` on each policy table outside `Features/Policy/` and finds none.

C3. **Judge and encode agree.** For any file, the tier the video ceiling is judged against equals the tier the encode command uses equals `MediaFileTargets.Tier`. An override changes both in one cascade. Verify: change a series override on `/Work`; `VideoCompliantReason` names the new tier and the next attempt's command carries that tier's `LadderCell` kbps, with no intermediate step.

C4. **Undecided is visible, not defaulted.** A file whose view row has a NULL input lands in `WorkBucket='Unclassified'` with the input named in a `<Dim>CompliantReason`; `AddJob` refuses it with that reason; no `Target` field is ever NULL. Verify: set a genre to two conflicting classes on a test file; the file appears on `/Work/Unclassified` with `ContentClassConflict`.

C5. **Every knob has one editor and one reader.** Every column of every policy table has a `/settings` (or `/Work`) control and a decision reader; the inventory's dead-column list is empty. Verify: `Tests/Contract/TestKnobInventory.py`.

C6. **Encoder knobs are rows.** The encode command for a worker is a pure function of `Target`, the `EncoderSettings(Encoder, Tier)` row and the label; no code dictionary overrides a knob. Verify: `grep -rn "NVENC_OVERRIDES\|QSV_OVERRIDES\|WorkerEncoderResolver\|CodecFlags" --include=*.py Features/ Core/` returns 0; golden argv test (`Tests/Contract/TestGoldenTvCommands.py`) byte-identical across phases.

C7. **Frame rate is part of the key.** Two files identical except for frame rate class resolve different `LadderCells` rows and different `TargetKbps`. Verify: `SELECT Tier, FrameRateClass, TargetKbps FROM MediaFileTargets WHERE MediaFileId IN (<30fps id>, <60fps id>)` shows two cells; the `high` cell is editable on `/settings`.

C8. **Policy edits take effect without restart.** A `/settings` ladder edit changes `VideoCompliantReason` on an affected file within one cascade; an encoder-settings edit shows in the next attempt's command. Verify: live on the farm server, one edit each, observed in SQL.

C9. **Compliance unchanged for TV and Movies.** The counts of `VideoCompliant` / `AudioCompliant` / `ContainerCompliant` per library equal the Phase 1a snapshot after every phase. Verify: `Tests/Contract/TestComplianceCountsUnchanged.py`.

C10. **The VMAF ceiling belongs to the ladder cell.** An encode is judged against the ceiling of the ladder cell it was encoded for (the attempt's tier, the file's content class, source resolution and frame-rate class): a mean VMAF above it rejects as `VmafAboveMax`, a blank ceiling never rejects, and there is no global ceiling. Seeded 2026-12-03: 2160p source cells 99, every other cell 96. A file with no cell for the attempt fails loud and the attempt stays `Pending`. Edited on `/settings` Transcoding card, "VMAF ceiling" grid. Verify: a 2160p `standard` encode scoring 97 replaces; the same score on a 1080p cell rejects; `SELECT SourceResolution, VmafMax, COUNT(*) FROM LadderCells GROUP BY 1, 2`.

C11. **One estimate of the space a Transcode frees.** Projected output = (target video kbps + the source's audio kbps, since a Transcode copies audio) x duration; Estimated Savings = source bytes minus projected output, positive when space is freed. Queue admission (the minimum-savings gate), queue priority and the `/Activity` Savings column all take it from `Features/Policy/SavingsEstimate.EstimateSavings` with the target kbps from the same encode-row lookup, so one file shows one number everywhere; a missing input is no estimate, never a default. The `/FileScanning` folder figure is a different concept, the "Historical shrink forecast". Verify: `Tests/Contract/TestSavingsEstimateOwner.py` (formula + no second implementation in the tree); for an in-flight Transcode, `/api/Activity/Snapshot` `EstimatedSavingsBytes` equals `EstimateSavings(...)` for the same file and profile.

C12. **A library can give low-frame-rate files their own tier.** A library may set "files at or below N fps use tier X" (`StorageRoots.LowFpsMaxFps` + `LowFpsQualityTier`, edited on `/settings` in the library table, both set or both blank). It sits between the genre tier and the library default: file override > series override > genre tier > low-fps tier > library default. A library without the rule is unaffected. Queueing at a chosen tier never encodes a file below its resolved tier: the chosen tier is a floor, raised to the file's tier when lower. Verify: xxx set to <= 25.5 fps -> Tier 7; `SELECT TierOrigin, Tier FROM MediaFileTargets WHERE MediaFileId = <a 24 fps xxx 4K file>` returns `library_low_fps` / 7, a 30 fps xxx file returns `library` / 6, a TV file is unchanged; queueing the 24 fps file at Tier 6 from `/Work` starts a Tier 7 attempt.

## Seams

| ID | Seam | Producer | Wire shape | Consumer expects | Verification |
|---|---|---|---|---|---|
| S1 | View -> resolver | `MediaFileTargets` (one row per `MediaFiles.Id`) | columns: `MediaFileId, StorageRootId, Tier INT, TierOrigin TEXT, ContentClass TEXT, ClassOrigin TEXT, FrameRateClass TEXT, SourceResolution TEXT, TargetResolution TEXT, TargetKbps INT, IcqQ INT NULL, QualityLabel TEXT, QualityTestRequired BOOL, VmafMin NUMERIC, VmafMax NUMERIC NULL, HeldFrameDetectionThreshold, HeldFrameP25Min, HeldFrameMeanMin, LiveActionP10Min NUMERIC, AudioPolicyId INT, OutputContainer TEXT, AcceptableContainersCsv TEXT, AcceptableAudioCodecsCsv TEXT, CeilingMultiplier NUMERIC, ReviewBeforeReplace BOOL, Undecided TEXT NULL` | `TargetResolver` builds `Target` only when `Undecided IS NULL`; every field non-optional | `TestTargetResolver` (fixture rows per origin and per missing input); `TestPipelineShape` asserts the view's CASE against `transcode.flow.md` D4 |
| S2 | Resolver -> verticals | `TargetResolver.ResolveMany(Ids)` inside `RecomputeForFiles` | `dict[MediaFileId -> Target | Undecided]` | `VideoVertical / AudioVertical / ContainerVertical .Evaluate(Facts, Target)` pure; `Undecided` -> NULL + reason | `TestComplianceCountsUnchanged`; per-vertical contract tests |
| S3 | Resolver -> composer | `TargetResolver.Resolve(Id)` + `EncoderSelector(Worker)` + `EncoderSettingsRepository.Get(Encoder, Tier)` | `Target`, `EncoderSettings` row, `Label` | `CommandComposer.Build(Facts, Target, EncoderSettings, Label)`; `VideoSlot` reads the row, `AudioSlot` the policy tracks, `ContainerSlot` `Target.OutputContainer` | `TestGoldenTvCommands` byte-identical argv |
| S4 | Resolver -> decider | `DispositionDispatcher` | `AttemptFacts` + `Target` | `PostTranscodeDispositionDecider.Decide` pure; table in `transcode.flow.md` ST7 | `TestPostTranscodeDisposition` table-driven |
| S5 | GUI -> policy tables | `/settings` and `/Work` controls (W2-W6) | JSON per route; one column family per control | repository UPSERT then `RecomputeForFiles` of affected files | round trip per type-distinct field (int, bool, numeric, text, NULL) on the farm server |
| S6 | Requeue -> override | `DispositionDispatcher` on `Requeue` | `TargetOverrides(file, Key=MediaFileId, QualityTier=Tier+1, SetBy='requeue:<AttemptId>')` | next `Resolve` returns the higher tier; `TierOrigin='file_override'` | `TestPostTranscodeDisposition` requeue case + one fleet smoke |
| S7 | Admission -> savings | `QueueManagementBusinessService.EvaluateQueueAdmission` | `EstimateSavings(MediaFiles.FileSize, MediaFiles.DurationMinutes, TierLadderRepository.GetEncodeRow(profile, file class, source res).TargetKbps, MediaFiles.AudioBitrateKbps)` | `SavingsEstimate.SavedMb` vs `QueueAdmissionConfig.MinTranscodeSavingsMB`; `None` -> `MissingEstimatePolicy` | `TestSavingsEstimateOwner`; before/after admission over Pending rows |
| S8 | Priority -> savings | `QueueManagementBusinessService.CalculatePriority` | same four inputs | `SavedMb` (floored at 0) drives the log score; `None` keeps the ranking fallback | `TestSavingsEstimateOwner` |
| S9 | Activity -> savings | `DashboardSnapshotService._BuildActiveJobs` (in-flight Transcode attempt) | same four inputs, profile = the attempt's `ProfileName` | `ActiveJobRow.EstimatedSavingsBytes = SavedBytes`, `None` when no estimate; Remux / AudioFix not estimated | `/api/Activity/Snapshot` equals `EstimateSavings(...)` for the same file |

## Status

W1 implemented by `target-policy-1a-tables` (2026-11-27): the tables, the view, `TargetResolver`, `EncoderSelector` and the repositories exist; no consumer reads `Target` yet. W2-W6 and the consumers land per `ARCHITECTURE.md` `## Gap to Target`. Until `target-policy-delete-stored`, the running encode and compliance code still reads the contracts in this directory's `Profiles.feature.md` and `profile-tier-ladder.feature.md`. `Target.IcqQ` and `Target.VmafMax` are `Optional` because NULL is a value there (no ICQ, no ceiling); the four held-frame thresholds are `Optional` until `target-policy-verification` seeds them; every other field is required and the resolver returns `Undecided(reason)` instead of a partial `Target`.

### Files

```
Features/Policy/TargetResolver.py             -- view row -> Target | Undecided (W1); ResolveMany for batches (S2)
Features/Policy/Target.py                     -- frozen Target + Undecided
Features/Policy/EncoderSelector.py            -- Workers.nvenccapable / qsvcapable -> encoder (S3)
Features/Policy/LadderCellRepository.py       -- LadderCells (W3)
Features/Policy/EncoderSettingsRepository.py  -- EncoderSettings (W4, S3); ToProfileOverrides is the row -> command-knob mapping (C6)
Features/Policy/EncoderSettingsController.py  -- GET/PUT /api/Policy/EncoderSettings, GET /api/Policy/Tiers (W4)
Features/Policy/TierAcceptanceRepository.py   -- Profiles acceptance columns (W5)
Features/Policy/TargetOverrideRepository.py   -- TargetOverrides (W2, S6)
Features/Policy/LibraryPolicyRepository.py    -- StorageRoots tier/class/genre source/review flag (W6)
Features/Policy/GenreQualityTierRepository.py -- GenreQualityTiers (W6)
Features/Policy/FrameRateClassRepository.py   -- FrameRateClasses (W6)
Features/Policy/MovieGenreSyncService.py      -- Radarr genres -> MediaFiles.Genres (ingest.flow.md ST3)
Scripts/SQLScripts/AddTargetPolicyTables_2026_11_27.py -- tables + VIEW MediaFileTargets + data migration
Scripts/Golden/SnapshotCompliance.py          -- writes Tests/Contract/Golden/compliance-counts.json (C9)
Tests/Contract/TestTargetAuthority.py         -- C2
Tests/Contract/TestTargetResolver.py          -- S1 (origins, Undecided reasons, high cell)
Tests/Contract/TestGoldenTvCommands.py        -- C6 / S3 (Tests/Contract/Golden/*.argv)
Tests/Contract/TestComplianceCountsUnchanged.py -- C9
Features/Policy/{ContentClassResolver,EffectiveProfile,EffectiveProfileResolver,EncoderKnobRepository,FileTierResolver,ProfileController,ProfileManagementViewModel,ProfileRepository,ProfileService,TierLadderRepository}.py, Models/ -- owned by Profiles.feature.md / profile-tier-ladder.feature.md / nvenc-*.feature.md in this directory until target-policy-delete-stored
```
