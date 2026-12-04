import sys
from pathlib import Path as _FsPath
from unittest.mock import MagicMock, patch

sys.path.append(str(_FsPath(__file__).resolve().parents[2]))

from Features.QualityTesting.Disposition.AttemptCleanupService import AttemptCleanupService


def _Service(Rows):
    Db = MagicMock()
    Db.ExecuteQuery.return_value = Rows
    return AttemptCleanupService(Db), Db


def _FakeWorker(Root):
    W = MagicMock()
    W.Platform = 'windows' if sys.platform == 'win32' else 'linux'
    W.ResolveStorageRoot.return_value = str(Root)
    return W


# see disposition.S4 -- Reject/Requeue cleanup deletes the staged .ip and the TFP row
class TestAttemptCleanupService:

    # see disposition.S4
    def test_deletes_staged_ip_and_tfp_row(self, tmp_path):
        Staged = tmp_path / 'Show' / 'Ep-mv.mp4.ip'
        Staged.parent.mkdir()
        Staged.write_bytes(b'x')
        Svc, Db = _Service([{'OutputStorageRootId': 3, 'OutputRelativePath': 'Show/Ep-mv.mp4.ip'}])
        with patch('Features.QualityTesting.Disposition.AttemptCleanupService.Worker.Current', return_value=_FakeWorker(tmp_path)):
            Svc.Cleanup(104200)
        assert not Staged.exists()
        assert 'DELETE FROM TemporaryFilePaths' in Db.ExecuteNonQuery.call_args[0][0]

    # see disposition.S4 -- after Replace the .ip is already placed; the -mv output must survive
    def test_placed_output_untouched_when_ip_gone(self, tmp_path):
        Placed = tmp_path / 'Show' / 'Ep-mv.mp4'
        Placed.parent.mkdir()
        Placed.write_bytes(b'x')
        Svc, Db = _Service([{'OutputStorageRootId': 3, 'OutputRelativePath': 'Show/Ep-mv.mp4.ip'}])
        with patch('Features.QualityTesting.Disposition.AttemptCleanupService.Worker.Current', return_value=_FakeWorker(tmp_path)):
            Svc.Cleanup(1)
        assert Placed.exists()
        Db.ExecuteNonQuery.assert_called_once()

    # see disposition.S4
    def test_no_tfp_row_still_clears_idempotently(self):
        Svc, Db = _Service([])
        Svc.Cleanup(1)
        Db.ExecuteNonQuery.assert_called_once()
