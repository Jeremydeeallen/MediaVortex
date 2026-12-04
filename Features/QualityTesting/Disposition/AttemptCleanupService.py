import os

from Core.Logging.LoggingService import LoggingService
from Core.Path.LocalPath import LocalExists
from Core.Path.Path import Path
from Core.Path.Worker import Worker


# directive: perfect-solid-transcode-pipeline | # see perfect-solid-transcode-pipeline.C8
class AttemptCleanupService:
    """Deletes the staged .ip file and the TemporaryFilePaths row for terminal-disposition TranscodeAttempts (extracted from PostTranscodeDispositionService)."""

    # directive: perfect-solid-transcode-pipeline | # see perfect-solid-transcode-pipeline.C8
    def __init__(self, DatabaseService):
        """Inject the DatabaseService (DIP)."""
        self.DatabaseService = DatabaseService

    # see disposition.S4, transcode.ST7 -- Reject/Requeue: staged file deleted, TFP row cleared
    def Cleanup(self, TranscodeAttemptId: int) -> None:
        """Delete the attempt's staged .ip (if still on disk) then its TFP row; idempotent; file errors raise, the row delete is log-only."""
        Rows = self.DatabaseService.ExecuteQuery(
            "SELECT OutputStorageRootId, OutputRelativePath FROM TemporaryFilePaths WHERE TranscodeAttemptId = %s",
            (TranscodeAttemptId,),
        )
        for Row in Rows:
            self._DeleteStagedFile(TranscodeAttemptId, Row.get('OutputStorageRootId'), Row.get('OutputRelativePath'))
        try:
            self.DatabaseService.ExecuteNonQuery(
                "DELETE FROM TemporaryFilePaths WHERE TranscodeAttemptId = %s",
                (TranscodeAttemptId,),
            )
        except Exception as Ex:
            LoggingService.LogException(
                f"Cleanup failed for attempt {TranscodeAttemptId}",
                Ex, "AttemptCleanupService", "Cleanup",
            )

    # see disposition.S4 -- only the .ip is ever deleted; a placed -mv output (Replace) has no .ip left, so this is a no-op there
    def _DeleteStagedFile(self, TranscodeAttemptId: int, StorageRootId, RelativePath) -> None:
        if StorageRootId is None or not RelativePath:
            return
        StagedRelative = RelativePath if RelativePath.endswith('.ip') else RelativePath + '.ip'
        LocalStaged = Path(int(StorageRootId), StagedRelative).Resolve(Worker.Current(Db=self.DatabaseService))
        if not LocalExists(LocalStaged):
            return
        os.remove(LocalStaged)
        LoggingService.LogInfo(
            f"Deleted staged file for TranscodeAttempt {TranscodeAttemptId}: {LocalStaged}",
            "AttemptCleanupService", "_DeleteStagedFile",
        )
