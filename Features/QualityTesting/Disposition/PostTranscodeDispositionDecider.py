from typing import Any, Dict, Optional

from Features.QualityTesting.Disposition.Disposition import Disposition


# directive: transcode-flow-canonical | # see transcode.ST7
class PostTranscodeDispositionDecider:

    # directive: transcode-flow-canonical | # see transcode.ST7
    def __init__(self, SmartConfidenceRepo=None):
        self.SmartConfidenceRepo = SmartConfidenceRepo

    # directive: transcode-flow-canonical | # see transcode.ST7
    def Decide(self, Attempt: Dict[str, Any], GateConfig: Dict[str, Any]) -> Disposition:
        Success = bool(Attempt.get('Success'))
        if not Success:
            return Disposition(Action='Reject', Reason='TranscodeFailed')

        # see transcode.ST7 -- a re-encode under its row's MinBitrateKbps is re-run one tier up whether or not VMAF runs; copied video is never floored
        MinBitrateKbps = GateConfig.get('MinBitrateKbps')
        if MinBitrateKbps is not None and Attempt.get('VideoSlotStrategy') == 'Reencode':
            OutputVideoKbps = self._ParseFloat(Attempt.get('OutputVideoKbps'))
            if OutputVideoKbps is None:
                raise ValueError("MinBitrateKbps is set on the encode row but the attempt has no OutputVideoKbps")
            if OutputVideoKbps < float(MinBitrateKbps):
                return Disposition(Action='Requeue', Reason='BitrateBelowFloor')

        # C16 restore: global QualityTestEnabled=False short-circuits to Replace regardless of per-attempt flag
        if not self._QualityTestGloballyEnabled(GateConfig):
            return Disposition(Action='Replace', Reason='QualityTestingGloballyDisabled')

        if not bool(Attempt.get('QualityTestRequired')):
            return Disposition(Action='Replace', Reason='QualityTestNotRequired')

        VmafScore = self._ParseFloat(Attempt.get('VmafScore'))
        if VmafScore is not None:
            MinThreshold = float(GateConfig.get('VmafAutoReplaceMinThreshold', 80.0))
            VmafMax = GateConfig['VmafMax']  # see policy.C10 -- the attempt's ladder cell ceiling; None = no ceiling
            if VmafScore < MinThreshold:
                return Disposition(Action='Requeue', Reason='VmafBelowMin')
            if VmafMax is None or VmafScore <= float(VmafMax):
                return Disposition(Action='Replace', Reason='VmafPassed')
            return Disposition(Action='Reject', Reason='VmafAboveMax')

        # C14 SmartConfidenceSkip: consult rolling bucket stats before falling through to VMAF admission
        SmartSkip = self._MaybeSmartConfidenceSkip(Attempt, GateConfig)
        if SmartSkip is not None:
            return SmartSkip

        return Disposition(Action='Pending', Reason='AwaitingVmaf')

    # directive: transcode-flow-canonical | # see transcode.ST7
    def _QualityTestGloballyEnabled(self, GateConfig: Dict[str, Any]) -> bool:
        Value = GateConfig.get('QualityTestEnabled')
        if Value is None:
            return True
        return bool(Value)

    # directive: transcode-flow-canonical | # see transcode.ST7
    def _MaybeSmartConfidenceSkip(self, Attempt: Dict[str, Any], GateConfig: Dict[str, Any]) -> Optional[Disposition]:
        if self.SmartConfidenceRepo is None:
            return None
        BucketKey = Attempt.get('BucketKey')
        if BucketKey is None:
            return None
        Stats = self.SmartConfidenceRepo.LookupBucket(BucketKey)
        MinCount = int(GateConfig.get('MinConfidenceSampleCount', 10))
        MinRate = float(GateConfig.get('MinConfidencePassRate', 0.95))
        Sigma = float(GateConfig.get('SigmaMargin', 2.0))
        MinThreshold = float(GateConfig.get('VmafAutoReplaceMinThreshold', 80.0))
        if Stats.SampleCount < MinCount:
            return None
        if Stats.PassRate is None or Stats.PassRate < MinRate:
            return None
        if Stats.VmafMean is None or Stats.VmafStdDev is None:
            return None
        LowerBound = Stats.VmafMean - Sigma * Stats.VmafStdDev
        if LowerBound < MinThreshold:
            return None
        return Disposition(Action='Replace', Reason='QualityTestConfident')

    # directive: transcode-flow-canonical | # see transcode.ST7
    def _ParseFloat(self, Value) -> Optional[float]:
        if Value is None:
            return None
        try:
            return float(Value)
        except (TypeError, ValueError):
            return None
