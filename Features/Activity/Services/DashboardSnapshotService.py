from datetime import datetime, timezone
from typing import List, Dict, Optional

from Core.Database.DatabaseService import DatabaseService
from Core.DateTimeHelpers import AsAwareUtc, FormatDuration
from Features.Activity.Models.ActiveJobRow import ActiveJobRow
from Features.Activity.Models.WorkerTile import WorkerTile
from Features.Activity.Models.DashboardSnapshot import DashboardSnapshot
from Features.Activity.Services.ProgressSmoothingService import ProgressSmoothingService
from Features.Policy.ContentClassResolver import ContentClassResolver
from Features.Policy.SavingsEstimate import EstimateSavings
from Features.Policy.TierLadderRepository import TierLadderRepository
from Features.TranscodeJob.Emit.Plan import PlanFactory


# directive: activity-dashboard-solid | # see activity-dashboard-solid.C1
class DashboardSnapshotService:
    """Orchestrates a single DashboardSnapshot per poll. SRP: assembly only -- data lives in Repositories + Services it composes."""

    # directive: activity-dashboard-solid | # see activity-dashboard-solid.C1
    def __init__(self, Db: Optional[DatabaseService] = None):
        self.Db = Db or DatabaseService()
        StaleSec = self._GetIntSetting('StaleProgressThresholdSec', 15)
        HeartSec = self._GetIntSetting('HeartbeatStaleThresholdSec', 300)
        self.StaleSec = StaleSec
        self.HeartSec = HeartSec
        self.Smoother = ProgressSmoothingService(Db=self.Db, StaleSec=StaleSec)

    # directive: activity-dashboard-solid | # see activity-dashboard-solid.C1
    def _GetIntSetting(self, Key: str, Default: int) -> int:
        """Fresh DB read; never cached on the instance after construction's setting fetch (db-is-authority)."""
        Rows = self.Db.ExecuteQuery("SELECT SettingValue FROM SystemSettings WHERE SettingKey = %s LIMIT 1", (Key,))
        if not Rows:
            return Default
        try:
            return int(Rows[0]['SettingValue'])
        except (TypeError, ValueError):
            return Default

    # directive: transcode-worker-unification | # see activity.C5
    def BuildSnapshot(self) -> DashboardSnapshot:
        Workers = self._BuildWorkers()
        ActiveJobs = self._BuildActiveJobs()
        ActiveScans = self._BuildActiveScans()
        QueueCounts = self._BuildQueueCounts()
        BadgeState = self._BuildBadgeState(ActiveJobs)
        HungAttempts = self._BuildHungAttempts()
        ActiveQualityTests = self._BuildActiveQualityTests()
        ActiveLanguageJobs = self._BuildActiveLanguageJobs()
        LanguageSummary = self._BuildLanguageSummary()
        ProbeSummary = self._BuildProbeSummary()
        return DashboardSnapshot(
            Workers=Workers,
            ActiveJobs=ActiveJobs,
            ActiveScans=ActiveScans,
            QueueCounts=QueueCounts,
            BadgeState=BadgeState,
            HungAttempts=HungAttempts,
            ActiveQualityTests=ActiveQualityTests,
            ActiveLanguageJobs=ActiveLanguageJobs,
            LanguageSummary=LanguageSummary,
            ProbeSummary=ProbeSummary,
            StaleProgressThresholdSec=self.StaleSec,
            HeartbeatStaleThresholdSec=self.HeartSec,
        )

    # directive: ingest-pipeline-kiss -- probe backlog + per-worker probe activity for /Activity page
    def _BuildProbeSummary(self):
        Backlog = self.Db.ExecuteQuery(
            "SELECT "
            "  COUNT(*) FILTER (WHERE NeedsReprobe = TRUE) AS NeedsReprobe, "
            "  COUNT(*) FILTER (WHERE Resolution IS NULL AND COALESCE(FFprobeFailureCount, 0) < 3) AS FreshUnprobed, "
            "  COUNT(*) FILTER (WHERE COALESCE(FFprobeFailureCount, 0) >= 3) AS FailureCap, "
            "  COUNT(*) FILTER (WHERE LoudnessMeasuredAt > NOW() - INTERVAL '1 hour') AS ProbedLastHour "
            "FROM MediaFiles"
        )
        Workers = self.Db.ExecuteQuery(
            "SELECT w.WorkerName, w.Status, w.ProbeEnabled, "
            "  (SELECT COUNT(*) FROM ActiveJobs aj WHERE aj.WorkerName = w.WorkerName AND aj.JobType = 'Probe' AND aj.Status = 'Running') AS InFlightProbes "
            "FROM Workers w "
            "WHERE w.ProbeEnabled = TRUE "
            "ORDER BY w.WorkerName"
        )
        Row = (Backlog or [{}])[0]
        return {
            'NeedsReprobe': int(Row.get('needsreprobe') or 0),
            'FreshUnprobed': int(Row.get('freshunprobed') or 0),
            'FailureCap': int(Row.get('failurecap') or 0),
            'ProbedLastHour': int(Row.get('probedlasthour') or 0),
            'Workers': [
                {
                    'WorkerName': (W.get('workername') or ''),
                    'Status': (W.get('status') or ''),
                    'ProbeEnabled': bool(W.get('probeenabled')),
                    'InFlightProbes': int(W.get('inflightprobes') or 0),
                }
                for W in (Workers or [])
            ],
        }

    # directive: audio-language-detection | # directive: language-worker-progress-invariant
    def _BuildLanguageSummary(self):
        from Core.Database.DatabaseService import EscapeLikePattern
        NoAudioNeedle = '%' + EscapeLikePattern('no_audio_streams') + '%'
        Rows = self.Db.ExecuteQuery(
            "SELECT "
            "  (SELECT COUNT(*) FROM MediaFileLanguageDetections WHERE DetectedAt > NOW() - INTERVAL '10 minutes') AS Detected10m, "
            "  (SELECT COUNT(DISTINCT MediaFileId) FROM MediaFileLanguageDetections WHERE DetectedAt > NOW() - INTERVAL '10 minutes') AS Successful10m, "
            "  (SELECT MAX(DetectedAt) FROM MediaFileLanguageDetections) AS LastCompletedAt, "
            "  (SELECT COUNT(*) FROM MediaFiles WHERE (AudioLanguages IS NULL OR 'und' = ANY(string_to_array(LOWER(AudioLanguages),','))) "
            "     AND NOT EXISTS (SELECT 1 FROM MediaFileLanguageDetections d WHERE d.MediaFileId=Id) "
            "     AND StorageRootId IS NOT NULL AND RelativePath IS NOT NULL) AS Pending, "
            "  (SELECT COUNT(DISTINCT substring(Message from 'MediaFileId=([0-9]+)')) "
            "     FROM Logs WHERE FunctionName='NoAudioResolver' AND LogLevel='INFO' AND Timestamp > NOW() - INTERVAL '10 minutes') AS NoAudioDeleted10m, "
            "  (SELECT COUNT(DISTINCT substring(Message from 'MediaFileId=([0-9]+)')) "
            "     FROM Logs WHERE FunctionName='LanguageWorker' AND LogLevel IN ('WARNING','ERROR') "
            "     AND Message NOT LIKE %s ESCAPE '!' AND Timestamp > NOW() - INTERVAL '10 minutes') AS OtherErrors10m",
            (NoAudioNeedle,),
        )
        Workers = self.Db.ExecuteQuery(
            "SELECT WorkerName FROM Workers WHERE LanguageEnabled = TRUE AND Status = 'Online' ORDER BY WorkerName"
        )
        Row = (Rows or [{}])[0]
        Successful = int(Row.get('successful10m') or 0)
        NoAudio = int(Row.get('noaudiodeleted10m') or 0)
        OtherErr = int(Row.get('othererrors10m') or 0)
        Attempts = Successful + NoAudio + OtherErr
        Pct = round(100.0 * Successful / Attempts, 1) if Attempts > 0 else 0.0
        return {
            'Detected10m': int(Row.get('detected10m') or 0),
            'Successful10m': Successful,
            'NoAudioDeleted10m': NoAudio,
            'OtherErrors10m': OtherErr,
            'Attempts10m': Attempts,
            'SuccessPct10m': Pct,
            'LastCompletedAt': Row.get('lastcompletedat'),
            'Pending': int(Row.get('pending') or 0),
            'ActiveWorkers': [r.get('WorkerName') or r.get('workername') for r in (Workers or [])],
        }

    # directive: audio-language-detection
    def _BuildActiveLanguageJobs(self) -> List[Dict]:
        Rows = self.Db.ExecuteQuery(
            "SELECT aj.Id AS AjId, aj.WorkerName, aj.StartedAt, aj.QueueId AS MediaFileId, "
            "mf.FileName, mf.RelativePath, "
            "EXTRACT(EPOCH FROM (NOW() - aj.StartedAt))::int AS ElapsedSec "
            "FROM ActiveJobs aj "
            "LEFT JOIN MediaFiles mf ON mf.Id = aj.QueueId "
            "WHERE aj.ServiceName = 'LanguageService' AND aj.Status = 'Running' "
            "ORDER BY aj.StartedAt ASC"
        )
        Out = []
        for R in (Rows or []):
            Out.append({
                'MediaFileId': int(R['MediaFileId']) if R.get('MediaFileId') is not None else None,
                'FileName': R.get('FileName') or (R.get('RelativePath') or '').split('/')[-1],
                'WorkerName': R.get('WorkerName'),
                'StartedAt': R.get('StartedAt'),
                'ElapsedSec': int(R.get('ElapsedSec') or 0),
            })
        return Out

    # directive: transcode-worker-unification | # see activity.C5
    def _BuildActiveQualityTests(self):
        try:
            from Features.QualityTesting.QualityTestRepository import QualityTestRepository
            Rows = QualityTestRepository().GetRunningQualityTestProgress() or []
            return [dict(R) if not isinstance(R, dict) else R for R in Rows]
        except Exception:
            return []

    # directive: worker-runtime-state | # see admin-workers.C9
    def _BuildHungAttempts(self):
        """Return list of currently-hung attempts (worker-RuntimeState='Encoding' too long without progress)."""
        from Features.StuckJobDetection.HungEncodeDetector import IsHung
        ThresholdRows = self.Db.ExecuteQuery(
            "SELECT SettingValue FROM SystemSettings WHERE SettingKey = 'HungEncodeThresholdSec' LIMIT 1"
        )
        try:
            Threshold = int(ThresholdRows[0]['SettingValue']) if ThresholdRows else 600
        except (KeyError, ValueError, TypeError):
            Threshold = 600
        Rows = self.Db.ExecuteQuery(
            "SELECT w.WorkerName, w.RuntimeState, w.CurrentAttemptId, "
            "EXTRACT(EPOCH FROM (NOW() - w.LastHeartbeat))::int AS hb_age, "
            "EXTRACT(EPOCH FROM (NOW() - tp.LastProgressUpdate))::int AS prog_age, "
            "tq.FileName "
            "FROM Workers w "
            "LEFT JOIN TranscodeProgress tp ON tp.TranscodeAttemptId = w.CurrentAttemptId "
            "LEFT JOIN ActiveJobs aj ON aj.QueueId = w.CurrentAttemptId AND aj.WorkerName = w.WorkerName "
            "LEFT JOIN TranscodeQueue tq ON tq.Id = aj.QueueId "
            "WHERE w.Enabled = TRUE AND w.RuntimeState = 'Encoding' AND w.CurrentAttemptId IS NOT NULL"
        )
        Out = []
        for R in (Rows or []):
            if not IsHung(R.get('RuntimeState') or R.get('runtimestate'), R.get('hb_age'), R.get('prog_age'), Threshold):
                continue
            Out.append({
                'AttemptId': int(R['CurrentAttemptId']) if R.get('CurrentAttemptId') is not None else int(R['currentattemptid']),
                'WorkerName': R.get('WorkerName') or R.get('workername'),
                'FileName': R.get('FileName') or R.get('filename'),
                'MinutesStuck': int((int(R.get('hb_age') or 0)) / 60),
            })
        return Out

    # directive: activity-dashboard-solid | # see activity-dashboard-solid.C4
    def _BuildWorkers(self) -> List[WorkerTile]:
        """All Workers, with HeartbeatAgeSec derived from LastHeartbeat. Status field is verbatim. see activity-dashboard-solid.C4"""
        Now = datetime.now(timezone.utc)
        Rows = self.Db.ExecuteQuery(
            "SELECT WorkerName, Status, LastHeartbeat, TranscodeEnabled, RemuxEnabled, QualityTestEnabled, "
            "ScanEnabled, AcceptsInterlaced, nvenccapable, MaxConcurrentJobs "
            "FROM Workers WHERE COALESCE(Enabled, TRUE) = TRUE "
            "ORDER BY WorkerName"
        )
        Tiles: List[WorkerTile] = []
        for R in Rows:
            Lh = R.get('LastHeartbeat')
            Age = None
            if Lh is not None:
                Lh_ts = Lh if Lh.tzinfo else Lh.replace(tzinfo=timezone.utc)
                Age = int((Now - Lh_ts).total_seconds())
            Tiles.append(WorkerTile(
                WorkerName=R['WorkerName'],
                Status=str(R.get('Status') or 'Paused'),
                LastHeartbeat=Lh,
                HeartbeatAgeSec=Age,
                TranscodeEnabled=bool(R.get('TranscodeEnabled')),
                RemuxEnabled=bool(R.get('RemuxEnabled')),
                QualityTestEnabled=bool(R.get('QualityTestEnabled')),
                ScanEnabled=bool(R.get('ScanEnabled')),
                AcceptsInterlaced=bool(R.get('AcceptsInterlaced')),
                nvenccapable=bool(R.get('nvenccapable')),
                MaxConcurrentJobs=int(R.get('MaxConcurrentJobs') or 1),
            ))
        return Tiles

    # see policy.S9 -- the attempt's profile, the file's class and source resolution: the same encode row admission uses; only a re-encoded video has a target rate
    def _EstimatedSavingsBytes(self, R) -> Optional[int]:
        if PlanFactory().FromProcessingMode(R.get('ProcessingMode')).VideoOp != 'Reencode':
            return None
        ContentClass = ContentClassResolver(self.Db).Resolve(R.get('StorageRootId'), R.get('MediaFileId'))
        if ContentClass is None or not R.get('ProfileName') or not R.get('SourceResolutionCategory'):
            return None
        Encode = TierLadderRepository(self.Db).GetEncodeRow(R['ProfileName'], ContentClass, R['SourceResolutionCategory'])
        if Encode is None:
            return None
        Estimate = EstimateSavings(R.get('FileSize'), R.get('DurationMinutes'), Encode.TargetKbps, R.get('AudioBitrateKbps'))
        return None if Estimate is None else Estimate.SavedBytes

    # directive: worker-runtime-state | # see activity.S4
    def _BuildActiveJobs(self) -> List[ActiveJobRow]:
        """ActiveJobs joined via MediaFileId to latest in-flight TranscodeAttempt + TranscodeProgress."""
        Rows = self.Db.ExecuteQuery(
            "SELECT aj.Id AS AjId, aj.WorkerName, aj.ServiceName, aj.StartedAt, "
            "tq.MediaFileId, tq.FileName, tq.SizeMB, tq.ProcessingMode, tq.SizeBytes, "
            "lta.Id AS AttemptId, lta.ProfileName, "
            "tp.ProgressPercent, tp.CurrentFrame, tp.TotalFrames, tp.CurrentSpeed, tp.LastProgressUpdate, tp.CurrentPhase, "
            "mf.ResolutionCategory AS SourceResolutionCategory, mf.Codec AS SourceCodec, "
            "mf.StorageRootId, mf.FileSize, mf.DurationMinutes, mf.AudioBitrateKbps, "
            "COALESCE(NULLIF(pt.TranscodeDownTo,''), p.TargetResolutionCategory) AS TargetResolutionCategory, "
            "p.Codec AS TargetCodec "
            "FROM ActiveJobs aj "
            "LEFT JOIN TranscodeQueue tq ON tq.Id = aj.QueueId "
            "LEFT JOIN LATERAL ("
            "  SELECT Id, ProfileName FROM TranscodeAttempts "
            "  WHERE MediaFileId = tq.MediaFileId AND Success IS NULL "
            "  ORDER BY Id DESC LIMIT 1"
            ") lta ON TRUE "
            "LEFT JOIN TranscodeProgress tp ON tp.TranscodeAttemptId = lta.Id "
            "LEFT JOIN MediaFiles mf ON mf.Id = tq.MediaFileId "
            "LEFT JOIN Profiles p ON p.ProfileName = lta.ProfileName "
            "LEFT JOIN LATERAL ("
            "  SELECT TranscodeDownTo FROM ProfileThresholds "
            "  WHERE ProfileId = p.Id AND Resolution = mf.ResolutionCategory "
            "  ORDER BY (ContentClass = p.ContentClass) DESC, Id ASC LIMIT 1"
            ") pt ON TRUE "
            "ORDER BY aj.StartedAt ASC"
        )
        Out: List[ActiveJobRow] = []
        Now = datetime.now(timezone.utc)
        for R in Rows:
            RawAttemptId = R.get('AttemptId')
            if RawAttemptId is None:
                continue
            AttemptId = int(RawAttemptId)
            Fps, Speed, Eta = self.Smoother.SmoothForAttempt(AttemptId)
            IsStale = (Fps is None)
            EstSavings = self._EstimatedSavingsBytes(R)
            ClaimedAt = R.get('StartedAt')
            ElapsedStr = None
            if ClaimedAt is not None:
                ElapsedStr = FormatDuration((Now - AsAwareUtc(ClaimedAt)).total_seconds())
            Out.append(ActiveJobRow(
                AttemptId=AttemptId,
                MediaFileId=int(R['MediaFileId']) if R.get('MediaFileId') is not None else None,
                FileName=R.get('FileName') or '',
                WorkerName=R.get('WorkerName'),
                ProfileName=R.get('ProfileName'),
                SizeMB=float(R['SizeMB']) if R.get('SizeMB') is not None else None,
                ProgressPercent=int(R['ProgressPercent']) if R.get('ProgressPercent') is not None else None,
                SmoothedFPS=Fps,
                SmoothedSpeed=Speed,
                EtaSeconds=Eta,
                ServiceName=R.get('ServiceName'),
                ClaimedAt=R.get('StartedAt'),
                IsStale=IsStale,
                ProcessingMode=R.get('ProcessingMode'),
                SourceResolutionCategory=R.get('SourceResolutionCategory'),
                TargetResolutionCategory=str(R.get('TargetResolutionCategory')) if R.get('TargetResolutionCategory') is not None else None,
                SourceCodec=R.get('SourceCodec'),
                TargetCodec=R.get('TargetCodec'),
                EstimatedSavingsBytes=EstSavings,
                CurrentPhase=R.get('CurrentPhase'),
                Elapsed=ElapsedStr,
            ))
        return Out

    # directive: worker-runtime-state | # see activity.C3
    def _BuildActiveScans(self) -> List[Dict]:
        """Drive / Worker / Phase / Progress / Files / ETA for the Active Scans table."""
        Rows = self.Db.ExecuteQuery(
            "SELECT WorkerName, CurrentDirectory AS Drive, Phase, "
            "ProcessedFiles, TotalFiles, Progress AS PercentComplete, "
            "StartTime "
            "FROM ScanJobs WHERE Status = 'Running' "
            "ORDER BY WorkerName ASC"
        )
        from datetime import datetime, timezone
        Now = datetime.now(timezone.utc)
        Out = []
        for R in (Rows or []):
            Processed = R.get('ProcessedFiles')
            Total = R.get('TotalFiles')
            StartTime = R.get('StartTime')
            EtaSec = None
            if StartTime is not None and Processed and Total and int(Total) > int(Processed):
                StartTs = StartTime if StartTime.tzinfo else StartTime.replace(tzinfo=timezone.utc)
                Elapsed = (Now - StartTs).total_seconds()
                if Elapsed > 0 and int(Processed) > 0:
                    EtaSec = int((Elapsed / int(Processed)) * (int(Total) - int(Processed)))
            Out.append({
                'Drive': R.get('Drive'),
                'WorkerName': R.get('WorkerName'),
                'Phase': R.get('Phase'),
                'PercentComplete': float(R['PercentComplete']) if R.get('PercentComplete') is not None else None,
                'FilesProcessed': int(Processed) if Processed is not None else None,
                'FilesTotal': int(Total) if Total is not None else None,
                'EtaSeconds': EtaSec,
            })
        return Out

    # directive: activity-dashboard-solid | # see activity-dashboard-solid.C1
    def _BuildQueueCounts(self) -> Dict[str, int]:
        """Counts for the badge state. Cheap aggregates only -- no per-row work."""
        Counts = {}
        Rows = self.Db.ExecuteQuery(
            "SELECT ProcessingMode, COUNT(*) AS n FROM TranscodeQueue "
            "WHERE Status = 'Pending' GROUP BY ProcessingMode"
        )
        for R in Rows:
            Mode = R.get('ProcessingMode') or 'Transcode'
            Counts[Mode] = int(R['n'])
        return Counts

    # directive: activity-dashboard-solid | # see activity-dashboard-solid.C1
    def _BuildBadgeState(self, ActiveJobs: List[ActiveJobRow]) -> Dict[str, int]:
        """Top-of-page badges: active job count, failed-jobs count (from Cluster A repository), QT in-flight."""
        FailedCount = 0
        try:
            from Features.FailureAccounting.Repositories.FailedJobsRepository import FailedJobsRepository
            FailedCount = FailedJobsRepository().CountCapped()
        except Exception:
            FailedCount = 0
        QtInFlight = int(self.Db.ExecuteQuery(
            "SELECT COUNT(*) AS n FROM QualityTestingQueue WHERE Status = 'Running'"
        )[0]['n'])
        return {
            'ActiveJobs': len(ActiveJobs),
            'FailedJobs': FailedCount,
            'QualityTestsInFlight': QtInFlight,
        }
