# see transcode.ST7 -- floor from the attempt's encode row (ProfileThresholds.MinBitrateKbps), output video kbps from container size minus the stream-copied source audio
from dataclasses import dataclass
from typing import Optional

from Core.Database.DatabaseService import DatabaseService
from Features.Policy.ContentClassResolver import ContentClassResolver
from Features.Policy.TierLadderRepository import TierLadderRepository


@dataclass(frozen=True)
# see transcode.ST7
class FloorFacts:
    MinBitrateKbps: Optional[int]
    OutputVideoKbps: Optional[float]


# see transcode.ST7
class OutputBitrateFloorRepository:

    # see transcode.ST7
    def __init__(self, Db: Optional[DatabaseService] = None):
        self.Db = Db or DatabaseService()

    # see transcode.ST7 -- reads fresh per call; MinBitrateKbps NULL = no floor on that row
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
        MinKbps = self._MinBitrateKbps(R)
        return FloorFacts(MinKbps, self._OutputVideoKbps(R))

    # see transcode.ST7
    def _MinBitrateKbps(self, R) -> Optional[int]:
        ProfileName = R.get('ProfileName')
        Resolution = R.get('Resolution')
        if not ProfileName or not Resolution:
            return None
        ContentClass = ContentClassResolver(self.Db).Resolve(R.get('StorageRootId'), R.get('MediaFileId'))
        if ContentClass is None:
            return None
        Row = TierLadderRepository(self.Db).GetEncodeRow(ProfileName, ContentClass, Resolution)
        if Row is None or Row.Columns.get('MinBitrateKbps') is None:
            return None
        return int(Row.Columns.get('MinBitrateKbps'))

    # see transcode.ST7 -- Transcode copies audio, so container kbps minus the source audio kbps is the video stream's kbps
    def _OutputVideoKbps(self, R) -> Optional[float]:
        Minutes = R.get('DurationMinutes')
        NewBytes = R.get('NewSizeBytes')
        if not Minutes or not NewBytes or float(Minutes) <= 0 or int(NewBytes) <= 0:
            return None
        ContainerKbps = float(NewBytes) * 8.0 / 1000.0 / (float(Minutes) * 60.0)
        return max(0.0, ContainerKbps - float(R.get('AudioBitrateKbps') or 0))
