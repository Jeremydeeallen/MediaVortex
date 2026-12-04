import sys
from pathlib import Path as _FsPath

sys.path.append(str(_FsPath(__file__).resolve().parents[2]))

from Features.QualityTesting.QualityTestingBusinessService import FrameProgress, FormatEta, QualityTestingBusinessService


# see quality-test.flow.md ST4 -- progress = frame / TotalFrames, ETA = remaining frames / average fps
class TestQualityTestProgressEta:

    # see quality-test.flow.md ST4
    def test_progress_and_eta_from_frames(self):
        assert FrameProgress(6913, 36074, 17.6) == (19, 1656)

    # see quality-test.flow.md ST4 -- never claims done while ffmpeg still runs
    def test_percent_caps_at_99(self):
        assert FrameProgress(36074, 36074, 20.0) == (99, 0)

    # see quality-test.flow.md ST4 -- unknown total frames: no fabricated progress or ETA
    def test_no_total_frames_gives_no_eta(self):
        assert FrameProgress(500, None, 20.0) == (0, None)

    # see quality-test.flow.md ST4
    def test_no_rate_yet_gives_percent_without_eta(self):
        assert FrameProgress(100, 1000, None) == (10, None)

    # see quality-test.flow.md ST4
    def test_format_eta(self):
        assert FormatEta(1656) == '00:27:36'
        assert FormatEta(3725) == '01:02:05'
        assert FormatEta(None) == ''

    # see quality-test.flow.md ST4
    def test_parser_reads_frame_fps_time_speed(self):
        Line = 'frame= 6913 fps= 18 q=-0.0 size=N/A time=00:01:55.21 bitrate=N/A speed=0.29x'
        Data = QualityTestingBusinessService.ParseFFmpegProgressLine(None, Line)
        assert Data['current_frame'] == 6913 and Data['fps'] == 18.0
        assert Data['current_time'] == '00:01:55.21' and Data['speed'] == 0.29
