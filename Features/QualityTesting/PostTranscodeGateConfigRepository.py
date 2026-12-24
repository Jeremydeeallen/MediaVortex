from typing import Optional
from Core.Database.BaseRepository import BaseRepository
from Core.Logging.LoggingService import LoggingService
from Features.QualityTesting.Models.PostTranscodeGateConfigModel import PostTranscodeGateConfigModel


class PostTranscodeGateConfigRepository(BaseRepository):
    """Single-row scalar config for the post-transcode disposition gate.

    Always reads/writes Id=1 (enforced by table CHECK). No caching -- every
    disposition decision reads fresh per the standing rule against cached
    DB-backed settings.
    """

    # see fail-loud.md -- the /settings gate row is the only source; a missing row or failed read raises, never defaults
    def Get(self) -> PostTranscodeGateConfigModel:
        Rows = self.ExecuteQuery(
            "SELECT Id, VmafAutoReplaceMinThreshold, "
            "WhenVmafUnavailable, QualityTestEnabled, MaxRequeueAttempts, "
            "WorkerHeartbeatWindowSec, "
            "MinConfidenceSampleCount, MinConfidencePassRate, SigmaMargin, "
            "LastUpdated "
            "FROM PostTranscodeGateConfig WHERE Id = 1"
        )
        if not Rows:
            raise LookupError("PostTranscodeGateConfig row Id=1 is missing; seed it with Scripts/SQLScripts/AddPostTranscodeDisposition.py")
        R = Rows[0]
        return PostTranscodeGateConfigModel(
            Id=R['Id'],
            VmafAutoReplaceMinThreshold=float(R['VmafAutoReplaceMinThreshold']),
            WhenVmafUnavailable=R['WhenVmafUnavailable'],
            QualityTestEnabled=bool(R['QualityTestEnabled']),
            MaxRequeueAttempts=int(R['MaxRequeueAttempts']),
            WorkerHeartbeatWindowSec=int(R['WorkerHeartbeatWindowSec']),
            MinConfidenceSampleCount=int(R['MinConfidenceSampleCount']),
            MinConfidencePassRate=float(R['MinConfidencePassRate']),
            SigmaMargin=float(R['SigmaMargin']),
            LastUpdated=R['LastUpdated'],
        )

    # directive: transcode-flow-canonical | # see post-transcode-disposition.C26
    def Update(self, VmafAutoReplaceMinThreshold: Optional[float] = None,
               WhenVmafUnavailable: Optional[str] = None,
               QualityTestEnabled: Optional[bool] = None,
               MinConfidenceSampleCount: Optional[int] = None,
               MinConfidencePassRate: Optional[float] = None,
               SigmaMargin: Optional[float] = None) -> bool:
        try:
            Sets = []
            Values = []
            if VmafAutoReplaceMinThreshold is not None:
                Sets.append("VmafAutoReplaceMinThreshold = %s")
                Values.append(float(VmafAutoReplaceMinThreshold))
            if WhenVmafUnavailable is not None:
                if WhenVmafUnavailable not in ('block', 'bypass'):
                    LoggingService.LogError(
                        f"Update rejected: WhenVmafUnavailable={WhenVmafUnavailable!r} "
                        f"must be 'block' or 'bypass'",
                        "PostTranscodeGateConfigRepository", "Update",
                    )
                    return False
                Sets.append("WhenVmafUnavailable = %s")
                Values.append(WhenVmafUnavailable)
            if QualityTestEnabled is not None:
                Sets.append("QualityTestEnabled = %s")
                Values.append(bool(QualityTestEnabled))
            if MinConfidenceSampleCount is not None:
                Count = int(MinConfidenceSampleCount)
                if Count < 1:
                    LoggingService.LogError(f"Update rejected: MinConfidenceSampleCount={Count} must be >= 1", "PostTranscodeGateConfigRepository", "Update")
                    return False
                Sets.append("MinConfidenceSampleCount = %s")
                Values.append(Count)
            if MinConfidencePassRate is not None:
                Rate = float(MinConfidencePassRate)
                if not (0.0 <= Rate <= 1.0):
                    LoggingService.LogError(f"Update rejected: MinConfidencePassRate={Rate} must be in [0.0,1.0]", "PostTranscodeGateConfigRepository", "Update")
                    return False
                Sets.append("MinConfidencePassRate = %s")
                Values.append(Rate)
            if SigmaMargin is not None:
                Sigma = float(SigmaMargin)
                if Sigma < 0.0:
                    LoggingService.LogError(f"Update rejected: SigmaMargin={Sigma} must be >= 0.0", "PostTranscodeGateConfigRepository", "Update")
                    return False
                Sets.append("SigmaMargin = %s")
                Values.append(Sigma)
            if not Sets:
                return True
            Sets.append("LastUpdated = NOW()")
            Query = f"UPDATE PostTranscodeGateConfig SET {', '.join(Sets)} WHERE Id = 1"
            self.ExecuteNonQuery(Query, tuple(Values))
            return True
        except Exception as Ex:
            LoggingService.LogException(
                "Update failed", Ex, "PostTranscodeGateConfigRepository", "Update",
            )
            return False
