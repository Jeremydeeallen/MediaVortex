# Glossary

**Purpose:** Single-source-of-truth terminology across MediaVortex. Every entry names an authoritative source (feature doc, flow doc, rule, standards row, or code path). Deprecated terms carry a replacement pointer. Four buckets: **Project vocabulary**, **Media / encoding**, **Job model**, **Infrastructure**.

**Not here:** implementation detail (belongs in feature/flow docs) and phase/rule specifics (belongs in `.claude/standards/index.md` and `.claude/rules/`).

## Project vocabulary

- **Anchor** -- one-line inline pointer `# see <slug>.<W|S|C|ST><N>` above a `def` / `class`. Enables R1 partial-Read acceptance of a flow doc. Source: `CLAUDE.md` Reading order; `.claude/rules/flow-docs.md`.
- **CEO mode** -- operator sets outcome-level acceptance criteria; Claude owns design + implementation + delivery judgment; escalates only for irreversible operations, criteria ambiguity, missing domain data, scope conflict, or schedule risk. Source: `.claude/rules/ceo-mode.md`.
- **Compliance booleans** -- per-domain per-file `*Compliant` booleans (AudioNormalization / VideoEncoding / ContainerFormat). Feed the GENERATED `MediaFiles.WorkBucket`. Written only by owning vertical. Source: `ARCHITECTURE.md#database-invariants`.
- **Directive** -- transient CEO ask; owns outcome + criteria + plan + in-flight state. Lives at `.claude/directive.md`; closed at `.claude/directives/closed/YYYY-MM-DD-<slug>.md`. Not a contract. Source: `.claude/rules/doc-layering.md`.
- **Feature doc** -- durable contract for one vertical; colocated `*.feature.md`. Owns Workflows + Success Criteria + intra-feature Seams. IDs `W<N>` / `C<N>` / `S<N>` stable. Source: `.claude/rules/feature-docs.md`.
- **Flow doc** -- durable contract for one pipeline; colocated `*.flow.md`. Nav hub for pipeline-shaped code. Owns Stages + cross-stage Seams. IDs `ST<N>` / `S<N>` stable. Source: `.claude/rules/flow-docs.md`.
- **Phase** -- directive state in `NEEDS_STANDARDS_REVIEW -> NEEDS_PLAN -> NEEDS_DOC_PREREAD -> IMPLEMENTING -> VERIFYING -> DELIVERING`. Gates tool access. Source: `.claude/standards/index.md`.
- **Promotions** -- `### Promotions` rows in a directive: durable content moved from directive into a `*.feature.md` / `*.flow.md`. Required non-empty at DELIVERING. Source: `.claude/rules/doc-layering.md`.
- **R-rule** -- numbered mechanical content rule (`R1`..`R19`); each hooks a function in `.claude/hooks/pre-edit-standards.ps1`. Source: `.claude/standards/index.md`.
- **Seam** -- directional boundary between components (function-call, wire-format, state-store, UI, process). Enumerated before IMPLEMENTING; round-tripped at VERIFYING. Source: `.claude/rules/seam-verification.md`.
- **Slug** -- top-level addressing primitive for docs + directives. Lowercase filename without `.feature.md` / `.flow.md` extension. R16-enforced in first 15 lines of every feature/flow doc. Source: `.claude/rules/feature-docs.md`, `.claude/rules/flow-docs.md`.
- **Standards index** -- mechanically enforced phase-gate + R-rule table. Authoritative for what the hook refuses. Source: `.claude/standards/index.md`.
- **Task-delegation mode** -- fallback when directive is empty AND `.claude/.task-delegation-on` present; scope-discipline task contracts replace directive scope. Operator-only toggle. Source: `.claude/rules/ceo-mode.md`.
- **Vertical** -- one feature-scoped module in `Features/<Name>/`. Owns one bounded concern + its `*.feature.md`. Source: `ARCHITECTURE.md#vertical-roster`.
- **WorkBucket** -- GENERATED column on `MediaFiles`; classifies file into one of a fixed set of work categories (compliant / audio-fix / etc.) via CASE over the compliance booleans. Postgres refuses direct writes. Source: `ARCHITECTURE.md#database-invariants`; `Features/WorkBucket/work-bucket.flow.md`.

## Media / encoding

- **AudioFix** -- job label (the Audio stage): copy video, re-encode audio adding the Dialog Boost track. Also the name of the bucket that feeds it. Source: `transcode.flow.md` D2, D4.
- **BypassReplace** -- **deprecated** Disposition value. Retired by `transcode-flow-canonical` C6. Replacement: real verify + `Replace` / `Reject` / `Requeue`. Source: `transcode-flow-canonical` C6.
- **Checksum verify** -- StreamCopy strategy's verification method: video stream bit-identical between source and output. Emits `Vmaf=100.0` with `Method=Checksum`. Source: `transcode.flow.md` ST8 Strategy Verify.
- **Container-only fix** -- the `Remux` job label. Rewraps into mp4 without re-encoding video. Source: `transcode.flow.md` D2.
- **Demucs pre-pass** -- ML source separation to isolate dialog before Dialog Boost track emit. Source: `Features/AudioNormalization/audio-normalization.flow.md`.
- **Dialog Boost** -- forced-stereo Track 1 with dialog isolated + emphasized. `Track 1.disposition.default=1`; Track 0 (original) `default=0`. Source: `Features/AudioNormalization/`; audio-dialog-boost-real closed directive.
- **Disposition** -- verify outcome per `TranscodeAttempts` row: `Replace` / `Hold` / `Requeue` / `Reject`, with `Pending` while VMAF is awaited. See BypassReplace (deprecated). Source: `transcode.flow.md` ST7 decision table, ST9 ACTION.
- **EBUR128** -- FFmpeg loudness measurement filter. `Summary:` block is the only reliable parse anchor (silence-floor progress lines otherwise leak). Source: memory `feedback_ebur128_parser_anchor`.
- **FFmpeg / FFprobe** -- transcoder + prober binaries. FFprobe reads metadata; FFmpeg produces output. Source: `ARCHITECTURE.md#topology`.
- **Genre tier** -- the quality tier set per Radarr genre on `/settings` (`GenreQualityTiers`); a movie takes the highest tier among its genres, and a genre set to "Library default" uses the library default tier. Source: `transcode.flow.md` D4, D13; `Features/Policy/policy.feature.md`.
- **Content class** -- `live_action` or `animation`; with the tier, the source resolution and the frame-rate class it picks a file's `LadderCell`. Resolved at read by `MediaFileTargets`: the single explicit class among the file's genres, else the library's default class; two different explicit genre classes make the file `Undecided`. Never stored on `MediaFiles`, never defaulted in code. Source: `transcode.flow.md` D13; `Features/Policy/policy.feature.md`.
- **EncoderSettings** -- table of encoder knobs keyed `(Encoder, QualityTier)`: preset, tune, multipass, rate control, maxrate/bufsize multipliers, AQ, pixel format, GOP, lookahead, B-frames, QSV extras. The worker's encoder comes from its capability flags (`EncoderSelector`); the row is read by the video slot, never decided in code. Source: `Features/Policy/policy.feature.md`.
- **FrameRateClass** -- row of `FrameRateClasses(Name, MaxFps)`; a file's class is the first row with `FrameRate <= MaxFps` ordered by MaxFps (`standard` 30, `high` 120). Part of the `LadderCell` key. Source: `transcode.flow.md` D13.
- **Hold** -- Disposition: the staged output is kept and the operator resolves it to Replace or Reject on `/QualityTesting`. Reached when the library has `ReviewBeforeReplace` or VMAF is above `VmafMax`. Exempt from every cleanup sweeper. Source: `transcode.flow.md` ST7, ST9.
- **LadderCell** -- row of `LadderCells(QualityTier, ContentClass, SourceResolution, FrameRateClass) -> TargetResolution, TargetKbps, IcqQ`. The one place a bitrate target lives; the video ceiling, admission and the encode command all read the file's cell through `Target`. Edited on `/settings` ladder grid. Source: `transcode.flow.md` D4, D13.
- **Library default tier** -- quality tier set per library on `/settings` (`StorageRoots.DefaultQualityTier NOT NULL`). Every library is tiered; the file's tier is this unless a genre tier or an override says otherwise. Source: `transcode.flow.md` D13.
- **Linear loudnorm** -- audio loudness normalization mode preserved by `linear-loudnorm.feature.md`. Enforcement: `Tests/Contract/TestLinearLoudnormEnforcement.py`. Source: `Features/AudioNormalization/linear-loudnorm.feature.md`.
- **LUFS** -- Loudness Units relative to Full Scale. Track 0 integrated LUFS target read from `TargetIntegratedLufs`. Source: `Features/AudioNormalization/`.
- **NVENC** -- NVIDIA hardware encoder. Gated by `Workers.nvenccapable` flag. Post-deploy capability probe, not startup-time. Source: memory `feedback_deploy_time_capability_probe`.
- **Plan** -- per-job encode plan `{VideoOp, AudioOp, SubtitleOp, ContainerOp}`, read from the job label alone (`PlanFactory.FromProcessingMode`). Orchestration is Plan-blind. Source: `transcode.flow.md` D2.
- **Probe** -- FFprobe pass at ST3 that fills `MediaFiles.Resolution` + audio/subtitle stream metadata. Source: `transcode.flow.md` ST3.
- **Profile** -- one row per quality tier in `Profiles` (`QualityTier UNIQUE`): label, `QualityTestRequired`, `VmafMin`, held-frame and live-action acceptance thresholds. The tier's acceptance recipe; bitrates and the VMAF ceiling live in `LadderCell`, encoder knobs in `EncoderSettings`. Source: `Features/Policy/policy.feature.md`.
- **Profile assignment** -- **deprecated** operation (writing `MediaFiles.AssignedProfile` by classifier, series, folder or queue). Replacement: a file's tier is resolved by `MediaFileTargets`; an operator choice is a `TargetOverride`. Source: `transcode.flow.md` D13.
- **AssignedProfile** -- **deprecated** `MediaFiles` column (stored target with four writers). Replacement: `MediaFileTargets.Tier` + `TierOrigin`. Source: `transcode.flow.md` D13.
- **Classifier** -- **deprecated** vertical (`ContentClassificationRules` walk at probe time). Replacement: none; every library is tiered, overrides are rows. Source: `ARCHITECTURE.md#vertical-roster`.
- **Quality tier** -- one of five encode levels (1 Efficient .. 5 Reference). The file's tier = `COALESCE(file override, series override, MAX(genre tier), library tier)`; judge and encode both read it. Source: `transcode.flow.md` D13.
- **Target** -- frozen value returned by `TargetResolver` from one `MediaFileTargets` row: tier and its origin, content class, frame-rate class, ladder cell (target resolution, kbps), acceptance thresholds, audio policy, output container, ceiling multiplier, review flag. All fields non-optional; otherwise `Undecided(reason)`. Source: `transcode.flow.md` D13; `Features/Policy/policy.feature.md`.
- **TargetOverride** -- row of `TargetOverrides(StorageRootId, Scope series|file, Key, QualityTier, SetBy)`; precedence file > series > genre > library. Written by `/Work` controls and by a Requeue escalation (`SetBy='requeue:<AttemptId>'`). Source: `transcode.flow.md` D13, ST9.
- **Undecided** -- `TargetResolver` result when a view input is missing (ladder cell, frame-rate class, genres in a genre-tiered library, conflicting genre classes). Stored as a NULL compliance boolean with the reason; the file is `Unclassified`; admission refuses it. Source: `transcode.flow.md` D13; `ARCHITECTURE.md#database-invariants`.
- **Quick** -- **deprecated** job label. No replacement; the three labels are `Transcode` / `Remux` / `AudioFix`. Source: `transcode.flow.md` D2.
- **Reencode** -- Strategy that produces a new encoded video stream. Verify method: VMAF. Source: `transcode.flow.md` ST5 Strategy variants; `Features/TranscodeJob/Worker/Strategies/`.
- **Remux** -- job label: copy video, copy audio, write mp4 (container change only). Runs through the same pipeline as the other labels (`transcode.flow.md`); not a separate job type. Source: `transcode.flow.md` D2.
- **StreamCopy** -- Strategy that copies streams without re-encoding. Verify method: checksum. Source: `transcode.flow.md` ST5; `Features/TranscodeJob/Worker/Strategies/`.
- **SubtitleFix** -- **deprecated** job label. Replacement: `Remux` (every stage converts subtitles to mov_text; the `/Optimization` subtitle-fix action queues a `Remux` job). Source: `transcode.flow.md` D2.
- **Transcode** -- **ambiguous** term: (a) umbrella name for the whole FFmpeg-driven job type (see `TranscodeQueue`, `TranscodeJob`, `TranscodeAttempts`); (b) the job label that re-encodes video and copies audio untouched. Umbrella rename to `MediaJob*` filed at `IDEAS.md`. Source: `transcode.flow.md` D2; `IDEAS.md`.
- **VMAF** -- Netflix perceptual quality score (0-100). Reencode strategy's verify method. `Target.VmafMin` (per tier, `Profiles`) and `VmafMax` (per ladder cell, `LadderCells`; NULL = no ceiling) gate Replace / Requeue / Hold. Source: `transcode.flow.md` ST7.
- **Verify** -- Strategy hook at ST8. Reencode -> VMAF; StreamCopy -> checksum. Both write `Vmaf` column semantically (checksum path writes 100.0 on match). Source: `transcode.flow.md` ST8; `transcode-flow-canonical` Engineering Calls.

## Job model

- **AddJobToQueue** -- canonical admission entry point on `TranscodeQueue`. All producers (web GUI, scanner, requeue, canary, smoke) converge here. Source: `Features/TranscodeQueue/QueueManagementBusinessService.py`; `transcode-flow-canonical` C2.
- **BuildClaimPredicate** -- single-source SQL fragment emitter for worker-capability gates. All `Claim*` queries route through it. Whitelist-guarded against SQL injection. Source: `Core/Database/WorkerCapabilityPredicate.py`; `.claude/rules/db-is-authority.md`; R10.
- **Claim** -- worker's read + atomic status-transition on a queue row. Every `Claim*` function uses `BuildClaimPredicate`. Source: `.claude/rules/db-is-authority.md`.
- **Force add** -- `TranscodeQueue.AddJobToQueue(ForceAdd=True)` bypasses "already exists" skip. Contract: returns `Success=True, Skipped=False` on insert. BUG-0078 fix. Source: `transcode-flow-canonical` C2.
- **Job type** -- three FFmpeg-driven types (`Transcode` / `QualityTest` / `Scan`); each maps to one `Workers.<Capability>Enabled` flag + one `*.flow.md`. New job type requires distinct capability flag. Source: `ARCHITECTURE.md#job-types`.
- **JobProcessor** -- Template Method base class for worker execution. Owns orchestration; hooks (`Encode` / `Verify`) delegated to Strategy. Source: `Features/TranscodeJob/Worker/JobProcessor.py`; `Features/TranscodeJob/Worker/Strategies/`.
- **Post-transcode gate** -- VMAF / savings disposition gate after ST8 Verify. Configured in `PostTranscodeGateConfig`. Not bypassable per C6. Source: `Features/QualityTesting/`.
- **ProcessingMode** -- the job label column on `TranscodeQueue` (`Transcode` / `Remux` / `AudioFix`). The label alone decides the ffmpeg command. Source: `transcode.flow.md` D2; `Features/TranscodeJob/ProcessingModeMetadata.py`.
- **QualityTest** -- non-encode job type: re-runs verify against existing attempt. Capability `QualityTestEnabled`. Source: `ARCHITECTURE.md#job-types`.
- **Requeue** -- Disposition value that inserts a new `TranscodeQueue` row via `AddJobToQueue`. BUG-0079 fix. Source: `transcode-flow-canonical` C6.
- **Scan** -- job type: walk storage roots + FFprobe. Capability `ScanEnabled`. Source: `ARCHITECTURE.md#job-types`.
- **Strategy** -- per-job-label hook implementation. Registered in `JobProcessorRegistry`. Owns `Encode()` + `Verify()`; nothing else. Source: `Features/TranscodeJob/Worker/Strategies/`.
- **TranscodeAttempts** -- one row per completed attempt. Shared output shape. Every strategy populates `AudioPolicyResolved` / `AudioPolicyJson` / `AudioTracksEmittedJson` / `Vmaf` / `Disposition`. Column `ffpmpegcommand` (double `p`) is a known typo. Source: `CLAUDE.md#database`; `transcode-flow-canonical` C5.
- **TranscodeJob** -- vertical that runs claimed jobs. Owns JobProcessor + Strategies. Source: `Features/TranscodeJob/`.
- **TranscodeQueue** -- one row per pending job. Populated by all admission producers. Consumed by JobProcessor via `ClaimNextPendingJob`. Source: `Features/TranscodeQueue/`.

## Infrastructure

- **CT 203** -- Proxmox LXC container hosting PostgreSQL 16 at `10.0.0.15:5432`. DB / user / password all `mediavortex`. Source: `CLAUDE.md#database`.
- **CT 218 (Larry)** -- Proxmox LXC container hosting 4 systemd `mediavortex-worker@N.service` instances. `ssh root@larry "pct exec 218 -- systemctl status mediavortex-worker@N.service"`.
- **DatabaseService** -- `Core/Database/DatabaseService.py`. `ExecuteQuery` for SELECT (returns `list[CaseInsensitiveDict]`); `ExecuteNonQuery` for INSERT/UPDATE/DELETE (auto-commits). Source: `CLAUDE.md#key-patterns`.
- **I9** -- dev workstation. Reads `C:\Code\MediaVortex` source tree directly on restart -- no redeploy. Owns full WebService/WorkerService start/stop/restart authority per operator. Source: memory `feedback_i9_worker_is_active_codebase`, `feedback_user_starts_webservice`.
- **Jellyfin** -- downstream media server. Post-replace notification via `/Library/Media/Updated` (204 = queued; ~60s coalescing window). Source: memory `reference_jellyfin_notify_api`.
- **LocalPath** -- `Core/Path/LocalPath` module. Shape-agnostic path ops (`LocalExists`, `LocalBasename`, `LocalDirname`, `LocalJoin`, `LocalSplitExt`, `LocalIsFile`, `LocalIsDir`, `LocalGetSize`, `LocalGetMTime`). R6 refuses `os.path.*` on path-named variables. Source: `CLAUDE.md#key-patterns`; R6.
- **LoggingService** -- `Core/Logging/LoggingService`. `LogInfo(msg, ClassName, MethodName)` / `LogException(msg, exception, ClassName, MethodName)`. Source: `CLAUDE.md#key-patterns`.
- **MEDIAVORTEX_DB_HOST** -- env var for DB host override (defaults to localhost on user level). Source: `CLAUDE.md#database`.
- **NFS** -- protocol for Linux worker containers reading media storage. Microsoft NFS client against Linux nfsd is unreliable -- I9 uses SMB instead. Source: memory `feedback_ms_nfs_client_unreliable`, `project_worker_mount_split`.
- **PathStorage** -- `Core/Path` module. Canonical (DB-stored) vs local (host-specific) path decision. Source: `CLAUDE.md#key-patterns`; `.claude/rules/data-integrity.md`.
- **PostgreSQL 16** -- authoritative data store on CT 203. Encoding UTF-8 mandatory (`LC_COLLATE='en_US.UTF-8'`, `LC_CTYPE='en_US.UTF-8'`, `TEMPLATE=template0`). Source: `CLAUDE.md#database`.
- **ScheduleWakeup / ServiceLifecycleManager** -- `ServiceLifecycleManager` in `StartMediaVortex.py` orchestrates service start/stop. Source: `CLAUDE.md#two-microservices`.
- **SMB** -- protocol I9 uses for media storage. Stable on Windows against the media share. Source: memory `project_worker_mount_split`.
- **StorageRoot** -- named media root path stored in DB; `MediaFiles.RelativePath` is relative to a `StorageRootId`. Source: `Core/Path`.
- **StuckJobDetection** -- watchdog service that freezes stuck jobs. Freeze marks attempt `Success=FALSE` per BUG-0075 fix. Source: `Features/ServiceControl/StuckJobDetectionService.py`.
- **venv** -- Python virtual env at `venv/` repo root. `WebService/venv/` is a separate env with its own installed set. Source: `.claude/rules/python-environment.md`; memory `feedback_webservice_venv_drift`.
- **WebService** -- Flask on port 5000. UI + admission API. No transcoding work. Source: `ARCHITECTURE.md#topology`.
- **WorkerService** -- unified worker process. Reads `Workers.<Capability>Enabled` flags per row to determine which claim queries to run. Source: `ARCHITECTURE.md#topology`.
- **Workers** -- DB table; one row per worker; per-worker capability flags (`TranscodeEnabled` / `QualityTestEnabled` / `ScanEnabled` / `RemuxEnabled` -- last deprecated), `Status`, `nvenccapable`. Source: `.claude/rules/db-is-authority.md`.
