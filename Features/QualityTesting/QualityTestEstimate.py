from typing import Optional, Tuple


# see quality-test.flow.md ST4 -- derived at read time from the worker's raw facts; nothing derived is stored
def EstimateProgress(CurrentFrame: Optional[int], TotalFrames: Optional[int], RunSeconds: Optional[float],
                     SecondsSinceUpdate: Optional[float]) -> Tuple[Optional[int], Optional[int]]:
    if not CurrentFrame or not TotalFrames:
        return None, None
    Percent = min(99, int(CurrentFrame * 100 / TotalFrames))
    Run = float(RunSeconds) if RunSeconds is not None else 0.0
    if Run <= 0:
        return Percent, None
    AverageFps = int(CurrentFrame) / Run
    Stale = max(0.0, float(SecondsSinceUpdate)) if SecondsSinceUpdate is not None else 0.0
    Remaining = (int(TotalFrames) - int(CurrentFrame)) / AverageFps - Stale
    return Percent, max(0, int(Remaining))
