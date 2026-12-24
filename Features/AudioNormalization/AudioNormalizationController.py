import json
import time

from flask import Blueprint, request, jsonify, render_template

from Core.Database.DatabaseService import DatabaseService
from Core.Logging.LoggingService import LoggingService

# directive: worker-runtime-state
_AudioBackfillStatus = {'Running': False, 'Total': 0, 'Completed': 0, 'StartedAt': None, 'FinishedAt': None, 'DurationSec': None, 'LastError': None}


# directive: worker-runtime-state
def _SpawnAudioBackfill():
    import threading
    def _Run():
        Status = _AudioBackfillStatus
        Status['Running'] = True
        Status['Completed'] = 0
        Status['StartedAt'] = time.strftime('%Y-%m-%dT%H:%M:%S')
        Status['FinishedAt'] = None
        Status['DurationSec'] = None
        Status['LastError'] = None
        StartedAt = time.time()
        try:
            Rows = DatabaseService().ExecuteQuery("SELECT Id FROM MediaFiles")
            Ids = [int(R['Id'] if 'Id' in R else R['id']) for R in (Rows or [])]
            Status['Total'] = len(Ids)
            from Features.AudioNormalization.AudioVertical import AudioVertical
            Vertical = AudioVertical()
            ChunkSize = 500
            for I in range(0, len(Ids), ChunkSize):
                Vertical.RecomputeFor(Ids[I:I + ChunkSize])
                Status['Completed'] = min(I + ChunkSize, len(Ids))
            Status['FinishedAt'] = time.strftime('%Y-%m-%dT%H:%M:%S')
            Status['DurationSec'] = round(time.time() - StartedAt, 2)
            LoggingService.LogInfo(f"AudioVertical backfill complete for {len(Ids)} files in {Status['DurationSec']}s", 'AudioComplianceRulesUpdated', '_SpawnAudioBackfill')
        except Exception as Ex:
            Status['LastError'] = str(Ex)
            LoggingService.LogException("AudioVertical backfill failed", Ex, 'AudioComplianceRulesUpdated', '_SpawnAudioBackfill')
        finally:
            Status['Running'] = False
    threading.Thread(target=_Run, daemon=True, name='AudioBackfill').start()
from Features.AudioNormalization.AudioPolicyAdmissionGate import AudioPolicyAdmissionGate
from Features.AudioNormalization.Repositories.AudioNormalizationConfigRepository import (
    AudioNormalizationConfigRepository,
)
from Features.AudioNormalization.Services.AudioOperatorReviewService import (
    AudioOperatorReviewService,
)
from Features.AudioNormalization.Services.AudioRemeasurementService import (
    AudioRemeasurementService,
)


DASHBOARD_SUMMARY_SQL = (
    "SELECT LibraryId, UniformCount, AcceptableCount, DeviantCount, TotalCount "
    "FROM v_audio_consistency_summary ORDER BY LibraryId"
)


UPSERT_POLICY_SQL = (
    "INSERT INTO AudioNormalizationConfig ("
    "Scope, ScopeKey, Enabled, TargetLra, LoudnessTolerance, EmitTracks, "
    "UngainablePolicy, EnableSpeechLanguageDetection, LanguageDefault, "
    "PreVerticalReNormalizePolicy, LoudnessMode, LastUpdated"
    ") VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, NOW()) "
    "ON CONFLICT (Scope, COALESCE(ScopeKey, '')) DO UPDATE SET "
    "Enabled = EXCLUDED.Enabled, "
    "TargetLra = EXCLUDED.TargetLra, "
    "LoudnessTolerance = EXCLUDED.LoudnessTolerance, "
    "LoudnessMode = EXCLUDED.LoudnessMode, "
    "EmitTracks = EXCLUDED.EmitTracks, "
    "UngainablePolicy = EXCLUDED.UngainablePolicy, "
    "EnableSpeechLanguageDetection = EXCLUDED.EnableSpeechLanguageDetection, "
    "LanguageDefault = EXCLUDED.LanguageDefault, "
    "PreVerticalReNormalizePolicy = EXCLUDED.PreVerticalReNormalizePolicy, "
    "LastUpdated = NOW()"
)


from Features.AudioNormalization.AudioNormalizationConfigValidator import (
    PRE_VERTICAL_POLICY_VALUES,
    ValidatePreVerticalPolicy,
)


# directive: perfect-audio-vertical | # see perfect-audio-vertical.C10
class AudioNormalizationController:
    """Flask blueprint for /AudioNormalization GUI + API; envelope {Success, Message, Data} per error-ux."""

    # directive: perfect-audio-vertical | # see perfect-audio-vertical.C10
    def __init__(self):
        """Construct services + register routes."""
        self.Repository = AudioNormalizationConfigRepository()
        self.Review = AudioOperatorReviewService()
        self.Remeasurement = AudioRemeasurementService()
        self.Gate = AudioPolicyAdmissionGate()
        self.Blueprint = Blueprint('audio_normalization', __name__)
        self._RegisterRoutes()

    # directive: audio-review-queue-grouping | # see audio-normalization.C6
    def _TriggerRecompute(self, MediaFileIds):
        """Hand the cleared MediaFile ids to QueueManagementBusinessService.RecomputeForFiles so each lands in its correct WorkBucket."""
        if not MediaFileIds:
            return
        try:
            from Features.TranscodeQueue.QueueManagementBusinessService import QueueManagementBusinessService
            QueueManagementBusinessService().RecomputeForFiles(list(MediaFileIds))
        except Exception as Ex:
            LoggingService.LogException(
                "Recompute trigger post-review-resolve failed", Ex,
                "AudioNormalizationController", "_TriggerRecompute",
            )

    # directive: perfect-audio-vertical | # see perfect-audio-vertical.C10
    def _RegisterRoutes(self):
        """Wire GET /AudioNormalization, GET/POST API endpoints."""

        # directive: perfect-audio-vertical | # see perfect-audio-vertical.C10
        @self.Blueprint.route('/AudioNormalization', methods=['GET'])
        def render_page():
            """Render the Settings + Dashboard + Review tabbed page."""
            return render_template('AudioNormalization.html')

        # directive: perfect-audio-vertical | # see perfect-audio-vertical.C10
        @self.Blueprint.route('/api/AudioNormalization/Settings', methods=['GET'])
        def list_settings():
            """List every AudioNormalizationConfig row across all scopes."""
            try:
                Rows = []
                for Scope in ('global', 'library', 'folder', 'item'):
                    Rows.extend(self.Repository.ListByScope(Scope))
                return jsonify({'Success': True, 'Message': 'OK', 'Data': {'Rows': Rows}})
            except Exception as Ex:
                LoggingService.LogException("Failed listing audio policies", Ex,
                                            "AudioNormalizationController", "list_settings")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        # directive: perfect-audio-vertical | # see perfect-audio-vertical.C10
        @self.Blueprint.route('/api/AudioNormalization/Settings', methods=['POST'])
        def upsert_settings():
            """Insert or update a policy row at any scope."""
            try:
                Body = request.get_json(force=True, silent=True) or {}
                Args = (
                    Body.get('Scope', 'global'),
                    Body.get('ScopeKey'),
                    bool(Body.get('Enabled', True)),
                    Body.get('TargetLra'),
                    float(Body.get('LoudnessTolerance', 3.0)),
                    json.dumps(Body.get('EmitTracks') or []),
                    Body.get('UngainablePolicy', 'adaptive'),
                    bool(Body.get('EnableSpeechLanguageDetection', False)),
                    Body.get('LanguageDefault', 'eng'),
                    ValidatePreVerticalPolicy(Body.get('PreVerticalReNormalizePolicy', 'lazy')),
                    Body.get('LoudnessMode'),
                )
                from Features.AudioNormalization.AudioPolicyTracks import AudioPolicyTracksError, LoudnessMode, OriginalTargetLufs, ValidateEmitTracks
                try:
                    ValidateEmitTracks(Body.get('EmitTracks'))  # see audio-normalization.C45 -- only contract keys are stored
                    OriginalTargetLufs(Body)
                    LoudnessMode(Body)  # see audio-normalization.C47
                except AudioPolicyTracksError as PolicyEx:
                    return jsonify({'Success': False, 'Message': str(PolicyEx), 'Data': {}}), 400
                if float(Body.get('LoudnessTolerance', 3.0)) <= 0:
                    return jsonify({'Success': False, 'Message': 'LoudnessTolerance must be above 0 LU', 'Data': {}}), 400
                DatabaseService().ExecuteNonQuery(UPSERT_POLICY_SQL, Args)
                _SpawnAudioBackfill()  # see audio-normalization.C44 -- writer-owns-cascade: the policy feeds AudioVertical
                return jsonify({'Success': True, 'Message': 'Saved; audio compliance recompute started', 'Data': {}})
            except Exception as Ex:
                LoggingService.LogException("Failed upserting audio policy", Ex,
                                            "AudioNormalizationController", "upsert_settings")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        # directive: perfect-audio-vertical | # see perfect-audio-vertical.C15
        @self.Blueprint.route('/api/AudioNormalization/Dashboard', methods=['GET'])
        def dashboard():
            """Return the v_audio_consistency_summary band breakdown per library."""
            try:
                Rows = DatabaseService().ExecuteQuery(DASHBOARD_SUMMARY_SQL)
                return jsonify({'Success': True, 'Message': 'OK', 'Data': {'Libraries': Rows}})
            except Exception as Ex:
                LoggingService.LogException("Failed dashboard query", Ex,
                                            "AudioNormalizationController", "dashboard")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        # directive: audio-review-queue-grouping | # see audio-normalization.C6
        @self.Blueprint.route('/api/AudioNormalization/Review', methods=['GET'])
        def review_queue():
            """Return grouped review queue: one group per AdmissionDeferReason with counts + samples."""
            try:
                Groups = self.Review.GroupedSummary()
                Total = sum(int(G.get('Total') or 0) for G in Groups)
                return jsonify({'Success': True, 'Message': 'OK',
                                'Data': {'Count': Total, 'Groups': Groups}})
            except Exception as Ex:
                LoggingService.LogException("Failed review queue", Ex,
                                            "AudioNormalizationController", "review_queue")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        # directive: perfect-audio-vertical | # see perfect-audio-vertical.C6
        @self.Blueprint.route('/api/AudioNormalization/Review/<int:media_file_id>/Resolve', methods=['POST'])
        def resolve_review(media_file_id):
            """Clear AdmissionDeferReason for a held-for-review MediaFile + trigger recompute."""
            try:
                self.Review.ResolveReview(media_file_id)
                self._TriggerRecompute([media_file_id])
                return jsonify({'Success': True, 'Message': 'Resolved', 'Data': {}})
            except Exception as Ex:
                LoggingService.LogException("Failed resolving review", Ex,
                                            "AudioNormalizationController", "resolve_review")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        # directive: audio-vertical-converge-to-zero | # see directive.md Z1
        @self.Blueprint.route('/api/AudioNormalization/Review/Resolve', methods=['POST'])
        def bulk_resolve_review():
            """Dispatch the correct bulk action per defer reason: clear / re-measure / re-enrich. Recompute fires when the file becomes admittable again."""
            try:
                Body = request.get_json(force=True, silent=True) or {}
                Reason = (Body.get('AdmissionDeferReason') or '').strip()
                Result = self.Review.BulkActionByReason(Reason)
                Ids = Result.get('Ids') or []
                ActionVerb = Result.get('ActionVerb')
                if ActionVerb == 'clear_and_recompute':
                    self._TriggerRecompute(Ids)
                Count = Result.get('Cleared') or Result.get('Marked') or 0
                return jsonify({'Success': True, 'Message': f"{ActionVerb}: {Count}", 'Data': Result})
            except ValueError as Ex:
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 400
            except Exception as Ex:
                LoggingService.LogException("Failed bulk resolve review", Ex,
                                            "AudioNormalizationController", "bulk_resolve_review")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        # directive: perfect-audio-vertical | # see perfect-audio-vertical.C19
        @self.Blueprint.route('/api/AudioNormalization/EnrichmentQueue/Status', methods=['GET'])
        def enrichment_status():
            """Return the count of pending speech-language enrichment jobs."""
            try:
                Rows = DatabaseService().ExecuteQuery(
                    "SELECT COUNT(*) AS Cnt FROM MediaFiles "
                    "WHERE AdmissionDeferReason = 'awaiting_speech_enrichment'"
                )
                Cnt = int(Rows[0]['cnt']) if Rows else 0
                return jsonify({'Success': True, 'Message': 'OK',
                                'Data': {'Pending': Cnt}})
            except Exception as Ex:
                LoggingService.LogException("Failed enrichment status", Ex,
                                            "AudioNormalizationController", "enrichment_status")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        # directive: perfect-audio-vertical | # see perfect-audio-vertical.C12
        @self.Blueprint.route('/api/AudioNormalization/SnapshotPolicies', methods=['POST'])
        def snapshot_policies():
            """Manually trigger the gate's BackfillRecentInserts to snapshot AudioPolicyJson on new queue rows."""
            try:
                self.Gate.BackfillRecentInserts()
                return jsonify({'Success': True, 'Message': 'Snapshot applied', 'Data': {}})
            except Exception as Ex:
                LoggingService.LogException("Failed snapshot trigger", Ex,
                                            "AudioNormalizationController", "snapshot_policies")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        @self.Blueprint.route('/api/AudioNormalization/Rules', methods=['GET'])
        # directive: audio-dialog-boost-real | # see audio-normalization.C8
        def get_audio_rules():
            from Features.AudioNormalization.Repositories.AudioComplianceRulesRepository import AudioComplianceRulesRepository
            try:
                Data = AudioComplianceRulesRepository().GetRules()
                return jsonify({'Success': True, 'Data': Data}), 200
            except RuntimeError as Ex:
                return jsonify({'Success': False, 'Message': str(Ex)}), 500

        @self.Blueprint.route('/api/AudioNormalization/Rules', methods=['PUT'])
        # directive: audio-dialog-boost-real | # see audio-normalization.C8
        def update_audio_rules():
            from Features.AudioNormalization.Repositories.AudioComplianceRulesRepository import AudioComplianceRulesRepository, RULE_FIELDS
            Body = request.get_json(silent=True) or {}
            Missing = [F for F in RULE_FIELDS if F not in Body]
            if Missing:
                return jsonify({'Success': False, 'Message': f'Missing fields: {",".join(Missing)}'}), 400
            try:
                Payload = {
                    'TargetIntegratedLufs': float(Body['TargetIntegratedLufs']),
                    'TargetTruePeakDbtp': float(Body['TargetTruePeakDbtp']),
                    'AcceptableAudioCodecsCsv': str(Body['AcceptableAudioCodecsCsv']).strip(),
                    'DialogBoostTargetLufs': float(Body['DialogBoostTargetLufs']),
                    'DialogBoostTargetLra': float(Body['DialogBoostTargetLra']),
                    'SampleLimitHeadroomDb': float(Body['SampleLimitHeadroomDb']),
                    'Track0Codec': str(Body['Track0Codec']).strip().lower(),
                    'Track1Codec': str(Body['Track1Codec']).strip().lower(),
                    'Track0BitratePerChannelKbps': int(Body['Track0BitratePerChannelKbps']),
                    'Track0MinPerChannelKbps': int(Body['Track0MinPerChannelKbps']),
                    'Track1StereoBitrateKbps': int(Body['Track1StereoBitrateKbps']),
                    'Track1VocalsRmsFallbackDbfs': float(Body['Track1VocalsRmsFallbackDbfs']),
                    'VocalsBoostDb': float(Body['VocalsBoostDb']),
                    'InstrumentalAttenDb': float(Body['InstrumentalAttenDb']),
                    'PremixCompressorThreshold': float(Body['PremixCompressorThreshold']),
                    'PremixCompressorRatio': float(Body['PremixCompressorRatio']),
                    'PremixCompressorMakeupDb': float(Body['PremixCompressorMakeupDb']),
                    'PremixDynaudnormFrameLen': int(Body['PremixDynaudnormFrameLen']),
                    'PremixDynaudnormGaussSize': int(Body['PremixDynaudnormGaussSize']),
                }
            except (TypeError, ValueError) as Ex:
                return jsonify({'Success': False, 'Message': f'Field had wrong type: {Ex}'}), 400
            if not Payload['AcceptableAudioCodecsCsv']:
                return jsonify({'Success': False, 'Message': 'AcceptableAudioCodecsCsv is required'}), 400
            if Payload['TargetTruePeakDbtp'] > 0:
                return jsonify({'Success': False, 'Message': 'TargetTruePeakDbtp must be <= 0 dBTP'}), 400
            # directive: audio-dialog-boost-real | # see audio-normalization.C8
            from Features.AudioNormalization.AudioFilterEmitter import MIN_TRANSPARENT_KBPS_PER_CH
            if Payload['Track0BitratePerChannelKbps'] < MIN_TRANSPARENT_KBPS_PER_CH:
                return jsonify({'Success': False, 'Message': f'Track0BitratePerChannelKbps must be >= {MIN_TRANSPARENT_KBPS_PER_CH} (transparent floor for AAC-LC/Opus)'}), 400
            if Payload['Track0MinPerChannelKbps'] < MIN_TRANSPARENT_KBPS_PER_CH:
                return jsonify({'Success': False, 'Message': f'Track0MinPerChannelKbps must be >= {MIN_TRANSPARENT_KBPS_PER_CH} (transparent floor for AAC-LC/Opus)'}), 400
            # directive: audio-dialog-boost-real | # see audio-normalization.C8
            AcceptableSet = {C.strip().lower() for C in Payload['AcceptableAudioCodecsCsv'].split(',') if C.strip()}
            for TrackCodecField in ('Track0Codec', 'Track1Codec'):
                CodecValue = Payload[TrackCodecField]
                if CodecValue and CodecValue not in AcceptableSet:
                    return jsonify({'Success': False, 'Message': f"{TrackCodecField}='{CodecValue}' must appear in AcceptableAudioCodecsCsv ('{Payload['AcceptableAudioCodecsCsv']}'). Mismatch would make every output with '{CodecValue}' fail the audio rule again."}), 400
            AudioComplianceRulesRepository().UpdateRules(Payload)
            LoggingService.LogInfo(
                f"AudioComplianceRules updated: {Payload}",
                'AudioNormalizationController', 'update_audio_rules',
            )
            _SpawnAudioBackfill()
            return jsonify({'Success': True, 'Message': 'Saved; library recompute kicked off in background.'}), 200

        # directive: worker-runtime-state
        @self.Blueprint.route('/api/AudioNormalization/Rules/BackfillStatus', methods=['GET'])
        # directive: audio-dialog-boost-real | # see audio-normalization.C8
        def audio_rules_backfill_status():
            return jsonify({'Success': True, 'Data': dict(_AudioBackfillStatus)}), 200

        @self.Blueprint.route('/api/AudioNormalization/PreviewChains', methods=['GET'])
        # directive: audio-dialog-boost-real | # see audio-normalization.C8
        def preview_chains():
            from Features.AudioNormalization.Repositories.AudioComplianceRulesRepository import AudioComplianceRulesRepository
            from Features.AudioNormalization.AudioFilterEmitter import _BuildTrack0Chain, _BuildDialogBoostLoudnormFilter, _DbToLinear
            try:
                R = AudioComplianceRulesRepository().GetRules()
            except Exception as Ex:
                return jsonify({'Success': False, 'Message': str(Ex)}), 500
            PlaceholderSrc = type('PreviewMediaFile', (), {
                'SourceIntegratedLufs': -24.0,
                'SourceLoudnessRangeLU': 8.0,
                'SourceTruePeakDbtp': -3.0,
                'SourceIntegratedThresholdLufs': -34.0,
            })()
            Track0Chain = _BuildTrack0Chain(PlaceholderSrc, R['TargetIntegratedLufs'], R['TargetTruePeakDbtp'], R['SampleLimitHeadroomDb'])
            EffectiveTp = float(R['TargetTruePeakDbtp']) - float(R['SampleLimitHeadroomDb'])
            SampleLimit = _DbToLinear(EffectiveTp)
            Track1Loudnorm = _BuildDialogBoostLoudnormFilter(R['DialogBoostTargetLufs'], R['DialogBoostTargetLra'], EffectiveTp)
            Track1Filter = Track1Loudnorm + f",alimiter=level_in=1:level_out=1:limit={SampleLimit:.4f}:attack=1:release=50:level=false"
            PremixFilter = (
                f"[vocals]volume=+{float(R['VocalsBoostDb']):.1f}dB[v];"
                f"[instrumental]volume=-{float(R['InstrumentalAttenDb']):.1f}dB[i];"
                f"[v][i]amix=inputs=2:duration=longest:dropout_transition=0[mix];"
                f"[mix]acompressor=threshold={float(R['PremixCompressorThreshold']):.3f}:ratio={float(R['PremixCompressorRatio']):.1f}:attack=8:release=120:makeup={float(R['PremixCompressorMakeupDb']):.1f}:knee=4,"
                f"dynaudnorm=f={int(R['PremixDynaudnormFrameLen'])}:g={int(R['PremixDynaudnormGaussSize'])}:p=0.7:m=8"
            )
            return jsonify({'Success': True, 'Data': {
                'Track0': {
                    'Codec': f"{R.get('Track0Codec', 'aac')} @ {R['Track0BitratePerChannelKbps']} kbps/ch (min {R['Track0MinPerChannelKbps']} kbps/ch)",
                    'Filter': Track0Chain,
                    'PlaceholderSource': 'measured_I=-24, LRA=8, TP=-3 (typical; per-file values substituted at encode)',
                },
                'Track1': {
                    'PreEncode': 'Demucs htdemucs on cuda|xpu|cpu (auto-detected) -> vocals.wav + instrumental.wav (+ RMS measurement)',
                    'Premix': PremixFilter,
                    'Codec': f"{R.get('Track1Codec', 'aac')} stereo @ {R['Track1StereoBitrateKbps']} kbps",
                    'Filter': Track1Filter,
                    'FallbackGate': f"skip Track 1 when vocals-stem RMS <= {R['Track1VocalsRmsFallbackDbfs']} dBFS",
                },
            }}), 200


# directive: perfect-audio-vertical | # see perfect-audio-vertical.C10
def BuildBlueprint():
    """Module-level factory returning a registered Flask Blueprint for WebService.Main."""
    return AudioNormalizationController().Blueprint
