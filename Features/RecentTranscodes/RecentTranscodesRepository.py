from typing import Any, Dict, List

from Core.Database.DatabaseService import DatabaseService
from Core.Path.Path import Path
from Core.Path.PathStorageRoots import GetPrefixMap
from Features.FailureAccounting.Repositories.FailedJobsRepository import FailedJobsRepository
from Features.RecentTranscodes.FailureReason import SummarizeFailure


_SELECT = (
    "SELECT ta.Id, ta.AttemptDate, ta.CompletedDate, ta.WorkerName, ta.ProcessingMode, ta.ProfileName, "
    "ta.StorageRootId, ta.RelativePath, ta.OldSizeBytes, ta.NewSizeBytes, ta.SizeReductionPercent, ta.VMAF, "
    "ta.FileReplaced, ta.Disposition, ta.DispositionReason, ta.FailureClass, ta.ErrorMessage, "
    "mf.StorageRootId AS CurrentStorageRootId, mf.RelativePath AS CurrentRelativePath, "
    "p.QualityTier, p.QualityLabel "
    "FROM TranscodeAttempts ta "
    "LEFT JOIN MediaFiles mf ON mf.Id = ta.MediaFileId "
    "LEFT JOIN Profiles p ON p.ProfileName = ta.ProfileName "
    "WHERE ta.Success = %s AND ta.TestVariantSetId IS NULL "
    "ORDER BY ta.AttemptDate DESC "
    "LIMIT %s"
)


# see recent-transcodes.C8 -- 'T6 ICQ' for a ladder profile; the profile name for anything else; '' when the attempt has none
def _TierLabel(Row) -> str:
    if Row['QualityTier'] is not None:
        return f"T{Row['QualityTier']} {Row['QualityLabel']}"
    return Row['ProfileName'] or ''


# see recent-transcodes.S1
class RecentTranscodesRepository:

    def __init__(self, Db: DatabaseService = None):
        self.Db = Db or DatabaseService()

    # see recent-transcodes.S1
    def GetRecentSuccesses(self, Limit: int) -> List[Dict[str, Any]]:
        Prefixes = GetPrefixMap()
        Rows = self.Db.ExecuteQuery(_SELECT, (True, int(Limit)))
        return [self._Shape(R, Prefixes) for R in Rows]

    # see recent-transcodes.S1
    def GetRecentFailures(self, Limit: int) -> List[Dict[str, Any]]:
        Prefixes = GetPrefixMap()
        Rows = self.Db.ExecuteQuery(_SELECT, (False, int(Limit)))
        return [self._Shape(R, Prefixes) for R in Rows]

    # directive: website-overhaul | # see recent-transcodes.S1
    def GetBlockedFiles(self, Limit: int) -> List[Dict[str, Any]]:
        Prefixes = GetPrefixMap()
        Rows = FailedJobsRepository(self.Db).GetCappedJobs(Limit=int(Limit))
        return [self._ShapeBlocked(R, Prefixes) for R in Rows]

    # directive: website-overhaul | # see recent-transcodes.S1
    def CountBlocked(self) -> int:
        return FailedJobsRepository(self.Db).CountCapped()

    # directive: website-overhaul | # see recent-transcodes.S1
    def _ShapeBlocked(self, Row, Prefixes) -> Dict[str, Any]:
        Message = Row.LastErrorMessage
        File = Row.FilePath
        if Row.StorageRootId is not None:
            File = Path(Row.StorageRootId, Row.FilePath).CanonicalDisplay(Prefixes)
        return {
            'MediaFileId': Row.MediaFileId,
            'FinishedAt': Row.LastAttemptDate,
            'WorkerName': Row.LastWorkerName,
            'FailureCount': Row.FailureCount,
            'File': File,
            'FailureClass': Row.FailureClass,
            'Remediation': Row.Remediation if Row.Terminal else None,
            'Reason': SummarizeFailure(Message) if Message is not None else '',
            'ErrorMessage': Message,
        }

    # directive: website-overhaul | # see recent-transcodes.S1
    def _Shape(self, Row, Prefixes) -> Dict[str, Any]:
        Message = Row['ErrorMessage']
        OldFile = ''
        if Row['StorageRootId'] is not None:
            OldFile = Path(Row['StorageRootId'], Row['RelativePath']).CanonicalDisplay(Prefixes)
        NewFile = ''
        if Row['FileReplaced'] and Row['CurrentStorageRootId'] is not None:
            NewFile = Path(Row['CurrentStorageRootId'], Row['CurrentRelativePath']).CanonicalDisplay(Prefixes)
        return {
            'Id': Row['Id'],
            'AttemptDate': Row['AttemptDate'],
            'FinishedAt': Row['CompletedDate'] if Row['CompletedDate'] is not None else Row['AttemptDate'],
            'WorkerName': Row['WorkerName'],
            'ProcessingMode': Row['ProcessingMode'],
            'ProfileName': Row['ProfileName'],
            'Tier': _TierLabel(Row),
            'OldFile': OldFile,
            'NewFile': NewFile,
            'OldSizeBytes': Row['OldSizeBytes'],
            'NewSizeBytes': Row['NewSizeBytes'],
            'SizeReductionPercent': Row['SizeReductionPercent'],
            'VMAF': Row['VMAF'],
            'FileReplaced': bool(Row['FileReplaced']),
            'Disposition': Row['Disposition'],
            'DispositionReason': Row['DispositionReason'],
            'FailureClass': Row['FailureClass'],
            'Reason': SummarizeFailure(Message) if Message is not None else '',
            'ErrorMessage': Message,
        }
