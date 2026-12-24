from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class PostTranscodeGateConfigModel:
    """Single-row scalar config for the post-transcode disposition gate.

    Backed by `PostTranscodeGateConfig` table with `CHECK (Id = 1)`. Only one
    row exists. Adding a new tunable means adding a column, not a row.
    """
    Id: int
    VmafAutoReplaceMinThreshold: float
    WhenVmafUnavailable: str  # 'block' | 'bypass'
    QualityTestEnabled: bool  # operator master switch; FALSE = bypass VMAF for every successful transcode
    MaxRequeueAttempts: int  # see perfect-solid-transcode-pipeline.C1 / C7
    WorkerHeartbeatWindowSec: int  # see transcode-worker-unification.T25
    MinConfidenceSampleCount: int  # see transcode-flow-canonical.C14 (SmartConfidenceSkip)
    MinConfidencePassRate: float  # see transcode-flow-canonical.C14
    SigmaMargin: float  # see transcode-flow-canonical.C14
    LastUpdated: Optional[datetime] = None
