# directive: target-policy-1a-tables | # see policy.W3, policy.C7 -- LadderCells keyed (tier, class, source resolution, frame-rate class); read fresh per call
from dataclasses import dataclass
from typing import List, Optional

from Core.Database.DatabaseService import DatabaseService


@dataclass(frozen=True)
# directive: target-policy-1a-tables | # see policy.W3
class LadderCell:
    Id: int
    QualityTier: int
    ContentClass: str
    SourceResolution: str
    FrameRateClass: str
    TargetResolution: str
    TargetKbps: int
    IcqQ: Optional[int]
    VmafMax: Optional[float]


_COLUMNS = "Id, QualityTier, ContentClass, SourceResolution, FrameRateClass, TargetResolution, TargetKbps, IcqQ, VmafMax"


# directive: target-policy-1a-tables | # see policy.W3
def _Cell(R) -> LadderCell:
    return LadderCell(
        Id=int(R['Id']), QualityTier=int(R['QualityTier']), ContentClass=str(R['ContentClass']),
        SourceResolution=str(R['SourceResolution']), FrameRateClass=str(R['FrameRateClass']),
        TargetResolution=str(R['TargetResolution']), TargetKbps=int(R['TargetKbps']),
        IcqQ=None if R['IcqQ'] is None else int(R['IcqQ']),
        VmafMax=None if R['VmafMax'] is None else float(R['VmafMax']),
    )


# directive: target-policy-1a-tables | # see policy.W3
class LadderCellRepository:

    # directive: target-policy-1a-tables | # see policy.W3
    def __init__(self, Db: Optional[DatabaseService] = None):
        self.Db = Db or DatabaseService()

    # directive: target-policy-1a-tables | # see policy.W3
    def ListCells(self) -> List[LadderCell]:
        Rows = self.Db.ExecuteQuery(
            f"SELECT {_COLUMNS} FROM LadderCells ORDER BY ContentClass, FrameRateClass, QualityTier, SourceResolution"
        )
        return [_Cell(R) for R in Rows]

    # directive: target-policy-1a-tables | # see policy.W3
    def Get(self, QualityTier: int, ContentClass: str, SourceResolution: str, FrameRateClass: str) -> Optional[LadderCell]:
        Rows = self.Db.ExecuteQuery(
            f"SELECT {_COLUMNS} FROM LadderCells WHERE QualityTier = %s AND ContentClass = %s AND SourceResolution = %s AND FrameRateClass = %s",
            (int(QualityTier), ContentClass, SourceResolution, FrameRateClass),
        )
        return _Cell(Rows[0]) if Rows else None

    # see policy.C10 -- the cell the attempt was encoded for: the attempt's tier x the file's class, source resolution, frame-rate class; no cell is a missing policy input, never a default
    def CeilingForAttempt(self, TranscodeAttemptId: int) -> Optional[float]:
        Rows = self.Db.ExecuteQuery(
            "SELECT lc.VmafMax FROM TranscodeAttempts ta "
            "JOIN Profiles p ON p.ProfileName = ta.ProfileName "
            "JOIN MediaFileTargets t ON t.MediaFileId = ta.MediaFileId "
            "JOIN LadderCells lc ON lc.QualityTier = p.QualityTier AND lc.ContentClass = t.ContentClass "
            " AND lc.SourceResolution = t.SourceResolution AND lc.FrameRateClass = t.FrameRateClass "
            "WHERE ta.Id = %s",
            (int(TranscodeAttemptId),),
        )
        if len(Rows) != 1:
            raise LookupError(f"TranscodeAttempt {TranscodeAttemptId} resolves {len(Rows)} ladder cells (want 1): attempt tier or the file's class / source resolution / frame-rate class is undecided")
        return None if Rows[0]['VmafMax'] is None else float(Rows[0]['VmafMax'])

    # see policy.C10 -- NULL = no ceiling
    def UpdateVmafMax(self, QualityTier: int, ContentClass: str, SourceResolution: str, FrameRateClass: str, VmafMax: Optional[float]) -> int:
        if VmafMax is not None and not (0 < float(VmafMax) <= 100):
            raise ValueError(f"VmafMax must be in (0, 100] or None, got {VmafMax}")
        return int(self.Db.ExecuteNonQuery(
            "UPDATE LadderCells SET VmafMax = %s "
            "WHERE QualityTier = %s AND ContentClass = %s AND SourceResolution = %s AND FrameRateClass = %s",
            (None if VmafMax is None else float(VmafMax), int(QualityTier), ContentClass, SourceResolution, FrameRateClass),
        ) or 0)

    # directive: target-policy-1a-tables | # see policy.W3
    def Update(self, QualityTier: int, ContentClass: str, SourceResolution: str, FrameRateClass: str,
               TargetResolution: str, TargetKbps: int, IcqQ: Optional[int]) -> int:
        if int(TargetKbps) <= 0:
            raise ValueError(f"TargetKbps must be > 0, got {TargetKbps}")
        if IcqQ is not None and not (1 <= int(IcqQ) <= 51):
            raise ValueError(f"IcqQ must be in [1, 51] or None, got {IcqQ}")
        if not TargetResolution:
            raise ValueError("TargetResolution is required")
        return int(self.Db.ExecuteNonQuery(
            "UPDATE LadderCells SET TargetResolution = %s, TargetKbps = %s, IcqQ = %s "
            "WHERE QualityTier = %s AND ContentClass = %s AND SourceResolution = %s AND FrameRateClass = %s",
            (TargetResolution, int(TargetKbps), None if IcqQ is None else int(IcqQ),
             int(QualityTier), ContentClass, SourceResolution, FrameRateClass),
        ) or 0)
