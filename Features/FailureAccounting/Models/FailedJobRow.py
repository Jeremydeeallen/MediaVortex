from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


# directive: failure-accounting | # see failure-accounting.C7
@dataclass(frozen=True)
# directive: failure-accounting | # see failure-accounting.C7
class FailedJobRow:
    """One capped MediaFile on the History blocked list -- enough for display without joining at render time."""
    MediaFileId: int
    FileName: str
    FilePath: str
    FailureCount: int
    LastErrorMessage: Optional[str]
    LastAttemptDate: Optional[datetime]
    AssignedProfile: Optional[str]
    LastWorkerName: Optional[str]
    SizeMB: Optional[float] = field(default=None)
    LastFailureResetAt: Optional[datetime] = field(default=None)
    # directive: audio-preencode-progress -- pickup-to-delivery clock time for this MediaFile's failure window (MAX(AttemptDate) - MIN(AttemptDate) across the counted failures), formatted hh:mm:ss (HHH:MM:SS at >= 100 hours). None when < 2 attempts to span.
    Duration: Optional[str] = field(default=None)
    # directive: bug-0095-failure-classification | # see failure-accounting.C11
    FailureClass: Optional[str] = field(default=None)
    Terminal: bool = field(default=False)
    Remediation: Optional[str] = field(default=None)
    # directive: website-overhaul -- I2 canonical path display on History
    StorageRootId: Optional[int] = field(default=None)
