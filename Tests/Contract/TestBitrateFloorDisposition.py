# see transcode.ST7 -- BitrateBelowFloor: an encode under its row's MinBitrateKbps requeues one tier up before any VMAF is spent
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from Features.QualityTesting.Disposition.OutputBitrateFloor import FloorFacts, OutputBitrateFloorRepository
from Features.QualityTesting.Disposition.PostTranscodeDispositionDecider import PostTranscodeDispositionDecider


def _Gate(**Over):
    Cfg = {'QualityTestEnabled': True, 'VmafAutoReplaceMinThreshold': 90.0, 'VmafMax': 99.0, 'WhenVmafUnavailable': 'block', 'MinBitrateKbps': None}
    Cfg.update(Over)
    return Cfg


def _Attempt(**Over):
    A = {'Success': True, 'OldSize': 10 ** 9, 'NewSize': 10 ** 8, 'QualityTestRequired': True, 'VmafScore': None, 'OutputVideoKbps': None, 'VideoSlotStrategy': 'Reencode'}
    A.update(Over)
    return A


class TestBitrateFloorDecider(unittest.TestCase):

    def test_output_below_floor_requeues_before_vmaf(self):
        R = PostTranscodeDispositionDecider().Decide(_Attempt(OutputVideoKbps=1850.0), _Gate(MinBitrateKbps=3000))
        self.assertEqual((R.Action, R.Reason), ('Requeue', 'BitrateBelowFloor'))

    def test_output_at_floor_falls_through_to_vmaf(self):
        R = PostTranscodeDispositionDecider().Decide(_Attempt(OutputVideoKbps=3000.0), _Gate(MinBitrateKbps=3000))
        self.assertEqual((R.Action, R.Reason), ('Pending', 'AwaitingVmaf'))

    def test_output_above_floor_with_passing_vmaf_replaces(self):
        R = PostTranscodeDispositionDecider().Decide(_Attempt(OutputVideoKbps=6500.0, VmafScore=92.0), _Gate(MinBitrateKbps=3000))
        self.assertEqual((R.Action, R.Reason), ('Replace', 'VmafPassed'))

    def test_no_floor_on_row_ignores_output_kbps(self):
        R = PostTranscodeDispositionDecider().Decide(_Attempt(OutputVideoKbps=500.0, VmafScore=92.0), _Gate(MinBitrateKbps=None))
        self.assertEqual((R.Action, R.Reason), ('Replace', 'VmafPassed'))

    def test_floor_set_but_output_kbps_unknown_raises(self):
        with self.assertRaises(ValueError):
            PostTranscodeDispositionDecider().Decide(_Attempt(OutputVideoKbps=None), _Gate(MinBitrateKbps=3000))

    def test_failed_encode_beats_floor(self):
        R = PostTranscodeDispositionDecider().Decide(_Attempt(Success=False, OutputVideoKbps=100.0), _Gate(MinBitrateKbps=3000))
        self.assertEqual((R.Action, R.Reason), ('Reject', 'TranscodeFailed'))

    def test_floor_applies_when_quality_test_not_required(self):
        R = PostTranscodeDispositionDecider().Decide(_Attempt(QualityTestRequired=False, OutputVideoKbps=100.0), _Gate(MinBitrateKbps=3000))
        self.assertEqual((R.Action, R.Reason), ('Requeue', 'BitrateBelowFloor'))

    def test_floor_applies_when_quality_testing_globally_off(self):
        R = PostTranscodeDispositionDecider().Decide(_Attempt(OutputVideoKbps=100.0), _Gate(MinBitrateKbps=3000, QualityTestEnabled=False))
        self.assertEqual((R.Action, R.Reason), ('Requeue', 'BitrateBelowFloor'))

    def test_quality_test_not_required_above_floor_replaces(self):
        R = PostTranscodeDispositionDecider().Decide(_Attempt(QualityTestRequired=False, OutputVideoKbps=7400.0), _Gate(MinBitrateKbps=3000))
        self.assertEqual((R.Action, R.Reason), ('Replace', 'QualityTestNotRequired'))

    def test_copied_video_is_never_floored(self):
        R = PostTranscodeDispositionDecider().Decide(_Attempt(QualityTestRequired=False, VideoSlotStrategy='Copy', OutputVideoKbps=100.0), _Gate(MinBitrateKbps=3000))
        self.assertEqual((R.Action, R.Reason), ('Replace', 'QualityTestNotRequired'))


class _EncodeRow:
    def __init__(self, MinKbps):
        self.Columns = {'MinBitrateKbps': MinKbps}


class TestOutputBitrateFloorRepository(unittest.TestCase):

    def _Repo(self, Row, MinKbps):
        Db = MagicMock()
        Db.ExecuteQuery.return_value = [Row] if Row is not None else []
        Repo = OutputBitrateFloorRepository(Db)
        Repo._MinBitrateKbps = lambda R: MinKbps
        return Repo

    def test_container_size_minus_audio_gives_video_kbps(self):
        Row = {'NewSizeBytes': 534 * 1024 * 1024, 'ProfileName': 'AV1 Tier 6 ICQ', 'MediaFileId': 1, 'StorageRootId': 3,
               'Resolution': '3840x2160', 'DurationMinutes': 8.1, 'AudioBitrateKbps': 130}
        Facts = self._Repo(Row, 3000).ForAttempt(1)
        self.assertEqual(Facts.MinBitrateKbps, 3000)
        self.assertAlmostEqual(Facts.OutputVideoKbps, 534 * 1024 * 1024 * 8 / 1000 / (8.1 * 60) - 130, places=3)

    def test_zero_new_size_gives_unknown_output_kbps(self):
        Row = {'NewSizeBytes': 0, 'ProfileName': 'AV1 Tier 6 ICQ', 'MediaFileId': 1, 'StorageRootId': 3,
               'Resolution': '3840x2160', 'DurationMinutes': 8.1, 'AudioBitrateKbps': 130}
        Facts = self._Repo(Row, 3000).ForAttempt(1)
        self.assertIsNone(Facts.OutputVideoKbps)
        self.assertEqual(Facts.MinBitrateKbps, 3000)

    def test_missing_attempt_gives_no_facts(self):
        self.assertEqual(self._Repo(None, 3000).ForAttempt(99), FloorFacts(None, None))

    def test_min_bitrate_reads_the_encode_row(self):
        Db = MagicMock()
        Repo = OutputBitrateFloorRepository(Db)
        import Features.QualityTesting.Disposition.OutputBitrateFloor as Mod
        RealClass, RealLadder = Mod.ContentClassResolver, Mod.TierLadderRepository
        try:
            Mod.ContentClassResolver = lambda Db: MagicMock(Resolve=lambda S, M: 'live_action')
            Mod.TierLadderRepository = lambda Db: MagicMock(GetEncodeRow=lambda P, C, R: _EncodeRow(3000))
            self.assertEqual(Repo._MinBitrateKbps({'ProfileName': 'AV1 Tier 6 ICQ', 'Resolution': '3840x2160', 'StorageRootId': 3, 'MediaFileId': 1}), 3000)
            Mod.TierLadderRepository = lambda Db: MagicMock(GetEncodeRow=lambda P, C, R: _EncodeRow(None))
            self.assertIsNone(Repo._MinBitrateKbps({'ProfileName': 'AV1 Tier 2 Good', 'Resolution': '3840x2160', 'StorageRootId': 3, 'MediaFileId': 1}))
        finally:
            Mod.ContentClassResolver, Mod.TierLadderRepository = RealClass, RealLadder


if __name__ == '__main__':
    unittest.main()
