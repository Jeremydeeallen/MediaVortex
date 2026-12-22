from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
# see work-bucket.W9 -- one file row of the files-by-bitrate view
class BitrateFileRow:
    Id: int
    FileName: str
    SeriesKey: str
    StorageRootId: int
    VideoBitrateKbps: Optional[int]
    Resolution: Optional[str]
    ResolutionCategory: Optional[str]
    FrameRate: Optional[float]
    SizeGB: float
    Codec: Optional[str]
    AssignedProfile: Optional[str]
    QualityTier: Optional[int]
    InQueue: bool
    LastDisposition: Optional[str]
    LastVmaf: Optional[float]

    # see work-bucket.W9
    def ToJson(self) -> dict:
        return {
            'Id': self.Id,
            'FileName': self.FileName,
            'SeriesKey': self.SeriesKey,
            'StorageRootId': self.StorageRootId,
            'VideoBitrateKbps': self.VideoBitrateKbps,
            'Resolution': self.Resolution,
            'ResolutionCategory': self.ResolutionCategory,
            'FrameRate': self.FrameRate,
            'SizeGB': self.SizeGB,
            'Codec': self.Codec,
            'AssignedProfile': self.AssignedProfile,
            'QualityTier': self.QualityTier,
            'InQueue': self.InQueue,
            'LastDisposition': self.LastDisposition,
            'LastVmaf': self.LastVmaf,
        }
