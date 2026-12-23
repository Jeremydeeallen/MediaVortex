# see transcode.ST8 -- output-integrity gate: a stage's output must run as long as the source's catalog duration
import shutil
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from Core.Path.LocalPath import LocalDirname, LocalExists, LocalJoin
from Features.TranscodeJob.ProcessTranscodeQueueService import ProcessTranscodeQueueService

_REPO_BIN = LocalJoin(LocalDirname(LocalDirname(LocalDirname(__file__))), 'FFmpegMaster', 'bin')


def _Tool(Name):
    Local = LocalJoin(_REPO_BIN, Name + '.exe')
    return shutil.which(Name) or (Local if LocalExists(Local) else None)


FFMPEG = _Tool('ffmpeg')
FFPROBE = _Tool('ffprobe')


@unittest.skipUnless(FFMPEG and FFPROBE, "ffmpeg/ffprobe not on PATH")
class TestOutputDurationGuard(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.Tmp = tempfile.TemporaryDirectory()
        cls.Clip = LocalJoin(cls.Tmp.name, 'clip.mp4')
        subprocess.run([FFMPEG, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=160x90:rate=10', '-t', '6',
                        '-c:v', 'mpeg4', '-y', cls.Clip], check=True)
        cls.Damaged = LocalJoin(cls.Tmp.name, 'damaged.mp4')
        with open(cls.Clip, 'rb') as Src, open(cls.Damaged, 'wb') as Dst:
            Dst.write(Src.read()[:4000])

    @classmethod
    def tearDownClass(cls):
        cls.Tmp.cleanup()

    def _Service(self, CatalogMinutes):
        Svc = ProcessTranscodeQueueService.__new__(ProcessTranscodeQueueService)
        Svc.FFprobePath = FFPROBE
        Svc.DatabaseManager = MagicMock()
        Svc.DatabaseManager.DatabaseService.ExecuteQuery.return_value = [{'DurationMinutes': CatalogMinutes}]
        return Svc

    def test_output_matching_the_catalog_passes(self):
        self.assertIsNone(self._Service(6 / 60.0)._OutputDurationError(SimpleNamespace(MediaFileId=1), self.Clip))

    def test_truncated_output_fails(self):
        Error = self._Service(180 / 60.0)._OutputDurationError(SimpleNamespace(MediaFileId=1), self.Clip)
        self.assertIn('the source runs 180.0s', Error)

    def test_damaged_container_fails(self):
        self.assertIsNotNone(self._Service(6 / 60.0)._OutputDurationError(SimpleNamespace(MediaFileId=1), self.Damaged))

    def test_missing_catalog_duration_fails(self):
        Error = self._Service(None)._OutputDurationError(SimpleNamespace(MediaFileId=1), self.Clip)
        self.assertIn('no catalog duration', Error)


if __name__ == '__main__':
    unittest.main()
