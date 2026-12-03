# Flow: replace the highest-bitrate xxx files at our 4K tier

**Written:** 2026-12-02. Operator ask: find the highest-bitrate xxx video, transcode it to our 4K target, normalize audio a little quieter; prove it on a copy-backed test with a harness; then make the GUI line the whole thing up so the highest-bitrate files are easy to fix.

This document is the operator-facing flow as it works today, what the harness proves, which program phase closes each gap, and the GUI target. The pipeline contract stays in `transcode.flow.md`; nothing here restates a stage.

## 1. The flow today (manual, legacy path)

| Step | Where | What happens | Today's limit |
|---|---|---|---|
| F1 Find | `/SQLQueries`: `SELECT Id, FileName, VideoBitrateKbps, Resolution, FrameRate FROM MediaFiles WHERE StorageRootId=3 ORDER BY VideoBitrateKbps DESC LIMIT 20` | Top files by video bitrate | `/Work` sorts by GB, file count, name; no bitrate sort |
| F2 Choose tier | `/Work/Transcode`, Source = xxx, expand the series, series dropdown | Writes `SeriesProfiles` (legacy); tier 1 downscales 2160p to 720p, tiers 2-5 keep 2160p | Legacy ladder is frame-rate blind: 4K tier 2 = 5,500 kbps, tier 3 = 8,000, tier 4 = 11,000 regardless of fps. `MediaFileTargets` already knows the `high` cell (tier 2 = 8,250, tier 3 = 12,000) but nothing reads it until 1c |
| F3 Queue | per-row Queue button, or `POST /api/TranscodeQueue/AddJob {MediaFileId, ProfileId, Priority}` | `TranscodeQueue` row; dot (NVENC) or wakko (QSV) claims | `QualityTier` on the API is dropped (BUG-0124); pass `ProfileId` |
| F4 Encode | ST6 on the worker | AV1 at the tier's kbps, 2160p kept | |
| F5 Gate | ST7/ST8 VMAF | 90 <= VMAF <= 96 replaces; below rejects; above rejects as `VmafAboveMax` | No `Hold`: a pass REPLACES the source and deletes it (BUG-0125 `KeepSource` dead). Rejected `.ip` stays on the share |
| F6 Place + hand-off | ST9 | New `-mv.mp4`, re-probe, cascade; the file lands in `AudioFix` and is queued automatically | |
| F7 Audio | ST6 `AudioFix` | Two tracks per language: Original at -23 LUFS (source LRA kept), Dialog Boost at -14 LUFS / LRA 9, Dialog Boost flagged default | Integrated target is global (`/Admin/Compliance` Audio Rules); no per-library knob. "A little quieter" for xxx only = not expressible. The default track is the LOUDER one |
| F8 Judge | TV | Operator listens and looks | |

## 2. Harness (`py Scripts/Harness/ReplaceFlowHarness.py run <MediaFileId> --profile-id <id>`)

Runs on I9 against the farm server (`http://10.0.0.49:5000`) and the share mounts. No DB write; the only pipeline input is the production AddJob API.

| Step | Proves | Evidence written to `D:\MediaVortexBackup\<MediaFileId>\` |
|---|---|---|
| H1 Preflight | row exists, no in-flight attempt, a transcode worker is Online | `manifest.json` (MediaFiles row snapshot) |
| H2 Backup | byte-identical copy on a non-scanned drive | `<original filename>` + sha256 of source and copy in `manifest.json` |
| H3 Enqueue | admission accepts (or the refusal reason) | AddJob response in `manifest.json` |
| H4 Wait | F4-F7 run to completion (Transcode attempt replaced, AudioFix attempt replaced) or stop at the first terminal state | polled attempt rows |
| H5 Compare | size, video bitrate, codec, resolution, fps, VMAF, disposition, wall time; per audio track: codec, channels, kbps, default flag, integrated LUFS, LRA, true peak (ffmpeg `ebur128` on backup and output) | `report.json`, table on stdout |

Restore (manual, printed by the harness): copy the backup over the `-mv.mp4`'s folder under the original name, delete the `-mv.mp4`, run a scan tick; the scanner records the new row and soft-deletes the replaced one.

### Test plan for the first run

- File 752285 `ManyVids.24.02.21.Sweetie.Fox...2160p.MP4-P2P.mp4`: 4,895 MB, 8.1 min, h264 3840x2160 60 fps 84,529 kbps, AAC stereo 130 kbps, -26.9 LUFS, true peak +0.9.
- Tier 3 (`AV1 Tier 3 Better`, profile 477): expected 8,000 kbps video, 2160p kept, output around 500 MB (90 % smaller), VMAF gate 90-96. Reference point: 8,000 kbps at 59.94 fps scored 90.4 on NVENC (2026-11-26).
- Audio expected: Original -23 +/- 3 LUFS (quieter than -26.9? no: source is already quieter than target, so Original comes UP by ~4 LU), Dialog Boost -14 LUFS default. If "quieter" is the operator's verdict on the TV, the knob is `TargetIntegratedLufs` / `DialogBoostTargetLufs` on `/Admin/Compliance`, global.
- Outcome A (VMAF in 90-96): source replaced, AudioFix follows, compare both. Outcome B (VMAF < 90): rejected, source untouched, `.ip` on the share to delete; rerun at tier 4. Outcome C (> 96): `VmafAboveMax`, same as B; the ceiling is tuned in 1d.

### Run 1 result (2026-12-02, 752285, tier 3, backup `D:\MediaVortexBackup\752285`)

| Stage | Where | Wall | Result |
|---|---|---|---|
| Backup | I9 D: | 17 s | sha256 `4ef2fa58…` verified |
| Transcode (attempt 104193) | dot-worker-1 NVENC | 7 min 20 s | 5,133 MB -> 534 MB (-89.6 %), AV1 3840x2160 60 fps, 8,667 kbps video |
| VMAF gate | I9 CPU | 29 min | 91.5, `VmafPassed`, source replaced |
| AudioFix (attempt 104194) | I9 | 30 s | FAILED `AudioFix produced no Dialog Boost track`; same bits re-run through the pipeline on I9 by hand gave vocals RMS -41 dBFS (gate -50). Gate inputs were not logged; now they are (`AudioFilterEmitter._ShouldEmitDialogBoost`, `DemucsVocalIsolationService.IsolateVocals`) |
| AudioFix (attempt 104195, re-queued) | dot-worker-1 | 35 s | replaced; Dialog Boost (default) opus 61 kbps -18.8 LUFS / LRA 13.1 / TP +2.7 dBTP; Original opus 91 kbps -23.3 LUFS / LRA 13.7 / TP -3.0 |

Audio verdict against the ask ("a little quieter"): the source is -26.9 LUFS, already quiet. Policy normalizes UP to -23 (Original) and -14 (Dialog Boost, the default track), so the TV plays it 8 dB louder than before. Dialog Boost also missed its target by 4.8 LU and its true peak sits 4.7 dB above the ceiling, and the pipeline still shipped it (`QualityTestNotRequired`). Both filed as bugs. "Quieter" for this library means a per-library target below the source, or no boost track; both are Phase 3.

## 3. What closes each gap

| Gap | Phase |
|---|---|
| No bitrate sort / no "highest bitrate first" view | GUI directive below (slice of `target-policy-1d-gui`) |
| Frame-rate-blind kbps (4K60 encodes at the 30 fps cell) | `target-policy-1c-pipeline` (composer reads `MediaFileTargets`) |
| Series dropdown writes `SeriesProfiles` | `target-policy-delete-stored` (overrides in `TargetOverrides`) |
| No `Hold`, replace is unconditional | `target-policy-verification` (Phase 4) |
| Audio target global, Dialog Boost default | `target-policy-audio` (Phase 3): per-library policy |
| xxx has no default tier (5,404 `Undecided('Tier')`) | Phase 6 operator decision (tier 3 + review) |

## 4. GUI target (after the TV verdict)

One view, `/Work/Transcode` with Source = xxx or a dedicated "High bitrate" sort: rows ordered by `VideoBitrateKbps` desc showing bitrate, resolution, fps, size, current tier, the tier the ladder would encode at (`MediaFileTargets.TargetKbps` for the `high`/`standard` cell), and the projected size; a tier picker per row that writes the override; a Queue button; a backup toggle that copies to the backup root before admission; the attempt's VMAF, size and LUFS shown on the row when done. Criteria get written in that directive's `*.feature.md` (work-bucket W9+ or policy W2); this section is the ask, not the contract.
