import sys
from decimal import Decimal
from pathlib import Path as _FsPath
from unittest.mock import MagicMock

sys.path.append(str(_FsPath(__file__).resolve().parents[2]))

from Features.QualityTesting.QualityTestEstimate import EstimateProgress
from Features.QualityTesting.QualityTestingBusinessService import QualityTestingBusinessService


# see quality-test.flow.md ST4 -- progress and ETA derived at read time from raw worker facts
class TestQualityTestProgressEta:

    # see quality-test.flow.md ST4 -- 6913 frames in 392.8 s = 17.6 fps; 29161 left
    def test_progress_and_eta_from_frames_and_run_time(self):
        assert EstimateProgress(6913, 36074, Decimal('392.8'), Decimal('0')) == (19, 1656)

    # see quality-test.flow.md ST4 -- time since the last worker write counts down the ETA
    def test_eta_counts_down_between_updates(self):
        assert EstimateProgress(6913, 36074, 392.8, 60.0) == (19, 1596)

    # see quality-test.flow.md ST4 -- never claims done while ffmpeg still runs
    def test_percent_caps_at_99(self):
        assert EstimateProgress(36074, 36074, 2000.0, 0.0) == (99, 0)

    # see quality-test.flow.md ST4 -- unknown total frames: no fabricated progress or ETA
    def test_no_total_frames_gives_nothing(self):
        assert EstimateProgress(500, None, 30.0, 0.0) == (None, None)

    # see quality-test.flow.md ST4
    def test_no_frames_yet_gives_nothing(self):
        assert EstimateProgress(None, 36074, 5.0, 0.0) == (None, None)

    # see quality-test.flow.md ST4
    def test_parser_reads_frame_fps_time_speed(self):
        Line = 'frame= 6913 fps= 18 q=-0.0 size=N/A time=00:01:55.21 bitrate=N/A speed=0.29x'
        Data = QualityTestingBusinessService.ParseFFmpegProgressLine(None, Line)
        assert Data['current_frame'] == 6913 and Data['fps'] == 18.0
        assert Data['current_time'] == '00:01:55.21' and Data['speed'] == 0.29

    # see quality-test.flow.md ST4 -- the worker writes raw facts only, never a derived percent or ETA
    def test_worker_write_has_no_derived_columns(self):
        Svc = QualityTestingBusinessService.__new__(QualityTestingBusinessService)
        Svc.DatabaseManager = MagicMock()
        Svc._RecordProgressLine(7, 'frame= 6913 fps= 18 q=-0.0 size=N/A time=00:01:55.21 bitrate=N/A speed=0.29x')
        Sql = Svc.DatabaseManager.DatabaseService.ExecuteNonQuery.call_args[0][0]
        assert 'CurrentFrame' in Sql
        for Derived in ('ProgressPercentage', 'EtaSeconds', 'AverageFps', 'ETA ='):
            assert Derived not in Sql
