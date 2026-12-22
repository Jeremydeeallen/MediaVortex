# xxx 4K ICQ Rollout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The operator opens `/Work/Transcode`, sees the xxx 4K files ordered by video bitrate, queues them at the decided 4K rule (QSV ICQ30 / NVENC cq45, 10-bit, 3 Mbps floor), and the pipeline normalizes their audio to the xxx library's quieter target.

**Architecture:** Encoder knobs become rows: `EncoderSettings(Encoder, QualityTier)` replaces the `WorkerEncoderResolver` code dictionaries (policy.C6). Two new tier-ladder profiles (tier 6 "ICQ", tier 7 "ICQ Plus") carry the quality-constant rule; tier escalation on `VmafBelowMin` or the new `BitrateBelowFloor` moves a file 6 -> 7. The floor is `ProfileThresholds.MinBitrateKbps` on the tier-6 2160p row. The GUI gets an Encoder-settings grid on `/settings`, a files-by-bitrate view with multi-select queue on `/Work/<bucket>`, and a per-library loudness tolerance on `/AudioNormalization`.

**Tech Stack:** Python 3 / Flask / PostgreSQL 16 / jQuery + Bootstrap templates / pytest contract tests. Fleet release via `py deploy/release.py` (operator runs).

## Progress (2026-12-22)

| Task | State | Commit |
|---|---|---|
| 1.1 migration (tier 6/7, seeds, CHECKs 1-9) | done, applied live twice | `b018d562` |
| 1.2 EncoderSettings row drives knobs, resolver deleted | done | `34991328` |
| 1.3 VideoSlot ICQ/cq + 10-bit under hwaccel | done, golden TV argv unchanged | `d9ebebfb` |
| 1.4 BitrateBelowFloor | done | `697afd5f` |
| 2 /settings encoder grid, dynamic tiers, ICQ ladder removed | done | `27ae2f97` |
| 3 /Work files-by-bitrate + queue selected | done | `fbccc726` |
| 4 audio tolerance + track contract (BUG-0130) | done, strip script applied live | `babea98f` |
| 5 release | done: server + 9 workers on `1f04989e` (DeployHistory 110); tier validators fix `f0741694` server-deployed (DeployHistory 112) | `f0741694` |
| 6 production config | done: xxx `DefaultQualityTier=6` (1,979 4K files reassigned; 650 operator-sourced stay Tier 1), library-3 tolerance 1.0, 6,114/6,117 xxx files judged vs tier 6, 2,425 4K in Transcode; TV/Movies snapshot unchanged (20 passed) | |
| 7 pilot, verdict, bulk | first two files queued by the operator from the files view 2026-12-22 22:43: attempts 104314 (dot, cq45) + 104315 (wakko, ICQ30) encoding | |

Pre-existing test debt seen on the way (not touched): `TestAudioFilterEmitterDecomposition` (12 stale `_BuildDialNormArgs` / `_BuildDispositionArgs` tests), the root venv lacks `flask_compress` so every test importing `WebService.Main` needs `WebService/venv/Scripts/python.exe`, `TestTranscodingSettingsRoundTrip` writes production `ProfileThresholds` (operator-run only).

**Hand-off rule:** every step ends with (a) its unit tests green, (b) the four safety-net tests run (`TestGoldenTvCommands`, `TestComplianceCountsUnchanged`, `TestTargetResolver`, `TestSchemaSnapshot`), (c) a commit pushed to `origin/main`. Steps 1-4 are code (I9, no release). Step 5 is the release + live smoke gate (operator runs the release). Step 6 is production config via GUI/API. Step 7 is pilot + bulk.

**Decisions made (recorded here, not re-asked):**

| # | Decision | Why |
|---|---|---|
| D-A | The 4K rule ships as two new tier-ladder profiles, tier 6 (QSV ICQ 30 / NVENC cq 45) and tier 7 (QSV ICQ 26 / NVENC cq 40), Family `ANY`, codec `av1`. | Reuses tier escalation, ladder GUI, library default tier, compliance ceiling. Tiers 1-5 stay VBR so TV/Movies behaviour is untouched (golden argv). |
| D-B | The per-encoder quality index lives on `EncoderSettings.Crf` (GUI label "Quality"), not on `ProfileThresholds.IcqQ` or `LadderCells.IcqQ`. | QSV 30 and NVENC 45 give the same picture; the index is encoder-specific, so its home is the encoder row. The ICQ ladder GUI (dead knob) is removed. |
| D-C | `EncoderSettings` is the one authority for av1 knobs; `WorkerEncoderResolver` and its dictionaries are deleted; `EncoderSelector` picks the encoder. | policy.C6 / policy.S3 already declare this. |
| D-D | 10-bit output is the row's `PixelFormat = p010le`, honoured under hardware decode too: NVENC emits `-highbitdepth 1`, QSV appends `format=p010` to `scale_qsv`. | The knob was silently ignored under hwaccel (fail-loud violation). All AV1 Main decoders handle 10-bit. Golden TV argv is re-baselined once with this reason. |
| D-E | Floor = `ProfileThresholds.MinBitrateKbps` (tier 6, 2160p = 3000). Output video kbps = `NewSizeBytes*8/1000/seconds - source AudioBitrateKbps` (audio is stream-copied in Transcode). Below floor -> `Requeue/BitrateBelowFloor` -> tier 7. Tier 7 has no floor (ICQ26 is final). | Operator rule 2026-12-08. No probe needed; container-level arithmetic is within 1-2 % of ffprobe. |
| D-F | Tier 6/7 ladder rows exist for every resolution (2160p 3000, 1080p 1800, 720p 1000, 480p 500 kbps as the compliance-ceiling basis) so the xxx library can take `DefaultQualityTier = 6` without `Undecided` rows. | Operator: "1.8 Mbps would be great for 1080p"; ICQ30 floats by content anyway. |
| D-G | Mood / white-cap grading stays out; verdicts are still "pending (TV)" and grading would break the VMAF-vs-source gate. | Separate decision + directive. |
| D-H | xxx audio stays at the library's -25 LUFS Original-only policy; `LoudnessTolerance` for library 3 becomes editable and is set to 1.0 LU. BUG-0130 (track codec/bitrate ignored) is fixed in Step 4. | -25 is already "a little quieter" than TV's -23. At +/-3 LU half the sources would never be normalized. |

---

## Step 1 -- Encoder rule in the pipeline (worker code)

### Task 1.1: Migration -- tier 6/7 profiles, ladder rows, encoder rows, CHECK widening

**Files:**
- Create: `Scripts/SQLScripts/AddIcqTiers_2026_12_22.py`

- [ ] **Step 1: Write the idempotent migration**

```python
# see policy.C6, transcode.ST6 -- tier 6/7 quality-constant profiles for the 4K rule; EncoderSettings rows carry the per-encoder quality index
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from Core.Database.DatabaseService import DatabaseService

TIERS = (
    (6, 'AV1 Tier 6 ICQ', 'ICQ', 30, 45, 26 * 0 + 30),
    (7, 'AV1 Tier 7 ICQ Plus', 'ICQ Plus', 26, 40, 26),
)
LADDER_KBPS = {'2160p': 3000, '1080p': 1800, '720p': 1000, '480p': 500}
FLOOR_KBPS = {6: {'2160p': 3000}, 7: {}}


def _WidenCheck(Db, Table, Name):
    Db.ExecuteNonQuery(f"ALTER TABLE {Table} DROP CONSTRAINT IF EXISTS {Name}")
    Db.ExecuteNonQuery(f"ALTER TABLE {Table} ADD CONSTRAINT {Name} CHECK (QualityTier BETWEEN 1 AND 9)")


def _EnsureProfile(Db, Tier, Name, Label):
    Db.ExecuteNonQuery(
        "INSERT INTO Profiles (ProfileName, Description, Codec, Preset, FilmGrain, YadifMode, YadifParity, YadifDeint, "
        " RateControlMode, Container, FastStart, QualityTestRequired, Draft, Active, Family, QualityTier, ContentClass, QualityLabel, VmafMin) "
        "SELECT %s, %s, Codec, Preset, FilmGrain, YadifMode, YadifParity, YadifDeint, 'icq', Container, FastStart, QualityTestRequired, "
        " FALSE, TRUE, Family, %s, ContentClass, %s, VmafMin FROM Profiles WHERE ProfileName = 'AV1 Tier 2 Good' "
        "AND NOT EXISTS (SELECT 1 FROM Profiles WHERE ProfileName = %s)",
        (Name, f"Quality-constant AV1 tier (QSV ICQ / NVENC cq from EncoderSettings). Quality label: {Label}.", Tier, Label, Name),
    )
    return int(Db.ExecuteScalar("SELECT Id FROM Profiles WHERE ProfileName = %s", (Name,)))


def _EnsureThresholds(Db, ProfileId, Tier, IcqQ):
    for ContentClass in ('live_action', 'animation'):
        for Resolution, Kbps in LADDER_KBPS.items():
            Db.ExecuteNonQuery(
                "INSERT INTO ProfileThresholds (ProfileId, Resolution, ContentClass, TranscodeDownTo, TargetKbps, IcqQ, MinBitrateKbps, Quality, MaxBitrateMultiplier) "
                "SELECT %s, %s, %s, %s, %s, %s, %s, 0, 2.0 "
                "WHERE NOT EXISTS (SELECT 1 FROM ProfileThresholds WHERE ProfileId = %s AND Resolution = %s AND ContentClass = %s)",
                (ProfileId, Resolution, ContentClass, Resolution, Kbps, IcqQ, FLOOR_KBPS[Tier].get(Resolution), ProfileId, Resolution, ContentClass),
            )


def _EnsureEncoderRows(Db, Tier, QsvQ, NvencQ, SvtCrf):
    Rows = (
        ('av1_qsv', '1', None, None, 'icq', None, None, None, 'p010le', None, None, None, QsvQ, None),
        ('av1_nvenc', '4', 'hq', None, 'cq', None, 1, 1, 'p010le', 16, None, None, NvencQ, None),
        ('libsvtav1', '6', None, None, 'crf', None, None, None, None, None, None, None, SvtCrf, 10),
    )
    for Encoder, Preset, Tune, Multipass, Rc, MaxRate, SAq, TAq, PixFmt, Lookahead, ExtBrc, QsvLa, Quality, Grain in Rows:
        Db.ExecuteNonQuery(
            "INSERT INTO EncoderSettings (Encoder, QualityTier, Preset, Tune, Multipass, RateControl, MaxRateMultiplier, BufSizeMultiplier, "
            " SpatialAq, TemporalAq, PixelFormat, RcLookahead, QsvExtBrc, QsvLookAheadDepth, Crf, FilmGrain) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (Encoder, QualityTier) DO NOTHING",
            (Encoder, Tier, Preset, Tune, Multipass, Rc, MaxRate, MaxRate, SAq, TAq, PixFmt, Lookahead, ExtBrc, QsvLa, Quality, Grain),
        )


def Main():
    Db = DatabaseService()
    for Table, Name in (('EncoderSettings', 'encodersettings_qualitytier_check'), ('LadderCells', 'laddercells_qualitytier_check'), ('TargetOverrides', 'targetoverrides_qualitytier_check')):
        _WidenCheck(Db, Table, Name)
    for Tier, Name, Label, QsvQ, NvencQ, SvtCrf in TIERS:
        ProfileId = _EnsureProfile(Db, Tier, Name, Label)
        _EnsureThresholds(Db, ProfileId, Tier, QsvQ)
        _EnsureEncoderRows(Db, Tier, QsvQ, NvencQ, SvtCrf)
        print(f"tier {Tier}: profile {ProfileId} ({Name}) ready")
    print("EncoderSettings rows:", Db.ExecuteScalar("SELECT COUNT(*) FROM EncoderSettings"))


if __name__ == '__main__':
    Main()
```

(Fix the `TIERS` tuple to plain literals before committing: `(6, 'AV1 Tier 6 ICQ', 'ICQ', 30, 45, 30)` and `(7, 'AV1 Tier 7 ICQ Plus', 'ICQ Plus', 26, 40, 26)`. Confirm the live constraint names first with `SELECT conname FROM pg_constraint WHERE conrelid IN ('encodersettings'::regclass, 'laddercells'::regclass, 'targetoverrides'::regclass)` and use those names.)

- [ ] **Step 2: Apply to the live DB** (`py Scripts/SQLScripts/AddIcqTiers_2026_12_22.py`; if the permission classifier refuses, hand to the operator as `! py Scripts/SQLScripts/AddIcqTiers_2026_12_22.py`). Expected: two "ready" lines, `EncoderSettings rows: 21`.
- [ ] **Step 3: Run it twice** -- second run prints the same lines, no errors (idempotence).
- [ ] **Step 4: Safety net** -- `py -m pytest Tests/Contract/TestSchemaSnapshot.py Tests/Contract/TestTargetResolver.py -q` green (no columns changed; CHECK widening is not pinned).
- [ ] **Step 5: Commit** `encoder-rows: tier 6/7 ICQ profiles, ladder + EncoderSettings seeds, CHECK 1-9`.

### Task 1.2: `EncoderSettings` row -> command knobs; delete `WorkerEncoderResolver`

**Files:**
- Modify: `Features/Policy/EncoderSettingsRepository.py` (add `ToProfileOverrides` on the dataclass)
- Modify: `Features/Policy/TierLadderRepository.py:GetProfileRow` (select `p.QualityTier`)
- Modify: `Features/Policy/EncoderKnobRepository.py` (add `QualityTier` field + mapping)
- Modify: `Features/TranscodeJob/ProcessTranscodeQueueService.py:846-850`
- Delete: `Features/TranscodeJob/Worker/WorkerEncoderResolver.py`, `Tests/Contract/TestWorkerEncoderResolver.py`
- Create: `Tests/Contract/TestEncoderSettingsOverrides.py`

- [ ] **Step 1: Failing test** (`Tests/Contract/TestEncoderSettingsOverrides.py`)

```python
# see policy.C6 -- an EncoderSettings row is the only source of av1 command knobs
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from Features.Policy.EncoderSettingsRepository import EncoderSettings


def _Row(**Over):
    Base = dict(Id=1, Encoder='av1_qsv', QualityTier=6, Preset='1', Tune=None, Multipass=None, RateControl='icq',
                MaxRateMultiplier=None, BufSizeMultiplier=None, SpatialAq=None, TemporalAq=None, PixelFormat='p010le',
                Gop=None, RcLookahead=None, BFrames=None, BRefMode=None, QsvExtBrc=None, QsvAdaptiveI=None, QsvAdaptiveB=None,
                QsvLookAheadDepth=None, QsvBStrategy=None, QsvTileCols=None, QsvTileRows=None, Crf=30, FilmGrain=None)
    Base.update(Over)
    return EncoderSettings(**Base)


def test_qsv_icq_row_maps_to_quality_and_intel_flags():
    O = _Row().ToProfileOverrides()
    assert O['Codec'] == 'av1_qsv' and O['UseIntelHardware'] == 1 and O['UseNvidiaHardware'] == 0
    assert O['RateControlMode'] == 'icq' and O['Quality'] == 30 and O['PixelFormat'] == 'p010le'
    assert O['QsvLookaheadDepth'] is None and O['QsvExtBrc'] is None


def test_nvenc_cq_row_maps_preset_lookahead_and_nvidia_flag():
    O = _Row(Encoder='av1_nvenc', Preset='4', Tune='hq', RateControl='cq', SpatialAq=1, TemporalAq=1, RcLookahead=16, Crf=45).ToProfileOverrides()
    assert O['Codec'] == 'av1_nvenc' and O['UseNvidiaHardware'] == 1 and O['UseIntelHardware'] == 0
    assert O['Preset'] == 4 and O['Tune'] == 'hq' and O['Multipass'] is None
    assert O['RateControlMode'] == 'cq' and O['Quality'] == 45 and O['RcLookahead'] == 16


def test_vbr_row_carries_multiplier():
    O = _Row(Encoder='av1_nvenc', Preset='7', Tune='hq', Multipass='fullres', RateControl='vbr', MaxRateMultiplier=2.0, Crf=None).ToProfileOverrides()
    assert O['RateControlMode'] == 'vbr' and O['MaxBitrateMultiplier'] == 2.0 and O['Quality'] is None
```

- [ ] **Step 2: Run** `py -m pytest Tests/Contract/TestEncoderSettingsOverrides.py -q` -> FAIL (`ToProfileOverrides` missing).
- [ ] **Step 3: Implement `ToProfileOverrides`** on `EncoderSettings`:

```python
    # see policy.C6 -- the row IS the knob set; keys are the names VideoSlot reads
    def ToProfileOverrides(self) -> Dict[str, Any]:
        return {
            'Codec': self.Encoder,
            'UseNvidiaHardware': 1 if self.Encoder == 'av1_nvenc' else 0,
            'UseIntelHardware': 1 if self.Encoder == 'av1_qsv' else 0,
            'Preset': int(self.Preset) if self.Preset is not None and str(self.Preset).isdigit() else self.Preset,
            'Tune': self.Tune,
            'Multipass': self.Multipass,
            'RateControlMode': self.RateControl,
            'MaxBitrateMultiplier': self.MaxRateMultiplier,
            'SpatialAq': self.SpatialAq,
            'TemporalAq': self.TemporalAq,
            'PixelFormat': self.PixelFormat,
            'Gop': self.Gop,
            'RcLookahead': self.RcLookahead,
            'BFrames': self.BFrames,
            'BRefMode': self.BRefMode,
            'QsvExtBrc': self.QsvExtBrc,
            'QsvAdaptiveI': self.QsvAdaptiveI,
            'QsvAdaptiveB': self.QsvAdaptiveB,
            'QsvLookaheadDepth': self.QsvLookAheadDepth,
            'QsvBStrategy': self.QsvBStrategy,
            'QsvTileCols': self.QsvTileCols,
            'QsvTileRows': self.QsvTileRows,
            'Quality': self.Crf,
            'FilmGrain': self.FilmGrain,
        }
```

- [ ] **Step 4: Wire the call site.** In `GetTranscodingSettings` replace the `WorkerEncoderResolver` block with:

```python
            # see policy.C6, policy.S3 -- encoder from the worker's capability flags, knobs from the EncoderSettings row for the profile's tier
            if (ProfileSettings.get('Codec') or '').lower() == 'av1':
                from Features.Policy.EncoderSelector import EncoderSelector
                from Features.Policy.EncoderSettingsRepository import EncoderSettingsRepository
                Encoder = EncoderSelector(DatabaseService()).ForWorker(self.WorkerName)
                Row = EncoderSettingsRepository(DatabaseService()).Get(Encoder, Knobs.QualityTier)
                if Row is None:
                    raise LookupError(f"EncoderSettings has no row for Encoder={Encoder!r} QualityTier={Knobs.QualityTier}")
                ProfileSettings.update(Row.ToProfileOverrides())
```

  Add `p.QualityTier` to the `GetProfileRow` SELECT, `QualityTier: Optional[int] = None` to `EncoderKnobs`, and `QualityTier=Row.get('QualityTier')` in `GetEncoderKnobsForProfile`.
- [ ] **Step 5: Delete** `WorkerEncoderResolver.py` + its test; `grep -rn "WorkerEncoderResolver\|NVENC_OVERRIDES\|QSV_OVERRIDES" --include=*.py .` must return only the migration comment in `AddTargetPolicyTables_2026_11_27.py` (update that comment to name `EncoderSettingsRepository`).
- [ ] **Step 6: Run** `py -m pytest Tests/Contract/TestEncoderSettingsOverrides.py Tests/Contract/TestCommandComposer.py Tests/Contract/TestGoldenTvCommands.py -q` -> green (tier 1-5 rows equal the old dictionaries, so TV argv is unchanged here).
- [ ] **Step 7: Commit** `encoder-rows: EncoderSettings row drives av1 knobs; WorkerEncoderResolver deleted (policy.C6)`.

### Task 1.3: VideoSlot -- ICQ/cq emission + 10-bit under hwaccel

**Files:**
- Modify: `Features/TranscodeJob/Emit/Slots/VideoSlot.py`
- Test: `Tests/Contract/TestCommandComposer.py` (new `test_video_slot_*` cases)

- [ ] **Step 1: Failing tests** (append to `TestCommandComposer.py`, mirroring the existing `test_video_slot_qsv*` fixtures):

```python
def test_video_slot_qsv_icq_emits_global_quality_without_rc_or_bitrate():
    Slot = VideoSlot(VideoFilterBuilder=VideoFilterBuilder())
    Settings = {'Codec': 'av1_qsv', 'UseIntelHardware': 1, 'Preset': 1, 'RateControlMode': 'icq', 'Quality': 30, 'PixelFormat': 'p010le'}
    Parts = Slot.Emit('Reencode', _Mf(), Settings, [], None, None, HwAccelActive=True)
    assert Parts[Parts.index('-global_quality:v') + 1] == '30'
    assert '-rc' not in Parts and '-b:v' not in Parts and '-maxrate:v' not in Parts
    assert Parts[Parts.index('-vf') + 1] == '"scale_qsv=format=p010"'
    assert '-pix_fmt' not in Parts


def test_video_slot_qsv_icq_appends_p010_to_existing_scale_qsv():
    Slot = VideoSlot(VideoFilterBuilder=VideoFilterBuilder())
    Settings = {'Codec': 'av1_qsv', 'UseIntelHardware': 1, 'Preset': 1, 'RateControlMode': 'icq', 'Quality': 30, 'PixelFormat': 'p010le'}
    Parts = Slot.Emit('Reencode', _Mf(), Settings, [], 'scale_qsv=w=1280:h=-1', None, HwAccelActive=True)
    assert Parts[Parts.index('-vf') + 1] == '"scale_qsv=w=1280:h=-1:format=p010"'


def test_video_slot_nvenc_cq_emits_cq_zero_bitrate_highbitdepth_lookahead():
    Slot = VideoSlot(VideoFilterBuilder=VideoFilterBuilder())
    Settings = {'Codec': 'av1_nvenc', 'UseNvidiaHardware': 1, 'Preset': 4, 'Tune': 'hq', 'RateControlMode': 'cq', 'Quality': 45,
                'SpatialAq': 1, 'TemporalAq': 1, 'RcLookahead': 16, 'PixelFormat': 'p010le'}
    Parts = Slot.Emit('Reencode', _Mf(), Settings, [], None, None, HwAccelActive=True)
    assert Parts[Parts.index('-preset') + 1] == 'p4'
    assert Parts[Parts.index('-rc') + 1] == 'vbr' and Parts[Parts.index('-b:v') + 1] == '0' and Parts[Parts.index('-cq') + 1] == '45'
    assert Parts[Parts.index('-highbitdepth') + 1] == '1' and Parts[Parts.index('-rc-lookahead') + 1] == '16'
    assert '-multipass' not in Parts and '-pix_fmt' not in Parts


def test_video_slot_eight_bit_row_under_hwaccel_emits_no_depth_args():
    Slot = VideoSlot(VideoFilterBuilder=VideoFilterBuilder())
    Settings = {'Codec': 'av1_nvenc', 'UseNvidiaHardware': 1, 'Preset': 7, 'RateControlMode': 'vbr', 'TargetKbps': 5500, 'MaxBitrateMultiplier': 2.0, 'PixelFormat': 'nv12'}
    Parts = Slot.Emit('Reencode', _Mf(), Settings, [], None, None, HwAccelActive=True)
    assert '-highbitdepth' not in Parts
```

  (`_Mf()` = the existing MediaFile stub helper in that test file; if absent, `SimpleNamespace(Codec='h264', IsInterlaced=False)`.)

- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement** in `VideoSlot`:
  - `_EmitReencode`: compute `PixFmt = ProfileSettings.get('PixelFormat')`; `TenBit = str(PixFmt or '').lower() in ('p010', 'p010le')`; pass `HwAccelActive and TenBit` into `_EmitNvencArgs(Parts, ProfileSettings, HwTenBit)`; before building the filter: `ScaleFilter = self._QsvTenBitScale(ScaleFilter, VideoCodec, HwAccelActive and TenBit)`.
  - New pure helper:

```python
    # see transcode.ST6 -- D-D: under qsv hwaccel the only way to get p010 surfaces into av1_qsv is the scale_qsv format option
    def _QsvTenBitScale(self, ScaleFilter: Optional[str], VideoCodec: str, HwTenBit: bool) -> Optional[str]:
        if VideoCodec != 'av1_qsv' or not HwTenBit:
            return ScaleFilter
        if not ScaleFilter:
            return 'scale_qsv=format=p010'
        if ScaleFilter.startswith('scale_qsv=') and 'format=' not in ScaleFilter:
            return ScaleFilter + ':format=p010'
        return ScaleFilter
```

  - `_EmitNvencArgs(..., HwTenBit: bool = False)`: after the `-cq`/vbr block add `if HwTenBit: Parts.extend(['-highbitdepth', '1'])`.
  - `_EmitQsvArgs` icq branch: remove `['-rc', 'icq']`; read `Quality = ProfileSettings.get('Quality')`; raise `ValueError("av1_qsv icq row has no Quality")` when None; emit `['-global_quality:v', str(int(Quality))]`.
- [ ] **Step 4: Run** `py -m pytest Tests/Contract/TestCommandComposer.py Tests/Contract/TestGoldenTvCommands.py -q`. The golden TV argv changes ONLY if the TV fixture runs under hwaccel with `p010le` (expected: yes, `-highbitdepth 1` or `:format=p010` appears). Re-baseline: regenerate `Tests/Contract/Golden/tv-transcode.argv` with the test's own helper (see the test's docstring), diff must show only the 10-bit token. Commit message states the reason (D-D).
- [ ] **Step 5: Update** `Features/TranscodeJob/Emit/encode-emit.feature.md` C4 wording: "NVENC CQ reads `Quality` (`-rc vbr -b:v 0 -cq`), QSV ICQ reads `Quality` (`-global_quality:v`), a 10-bit `PixelFormat` under hwaccel emits `-highbitdepth 1` (NVENC) / `scale_qsv ... format=p010` (QSV)".
- [ ] **Step 6: Commit** `encode-emit: ICQ/cq from Quality, 10-bit honoured under hwaccel (golden TV argv re-baselined for -highbitdepth)`.

### Task 1.4: Floor -- `Requeue/BitrateBelowFloor`

**Files:**
- Create: `Features/QualityTesting/Disposition/OutputBitrateFloor.py`
- Modify: `Features/QualityTesting/Disposition/PostTranscodeDispositionDecider.py`
- Modify: `Features/QualityTesting/Disposition/DispositionDispatcher.py` (`__init__`, `Dispatch`, `_BuildDeciderInput`, `_BuildGateInput`, `_BuildAuditPayload`)
- Modify: `Features/QualityTesting/post-transcode-disposition.feature.md` (criterion 10/24 vocabulary + new criterion), `transcode.flow.md` ST7 table
- Test: `Tests/Contract/TestDispositionDecider.py`, `Tests/Contract/TestOutputBitrateFloor.py`

- [ ] **Step 1: Failing decider tests**

```python
    def test_output_below_floor_requeues_before_vmaf(self):
        Attempt = {'Success': True, 'OldSize': 10**9, 'NewSize': 10**8, 'QualityTestRequired': True, 'VmafScore': None, 'OutputVideoKbps': 1850.0}
        Result = PostTranscodeDispositionDecider().Decide(Attempt, DefaultGate(MinBitrateKbps=3000))
        self.assertEqual((Result.Action, Result.Reason), ('Requeue', 'BitrateBelowFloor'))

    def test_output_at_floor_falls_through_to_vmaf(self):
        Attempt = {'Success': True, 'OldSize': 10**9, 'NewSize': 10**8, 'QualityTestRequired': True, 'VmafScore': None, 'OutputVideoKbps': 3000.0}
        Result = PostTranscodeDispositionDecider().Decide(Attempt, DefaultGate(MinBitrateKbps=3000))
        self.assertEqual((Result.Action, Result.Reason), ('Pending', 'AwaitingVmaf'))

    def test_no_floor_configured_ignores_output_kbps(self):
        Attempt = {'Success': True, 'OldSize': 10**9, 'NewSize': 10**8, 'QualityTestRequired': True, 'VmafScore': 92.0, 'OutputVideoKbps': 500.0}
        Result = PostTranscodeDispositionDecider().Decide(Attempt, DefaultGate(MinBitrateKbps=None))
        self.assertEqual(Result.Action, 'Replace')

    def test_floor_configured_but_output_kbps_unknown_raises(self):
        Attempt = {'Success': True, 'OldSize': 10**9, 'NewSize': 0, 'QualityTestRequired': True, 'VmafScore': None, 'OutputVideoKbps': None}
        with self.assertRaises(ValueError):
            PostTranscodeDispositionDecider().Decide(Attempt, DefaultGate(MinBitrateKbps=3000))
```

- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Decider** -- insert after the `QualityTestRequired` row:

```python
        # see transcode.ST7 -- D-E: an encode under its row's MinBitrateKbps is re-run one tier up before any VMAF is spent
        MinKbps = GateConfig.get('MinBitrateKbps')
        if MinKbps is not None:
            OutputKbps = Attempt.get('OutputVideoKbps')
            if OutputKbps is None:
                raise ValueError("MinBitrateKbps is set but the attempt has no OutputVideoKbps")
            if float(OutputKbps) < float(MinKbps):
                return Disposition(Action='Requeue', Reason='BitrateBelowFloor')
```

- [ ] **Step 4: Floor facts repository** (`OutputBitrateFloor.py`):

```python
# see transcode.ST7 -- D-E: floor from the attempt's encode row, output kbps from container size minus the stream-copied audio
from dataclasses import dataclass
from typing import Optional

from Core.Database.DatabaseService import DatabaseService
from Features.Policy.ContentClassResolver import ContentClassResolver
from Features.Policy.TierLadderRepository import TierLadderRepository


@dataclass(frozen=True)
class FloorFacts:
    MinBitrateKbps: Optional[int]
    OutputVideoKbps: Optional[float]


class OutputBitrateFloorRepository:

    def __init__(self, Db: Optional[DatabaseService] = None):
        self.Db = Db or DatabaseService()

    def ForAttempt(self, TranscodeAttemptId: int) -> FloorFacts:
        Rows = self.Db.ExecuteQuery(
            "SELECT ta.NewSizeBytes, ta.ProfileName, mf.Id AS MediaFileId, mf.StorageRootId, mf.Resolution, "
            "       mf.DurationMinutes, mf.AudioBitrateKbps "
            "FROM TranscodeAttempts ta JOIN MediaFiles mf ON mf.Id = ta.MediaFileId WHERE ta.Id = %s",
            (TranscodeAttemptId,),
        )
        if not Rows:
            return FloorFacts(None, None)
        R = Rows[0]
        ContentClass = ContentClassResolver(self.Db).Resolve(R['StorageRootId'], R['MediaFileId'])
        Row = TierLadderRepository(self.Db).GetEncodeRow(R['ProfileName'], ContentClass, R['Resolution']) if ContentClass and R['ProfileName'] else None
        MinKbps = Row.Columns.get('MinBitrateKbps') if Row else None
        Minutes = R['DurationMinutes']
        NewBytes = R['NewSizeBytes']
        if not Minutes or not NewBytes:
            return FloorFacts(int(MinKbps) if MinKbps is not None else None, None)
        ContainerKbps = float(NewBytes) * 8.0 / 1000.0 / (float(Minutes) * 60.0)
        return FloorFacts(int(MinKbps) if MinKbps is not None else None, max(0.0, ContainerKbps - float(R['AudioBitrateKbps'] or 0)))
```

  Unit test `TestOutputBitrateFloor.py` with a stubbed `Db` (two rows: 534 MB / 8.1 min / audio 130 -> about 8,660 kbps; `NewSizeBytes = 0` -> `OutputVideoKbps is None`).
- [ ] **Step 5: Dispatcher** -- ctor gains `FloorRepository=None` (default `OutputBitrateFloorRepository(DatabaseService)`); in `Dispatch` after `VmafMax`: `Floor = self.FloorRepository.ForAttempt(TranscodeAttemptId)`; `_BuildDeciderInput(..., Floor)` adds `'OutputVideoKbps': Floor.OutputVideoKbps`; `_BuildGateInput(GateConfig, VmafMax, Floor)` adds `'MinBitrateKbps': Floor.MinBitrateKbps`; audit payload adds both. Verify in `ProcessTranscodeQueueService` that `UpdateTranscodeFileRecord` (writes `NewSizeBytes`) runs before `DispositionDispatcher.Dispatch` (line 621 vs 743); if not, move the dispatch after it.
- [ ] **Step 6: Docs** -- `post-transcode-disposition.feature.md` criterion 24 vocabulary adds `BitrateBelowFloor`; new criterion C31: "An encode whose output video bitrate is under its encode row's `MinBitrateKbps` is dispositioned `Requeue/BitrateBelowFloor` before any quality test; the requeue escalates one tier (same path as `VmafBelowMin`). Verifiable: tier-6 2160p row floor 3000, an attempt whose `NewSizeBytes` implies 1,850 kbps -> `Requeue`, `AssignedProfile` becomes the tier-7 profile." `transcode.flow.md` ST7 table: new row after `QualityTestRequired = FALSE`: `output video kbps < MinBitrateKbps (encode row) | Requeue (tier+1) | BitrateBelowFloor`.
- [ ] **Step 7: Run** `py -m pytest Tests/Contract/TestDispositionDecider.py Tests/Contract/TestDispositionDispatcher.py Tests/Contract/TestPostTranscodeDisposition.py Tests/Contract/TestDispositionEnumClosed.py Tests/Contract/TestOutputBitrateFloor.py -q` -> green.
- [ ] **Step 8: Commit** `disposition: BitrateBelowFloor requeue from ProfileThresholds.MinBitrateKbps (D-E)`.

### Task 1.5: Step-1 exit gate
- [ ] Full contract suite: `py -m pytest Tests/Contract -q --ignore=Tests/Contract/TestClaimAuthority.py --ignore=Tests/Contract/TestWhisperBackendLangDetect.py` -- failures must be the pre-existing classes only (84F/27E baseline 2026-12-04); list any new failure and fix it.
- [ ] Import smoke on I9: `py -c "from Features.TranscodeJob.ProcessTranscodeQueueService import ProcessTranscodeQueueService; from Features.QualityTesting.Disposition.DispositionDispatcher import DispositionDispatcher; print('ok')"`.
- [ ] Push. Hand-off to Step 2 (server-side GUI) -- no release yet.

---

## Step 2 -- `/settings`: Encoder-settings grid, dynamic tiers, ICQ ladder removed

**Files:**
- Create: `Features/Policy/EncoderSettingsController.py` (Blueprint `GET/PUT /api/Policy/EncoderSettings`)
- Modify: `WebService/Main.py:_register_blueprints` (register it)
- Modify: `Features/SystemSettings/SystemSettingsController.py` (`GetTranscodingSettings` drops `IcqLadder`; `UpdateTranscodingSettings` drops the IcqLadder loop and iterates tiers from `TierLabels` keys instead of `range(1, 6)`; `UpdateLibraryTier` validates tier against `TierLadderRepository().GetTierLabelMap()` keys)
- Modify: `Features/Policy/TierLadderRepository.py` (delete `GetIcqLadder`, `UpdateIcqCell`, `IcqLadderCell`)
- Modify: `Templates/Settings.html` (replace the ICQ ladder block with the Encoder-settings grid; every `for (var T = 1; T <= 5; T++)` becomes a loop over `Object.keys(_TranscodingSettings.TierLabels).map(Number).sort()`)
- Modify: `Features/Policy/policy.feature.md` W4 backing column -> `EncoderSettingsController`
- Test: `Tests/Contract/TestEncoderSettingsController.py`

- [ ] **Step 1: Failing test** -- Flask test client: `GET /api/Policy/EncoderSettings` returns `Success` + `Data.Rows` with 21 rows (live DB) each carrying `Encoder, QualityTier, Preset, Tune, Multipass, RateControl, Quality, MaxRateMultiplier, SpatialAq, TemporalAq, PixelFormat, RcLookahead, Gop, BFrames, QsvExtBrc, QsvLookAheadDepth`; `PUT` with `{Rows:[{Encoder:'av1_qsv', QualityTier:6, Quality: 'x'}]}` returns 400; `PUT` with an unknown column returns 400; a valid PUT is exercised with a stubbed repository (no live write).
- [ ] **Step 2: Controller** -- parse rows, map `Quality` <-> repository field `Crf`, whitelist via `EncoderSettingsRepository.Update` (raises `ValueError` on unknown columns -> 400), ints/floats coerced, blank -> NULL, `RateControl` must be one of `vbr, icq, cq, crf`. Response shape `{'Success': True, 'Message': f'{N} encoder rows saved', 'Data': {'Updated': N}}`.
- [ ] **Step 3: GUI** -- in the Transcoding card, replace `<h6>ICQ ladder ...</h6>` + `#IcqLadderContainer` with `<h6>Encoder settings (per encoder x tier)</h6><p class="small text-muted">...QSV `icq` and NVENC `cq` read Quality; `vbr` reads the bitrate ladder...</p><div id="EncoderSettingsContainer">` + Save button + status span. `RenderEncoderSettings()` draws one table per encoder (rows = tiers, columns = the 15 editable fields; `RateControl` as a `<select>`). `SaveEncoderSettings()` PUTs changed rows only. Remove `IcqLadder` from `_TranscodingSettings`, `LoadTranscodingSettings`, `RenderTranscodingLadders`, `SaveTranscodingSettings` and the "icq cells" text.
- [ ] **Step 4: Dynamic tiers** -- bitrate ladder header/cells, VMAF ceiling header/cells, library tier `<select>`, genre tier `<select>` all iterate the TierLabels keys (now 1-7). Server-side `UpdateLibraryTier` error text becomes "DefaultQualityTier must be one of the ladder tiers (1-7) or null".
- [ ] **Step 5: Smoke on I9** -- stop any running local WebService, start it (`py StartMediaVortex.py` pattern per CLAUDE.md), open `http://localhost:5000/settings`, Transcoding card: 7 tier columns; Encoder-settings grid shows 21 rows; edit nothing. `/ui-verify` screenshot of `#EncoderSettingsContainer` with no JS console errors. Stop the local WebService.
- [ ] **Step 6: Run** `py -m pytest Tests/Contract/TestEncoderSettingsController.py Tests/Contract/TestGoldenTvCommands.py -q` + the four safety-net tests.
- [ ] **Step 7: Commit + push** `settings: Encoder-settings grid (policy.W4), dynamic tier columns, dead ICQ ladder removed`.

---

## Step 3 -- `/Work/<bucket>`: files by bitrate, multi-select queue

**Files:**
- Create: `Features/WorkBucket/Domain/FileListRequest.py`, `Features/WorkBucket/Domain/BitrateFileRow.py`, `Features/WorkBucket/Repositories/FilesByBitrateRepository.py`
- Modify: `Features/WorkBucket/Services/QueueAdmissionAppService.py` (`AdmitMany(Bucket, MediaFileIds, QualityTier)`)
- Modify: `Features/WorkBucket/WorkBucketController.py` (`GET /api/Work/<url_key>/Files`, `POST /api/Work/<url_key>/QueueFiles`, `GET /api/Profiles/Tiers`)
- Modify: `Templates/WorkBucket.html` (view toggle "Series | Files by bitrate"; bitrate table; tier select fed by `/api/Profiles/Tiers` with the library default preselected; checkboxes + "Queue selected" + "Select all on page")
- Modify: `Features/WorkBucket/work-bucket.feature.md` (W9 Files by bitrate, W10 Queue selected, C12, C13, S9, S10)
- Test: `Tests/Contract/TestFilesByBitrateRepository.py`, `Tests/Contract/TestWorkBucketQueueFiles.py`

- [ ] **Step 1: Failing tests** -- (a) `FilesByBitrateRepository.List(Bucket, Filter, ResolutionCategory, MinKbps, PagedQuery)` SQL contains `ORDER BY mf.VideoBitrateKbps DESC NULLS LAST`, filters `WorkBucket`, `StorageRootId IN`, `ResolutionCategory =`, `VideoBitrateKbps >=`, pages with `LIMIT/OFFSET`, returns `BitrateFileRow(Id, FileName, SeriesKey, StorageRootId, VideoBitrateKbps, Resolution, ResolutionCategory, FrameRate, SizeGB, Codec, AssignedProfile, QualityTier, InQueue, LastDisposition, LastVmaf)` with `TotalCount`; (b) `AdmitMany` tally sums to `Total` and passes `QualityTier` to every `AddJobToQueue` call; (c) routes registered: `/api/Work/<url_key>/Files` GET, `/api/Work/<url_key>/QueueFiles` POST, `/api/Profiles/Tiers` GET; `QueueFiles` with empty list -> 400; with >500 ids -> 400.
- [ ] **Step 2: Repository SQL**

```sql
SELECT mf.Id, mf.FileName, split_part(mf.RelativePath, '/', 1) AS SeriesKey, mf.StorageRootId,
       mf.VideoBitrateKbps, mf.Resolution, mf.ResolutionCategory, mf.FrameRate,
       ROUND(mf.SizeMB::numeric / 1024, 2)::float AS SizeGB, mf.Codec, mf.AssignedProfile, p.QualityTier,
       EXISTS (SELECT 1 FROM TranscodeQueue tq WHERE tq.MediaFileId = mf.Id AND tq.Status = 'Pending') AS InQueue,
       la.Disposition AS LastDisposition, la.Vmaf AS LastVmaf,
       COUNT(*) OVER () AS __TotalCount
  FROM MediaFiles mf
  LEFT JOIN Profiles p ON p.ProfileName = mf.AssignedProfile
  LEFT JOIN LATERAL (SELECT ta.Disposition, ta.Vmaf FROM TranscodeAttempts ta WHERE ta.MediaFileId = mf.Id ORDER BY ta.Id DESC LIMIT 1) la ON TRUE
 WHERE mf.WorkBucket = %s {FilterClause} {ResolutionClause} {MinKbpsClause}
 ORDER BY mf.VideoBitrateKbps DESC NULLS LAST, mf.SizeMB DESC
 LIMIT %s OFFSET %s
```

  Page size cap 200 (same as series). `FileListRequest.FromQueryArgs` parses `page, pageSize, drive (multi), search, res, minkbps`.
- [ ] **Step 3: Controller + service** -- `QueueFiles` body `{MediaFileIds: [int], QualityTier: int|null}`; `AdmitMany` loops `AddJobToQueue(MediaFileId, ProcessingMode=Bucket.ProcessingMode, ForceAdd=True, QualityTier=QualityTier)` and returns the `AdmissionResult` tally. `/api/Profiles/Tiers` returns `[{QualityTier, QualityLabel, ProfileName, ProfileId}]` from `Profiles WHERE Family='ANY' AND QualityLabel IS NOT NULL ORDER BY QualityTier` plus `LibraryDefaults: {StorageRootId: DefaultQualityTier}`.
- [ ] **Step 4: Template** -- toolbar gains a view toggle (`btn-group`: Series / Files by bitrate) + in files mode: Resolution select (All/2160p/1080p/720p/480p), Min Mbps input, Tier select (options from `/api/Profiles/Tiers`; preselect the chosen drive's library default, else 2), "Select all on page", "Queue selected (N)". Table columns: checkbox | File | Series | Mbps | Res | fps | GB | Codec | Tier | Last attempt (disposition + VMAF) | Queue (Pending badge). Persist the view choice + filters in the query string (`?view=files&res=2160p&drive=3`). The bulk "Queue All" tier select also reads `/api/Profiles/Tiers`.
- [ ] **Step 5: Smoke on I9** -- local WebService, `http://localhost:5000/Work/Transcode?view=files&drive=3&res=2160p`: first row is the highest-bitrate xxx 4K file (cross-check with `SELECT Id, VideoBitrateKbps FROM MediaFiles WHERE StorageRootId=3 AND WorkBucket='Transcode' AND ResolutionCategory='2160p' ORDER BY VideoBitrateKbps DESC LIMIT 1`); tier dropdown lists 1-7; do NOT click Queue. `/ui-verify` screenshot + zero console errors.
- [ ] **Step 6: Feature doc** -- W9 `Browse files of a bucket ordered by video bitrate | view toggle + filters | GET /api/Work/<bucket>/Files | FilesByBitrateRepository.List`; W10 `Queue the checked files at a chosen tier | Queue selected | POST /api/Work/<bucket>/QueueFiles | QueueAdmissionAppService.AdmitMany`. C12: "Files view lists only `WorkBucket = <bucket>` rows ordered by `VideoBitrateKbps` desc; the resolution and minimum-bitrate filters narrow it; the first row's bitrate is the maximum of the filtered set." C13: "Queue selected admits exactly the checked ids at the chosen tier; tally sums to the count sent; a second click reports them as already queued." Seams S9 (controller -> FilesByBitrateRepository, wire = `(BucketKey, FilterSpec, ResolutionCategory, MinKbps, PagedQuery)`), S10 (controller -> AdmitMany -> AddJobToQueue, `QualityTier` passed per file).
- [ ] **Step 7: Tests + safety net green; commit + push** `work-bucket: files-by-bitrate view, queue selected at tier (W9/W10)`.

---

## Step 4 -- Audio: per-library tolerance in the GUI; track codec/bitrate honoured (BUG-0130)

**Files:**
- Modify: `Templates/AudioNormalization.html` (per-library table gains a "Tolerance (LU)" column; `SaveLibraryAudio` sends it; `LoadLibraryAudio` shows the row's own value or the global)
- Modify: `Features/AudioNormalization/AudioFilterEmitter.py` (`_BuildOriginalBlock` reads the policy's Original track `Codec` / `Bitrate`; falls back to the rules' per-channel maths only when the track has no `Bitrate`; raises `AudioPolicyTracksError` when the track has no `Codec`)
- Modify: `Features/AudioNormalization/AudioPolicyTracks.py` (`OriginalTrack(Policy)` returning the dict)
- Modify: `Features/AudioNormalization/audio-normalization.feature.md` (C45 verified; tolerance workflow row)
- Test: `Tests/Contract/TestAudioFilterEmitter.py` (new cases), `Tests/Contract/TestLibraryAudioPolicy.py`

- [ ] **Step 1: Failing emitter tests** -- policy `{EmitTracks:[{Label:'Original', TargetLufs:-25, Codec:'aac', Bitrate:128, IsDefaultTrack:true}]}`, stereo stream -> `CodecArgs` contain `-c:a:0 aac` and `-b:a:0 128k`; same with `Codec:'opus'` -> `libopus`; track without `Bitrate` -> rules-derived per-channel kbps (existing behaviour); track without `Codec` -> raises.
- [ ] **Step 2: Implement** -- `OriginalTrack(Policy)` helper; in `EmitTracks` pass `Track = OriginalTrack(Policy)` into `_BuildOriginalBlock(..., Track)`; `CodecName = _ResolveFfmpegCodec(Track['Codec'])` (KeyError -> `AudioPolicyTracksError`); `Bitrate = int(Track['Bitrate']) if Track.get('Bitrate') else <existing per-channel formula>`. The 5.1 `aformat` + `mapping_family` branches stay keyed on `CodecName == 'libopus'`.
- [ ] **Step 3: GUI** -- new `<th>Tolerance (LU)</th>` + `<input type="number" step="0.5" min="0.5" id="LibAudio_Tol_<RootId>">` showing `Policy.LoudnessTolerance`; `SaveLibraryAudio` sends `LoudnessTolerance: parseFloat(...)` instead of copying the global. Note under the table: "Tolerance is how far a file's integrated loudness may sit from the target before an Audio job is needed."
- [ ] **Step 4: Golden audio argv** -- `TestGoldenTvCommands` (TV AudioFix argv) must stay byte-identical: the global policy's Original track has no `Codec`/`Bitrate` keys today? Check `SELECT EmitTracks FROM AudioNormalizationConfig WHERE Scope='global'`; if the keys exist and differ from the rules (`Track0Codec`, per-channel kbps), the TV argv WOULD change -- in that case the fix is to make the global track's `Codec`/`Bitrate` equal to what the rules emit today (data), and only then switch the reader. Record the outcome in the commit.
- [ ] **Step 5: Run** `py -m pytest Tests/Contract/TestAudioFilterEmitter.py Tests/Contract/TestLibraryAudioPolicy.py Tests/Contract/TestGoldenTvCommands.py -q` -> green; smoke the GUI on the local WebService (column renders, no console errors; do not save).
- [ ] **Step 6: Docs** -- audio-normalization.feature.md: C45 marked verified by the test names; W-row "Set a library's loudness tolerance | /AudioNormalization Audio per library | POST /api/AudioNormalization/Settings (LoudnessTolerance)". `memory/KNOWN-ISSUES.md`: move BUG-0130 to resolved (run `/bs` after the live smoke in Step 7 confirms AAC output).
- [ ] **Step 7: Commit + push** `audio: per-library tolerance editable; Original track codec/bitrate honoured (C45 / BUG-0130)`.

---

## Step 5 -- Release gate (operator executes the release)

- [ ] **5.1** Queues empty + fleet idle check: `SELECT COUNT(*) FROM ActiveJobs; SELECT Status, COUNT(*) FROM TranscodeQueue GROUP BY 1;` both zero.
- [ ] **5.2** Operator runs `! py deploy/release.py` (farm WebService + every Enabled worker: dot-worker-1, wakko-worker-1, I9-2024, paused workers per deploy rules). Expected: `DeployHistory` new row `Outcome='OK'`, `Workers.Version` = new sha on dot-worker-1 and wakko-worker-1 after heartbeat.
- [ ] **5.3** WebService smoke against `http://10.0.0.49:5000`: `GET /api/Policy/EncoderSettings` 21 rows; `GET /api/Profiles/Tiers` lists tiers 1-7; `GET /api/Work/Transcode/Files?drive=3&res=2160p&pageSize=5` returns 5 rows ordered by bitrate; `/settings` + `/Work/Transcode?view=files` + `/AudioNormalization` render with no console errors (`/ui-verify`).
- [ ] Hand-off to Step 6.

---

## Step 6 -- Production configuration (GUI/API, farm server)

- [ ] **6.1** `PUT /api/SystemSettings/LibraryTiers {StorageRootId: 3, DefaultQualityTier: 6, DefaultContentClass: 'live_action', ReplaceOverrides: false}`. Background recompute reassigns `AssignedProfile` to `AV1 Tier 6 ICQ` for non-operator-sourced xxx files and re-evaluates compliance. Verify after it finishes (log line "Library tier recompute complete: StorageRootId=3"): `SELECT AssignedProfile, COUNT(*) FROM MediaFiles WHERE StorageRootId=3 AND ResolutionCategory='2160p' GROUP BY 1` -> tier 6 dominates; `SELECT WorkBucket, COUNT(*) ...` -> Transcode count close to the 2,592 non-AV1 files above 9 Mbps (3000 x 3.0 ceiling).
- [ ] **6.2** Re-baseline the compliance snapshot (xxx verdicts legitimately moved): `py Scripts/Golden/SnapshotCompliance.py --write`; commit `golden: compliance snapshot after xxx DefaultQualityTier=6`.
- [ ] **6.3** `/AudioNormalization` -> xxx row: Tracks "Original only", target -25, Tolerance 1.0 -> Save (or `POST /api/AudioNormalization/Settings` with the library-3 row + `LoudnessTolerance: 1.0`). Verify `SELECT LoudnessTolerance FROM AudioNormalizationConfig WHERE Scope='library' AND ScopeKey='3'` = 1.0 and the audio recompute moved files into `AudioFix` (`SELECT COUNT(*) FROM MediaFiles WHERE StorageRootId=3 AND WorkBucket='AudioFix'` grows).
- [ ] **6.4** Confirm `SELECT * FROM EncoderSettings WHERE QualityTier IN (6,7)` matches D-A values on `/settings`.

---

## Step 7 -- Pilot, verdict, bulk

- [ ] **7.1 Pilot (3 files, backed up)** -- pick the three highest-bitrate xxx 4K files with distinct fps (one 60 fps, one 24/25 fps, one dark) from `/Work/Transcode?view=files&drive=3&res=2160p`. For each: `py Scripts/Harness/ReplaceFlowHarness.py run <Id> --profile-id <tier-6 Profiles.Id>` (backup to `D:\MediaVortexBackup\<Id>`, enqueue, wait, compare). Expected per file: attempt argv contains `-global_quality:v 30` (wakko) or `-cq 45 -highbitdepth 1` (dot); output video kbps >= 3000 or a second attempt at `AV1 Tier 7 ICQ Plus` with `DispositionReason='BitrateBelowFloor'` on the first; VMAF >= 90 -> `Replace`; AudioFix follows with Original at -25 +/- 1 LUFS, AAC 128 kbps (C45).
- [ ] **7.2 Operator TV verdict** on the three outputs (X:\ paths in Jellyfin). Any "softer than source" verdict -> lower tier-6 Quality on `/settings` (QSV 28 / NVENC 43) and re-run one file; no code change.
- [ ] **7.3 Bulk** -- `/Work/Transcode?view=files&drive=3&res=2160p`, tier 6 preselected, "Select all on page" + "Queue selected" page by page from the top (highest bitrate first), or set Min Mbps = 30 and queue that band first (396 files, 5.4 TB). Watch `/Queue` and `/Activity`; VMAF throughput on two GPUs is the ceiling.
- [ ] **7.4 Close-out** -- update `memory/KNOWN-ISSUES.md` (BUG-0130 resolved via `/bs`), handoff memory file, `Docs/superpowers/plans/2026-12-02-high-bitrate-replace-flow.md` section 3 gap table (rows closed by this plan).

---

## Out of scope (named, not silent)

- Mood / white-cap grading (D-G).
- `Hold` / review-before-replace and `KeepSource` (BUG-0125): Phase 4 of target policy; the pilot uses the harness backup instead.
- `LadderCells` consumption by the composer (Phase 1c); `LadderCells.IcqQ` and `ProfileThresholds.IcqQ` stay as unread columns until a destructive migration is approved.
- Per-library true-peak / LRA targets.
- Dropping `CodecFlags` from the command path (policy.C6 second half).
