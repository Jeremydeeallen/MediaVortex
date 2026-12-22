# System Settings

**Slug:** systemsettings

## What It Does

Global configuration management for the application. Stores key-value settings that control FFmpeg paths, CPU behavior, scan intervals, Jellyfin connection, and other system-wide parameters.

## Success Criteria

1. FFmpeg and FFprobe executable paths are configurable with a test button that validates the binary exists and runs.
2. CPU thread limit (1-32) controls how many threads FFmpeg uses for transcoding.
3. CPU affinity settings (temperature threshold, monitoring interval, cooling wait) control thermal throttling behavior.
4. Continuous scan interval is configurable (controls how often background scanning runs).
5. Excluded directories can be added and removed (directories to skip during scanning).
6. Jellyfin connection settings (host, SSH port, user, key path, API port, API key) are configurable.
7. **[SUPERSEDED 2026-05-21]** The legacy `TranscodeOutputMode` / `TranscodeFileMode` settings were deleted with the LocalStaging retirement (`Scripts/SQLScripts/drop_local_staging_2026_05_21.py`). In-place output (next to source) is the only supported mode; see `Features/FileReplacement/transcoded-output-placement.feature.md`.
8. **[SUPERSEDED 2026-05-16]** The legacy `SystemSettings.QualityTestEnabled` global row was deleted by the post-transcode disposition migration (`Scripts/SQLScripts/AddPostTranscodeDisposition.py`); the equivalent operator control now lives on `PostTranscodeGateConfig.QualityTestEnabled` and is owned by `post-transcode-disposition.feature.md` criterion 26. This criterion remains here only as a redirect.
9. All settings persist to the SystemSettings table as key-value pairs.
C10. The /settings page provides the UI for all configuration. The Transcoding card (Reset 25) is family-agnostic: it renders the tier ladder with one column per `Profiles` tier (`Family='ANY'`, label from `Profiles.QualityLabel`; today `Efficient / Good / Better / Best / Reference / ICQ / ICQ Plus`) and does not expose a `Family` column because the worker's encoder is chosen at encode time by `EncoderSelector` and its knobs are the `EncoderSettings(Encoder, Tier)` row edited in the card's "Encoder settings" grid (`GET`/`PUT /api/Policy/EncoderSettings`, `policy.feature.md` W4). Every tier picker on the page (bitrate ladder, VMAF ceiling, library default, genre tier) lists the ladder's tiers from the same `TierLabels` map, never a literal 1-5.
11. [BUG] The SystemSettings table is properly normalized: (a) `SettingKey` carries a `UNIQUE` constraint and the table contains exactly one row per key (currently has duplicates: `ContinuousScanEnabled`x2, `ContinuousScanIntervalMinutes`x2, `ExcludedDirectories`x4); (b) `DataType` values are case-consistent and constrained to a defined enum (currently mixes `BOOLEAN` / `boolean` / `string` / `INTEGER` / `integer` / `text`); (c) list-shaped values (`AllowedExtensions`, `ExcludedDirectories`) live in dedicated child tables instead of as comma-separated text; (d) per-file overrides (`CRFOverride_<path>` rows) live in a typed override table keyed by `MediaFileId`, not as `SystemSettings` rows with the path mangled into the key. Fixed = a fresh dump of `SystemSettings` shows no duplicate keys, no comma-separated list values, and no `CRFOverride_*` keys.
12. [BUG] The /settings page renders every row in `SystemSettings` somehow -- either via a dedicated UI control for known keys, or via the generic "All System Settings" advanced table for the rest. Fixed = no SystemSettings row exists in the DB without a corresponding visible row on /settings.
13. [BUG-0044] `CpuAffinityService` actually reads its configuration from `SystemSettings` on worker startup -- the values configured under criterion 3 (temperature threshold, monitoring interval, cooling wait) take effect rather than being silently overridden by hardcoded defaults. Fixed = a worker boot produces zero `ERROR CpuAffinityService: Error loading configuration` lines, and changing a CPU-affinity SystemSettings row + restarting the worker changes the observed behavior.
14. `FfmpegLogLevel` (default `'error'`) controls the `-loglevel` argv token emitted by CommandComposer on every transcode ffmpeg spawn. Values whitelist: `quiet | fatal | error | warning | info | verbose | debug`. `POST /api/SystemSettings/FfmpegLogLevel` rejects non-whitelist values with 400. Command emitter reads DB fresh per invocation (db-is-authority). Default suppresses non-error stderr output so subprocess pipe cannot deadlock on warning floods (fleet-wide slowdown class from 2026-07-30 / 2026-08-05 subtitle DTS clusters).

## Status

IN PROGRESS

## Scope

```
Features/SystemSettings/**
```

## Files

| File | Role |
|------|------|
| Features/SystemSettings/SystemSettingsController.py | Flask Blueprint -- settings endpoints |
| Features/SystemSettings/SystemSettingsRepository.py | SystemSettings table queries |
| Templates/Settings.html | Settings UI page |

## Cross-Vertical Contract

### Columns the SystemSettings vertical WRITES

| Column | Written by |
|---|---|
| SystemSettings.* (all rows) | /Settings page upsert endpoints |

### Columns READS

| Column | Read by | Owner |
|---|---|---|
| (none externally) | SystemSettings is the read source for every other vertical's config | self |

### Stable function entry points

| Class.method | External caller(s) |
|---|---|
| SystemSettingsRepository.GetSystemSetting(Key) -> Optional[str] | Every vertical (db-is-authority; fresh read per call) |
| SystemSettingsRepository.UpsertSetting(Key, Value, DataType) -> None | UI + admin scripts |

### HTTP API surface

| Method + URL | Purpose |
|---|---|
| GET /Settings | Render settings page |
| POST /api/Settings/{Key} | Upsert one setting |
| GET /api/Settings | List all settings (admin) |

### What is EXPLICITLY NOT a contract

- The DataType column's allowed enum values -- expanding over time
- The /settings page UI layout per known-key -- per-vertical sections evolve
- Whether settings are cached -- consumers MUST treat reads as fresh
