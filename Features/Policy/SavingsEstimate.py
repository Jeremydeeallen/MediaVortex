# see policy.C11 -- the one definition of a Transcode's projected output and the disk space it frees; pure, bytes, no default for a missing input
from dataclasses import dataclass
from typing import Optional

BytesPerMb = 1048576


@dataclass(frozen=True)
# see policy.C11
class SavingsEstimate:
    ProjectedBytes: int
    SavedBytes: int

    # see policy.C11 -- MB as MediaFiles.SizeMB counts it (1 MB = 1,048,576 bytes)
    @property
    def SavedMb(self) -> float:
        return self.SavedBytes / BytesPerMb


# see policy.C11 -- a Transcode re-encodes video at the target rate and copies the source audio: output = (target video kbps + source audio kbps) x duration
def EstimateSavings(SourceBytes, DurationMinutes, TargetVideoKbps, SourceAudioKbps) -> Optional[SavingsEstimate]:
    if not SourceBytes or not DurationMinutes or not TargetVideoKbps or SourceAudioKbps is None:
        return None
    if int(SourceBytes) <= 0 or float(DurationMinutes) <= 0 or int(TargetVideoKbps) <= 0 or int(SourceAudioKbps) < 0:
        return None
    Projected = int((int(TargetVideoKbps) + int(SourceAudioKbps)) * 1000 / 8 * float(DurationMinutes) * 60)
    return SavingsEstimate(ProjectedBytes=Projected, SavedBytes=int(SourceBytes) - Projected)
