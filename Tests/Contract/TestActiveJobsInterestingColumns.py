import unittest

from Features.Activity.Services.DashboardSnapshotService import DashboardSnapshotService


# directive: worker-runtime-state | # see activity.C2
class TestActiveJobsInterestingColumns(unittest.TestCase):

    # directive: worker-runtime-state | # see activity.C5
    def test_snapshot_payload_carries_interesting_fields(self):
        Snap = DashboardSnapshotService().BuildSnapshot()
        Sample = Snap.ActiveJobs[0] if Snap.ActiveJobs else None
        if Sample is None:
            self.skipTest("No active jobs to inspect; live verification still required")
            return
        Names = set(vars(Sample).keys())
        for Field in ('ProcessingMode', 'SourceResolutionCategory', 'TargetResolutionCategory', 'SourceCodec', 'TargetCodec', 'EstimatedSavingsBytes'):
            self.assertIn(Field, Names, f"ActiveJobRow must carry {Field}")


if __name__ == '__main__':
    unittest.main()
